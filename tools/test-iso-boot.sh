#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: test-iso-boot.sh path/to/darth-linux.iso" >&2
  exit 2
fi

ISO="$(realpath "$1")"
QEMU="$(command -v qemu-system-x86_64 || true)"
[[ -n "$QEMU" ]] || { echo "qemu-system-x86_64 is required." >&2; exit 1; }

OVMF_CODE="$(find /usr/share/OVMF /usr/share/ovmf -type f -iname 'OVMF_CODE*.fd' -print -quit 2>/dev/null || true)"
[[ -n "$OVMF_CODE" ]] || { echo "OVMF_CODE firmware was not found; install the ovmf package." >&2; exit 1; }
OVMF_VARS="${OVMF_CODE/OVMF_CODE/OVMF_VARS}"
[[ -f "$OVMF_VARS" ]] || { echo "Matching OVMF_VARS firmware was not found for $OVMF_CODE." >&2; exit 1; }

TMP="$(mktemp -d)"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

boot_mode() {
  local mode="$1"
  local serial_log="$TMP/$mode.serial.log"
  local qemu_log="$TMP/$mode.qemu.log"
  local vars_copy="$TMP/$mode.OVMF_VARS.fd"
  local pid
  local elapsed=0

  echo "Booting $mode ISO session..."
  if [[ "$mode" == "bios" ]]; then
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine pc,accel=tcg >"$qemu_log" 2>&1 &
  else
    # OVMF uses separate read-only code and writable variable-store flash.
    # Copy the template so CI never modifies the host firmware package.
    cp "$OVMF_VARS" "$vars_copy"
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine q35,accel=tcg \
      -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
      -drive "if=pflash,format=raw,file=$vars_copy" >"$qemu_log" 2>&1 &
  fi
  pid=$!

  while (( elapsed < 180 )); do
    if grep -Eqi 'Reached target .*Graphical Interface|Reached target Graphical Interface' "$serial_log" 2>/dev/null &&
       grep -Eqi 'Started .*Light Display Manager' "$serial_log" 2>/dev/null &&
       grep -Eqi 'Started .*Network Manager' "$serial_log" 2>/dev/null &&
       grep -Eqi '(Started|Finished).* (Netfilter Tables|nftables)' "$serial_log" 2>/dev/null; then
      echo "PASS: $mode boot reached the graphical target; LightDM, NetworkManager, and nftables started."
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      return 0
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
      break
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done

  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  echo "FAIL: $mode boot did not reach all expected live-system services." >&2
  echo "--- serial console (last 120 lines) ---" >&2
  tail -n 120 "$serial_log" 2>/dev/null || true
  echo "--- QEMU log (last 60 lines) ---" >&2
  tail -n 60 "$qemu_log" 2>/dev/null || true
  return 1
}

boot_mode bios
boot_mode uefi
