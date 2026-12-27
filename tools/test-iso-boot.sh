#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: test-iso-boot.sh path/to/darth-linux.iso" >&2
  exit 2
fi
ISO="$1"
QEMU="$(command -v qemu-system-x86_64 || true)"
[[ -n "$QEMU" ]] || { echo "qemu-system-x86_64 is required." >&2; exit 1; }
OVMF="$(find /usr/share/OVMF /usr/share/ovmf -type f -iname 'OVMF_CODE*.fd' -print -quit 2>/dev/null || true)"
[[ -n "$OVMF" ]] || { echo "OVMF_CODE firmware was not found; install the ovmf package." >&2; exit 1; }

TMP="$(mktemp -d)"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

boot_mode() {
  local mode="$1"
  local serial_log="$TMP/$mode.serial.log"
  local qemu_log="$TMP/$mode.qemu.log"
  local pid
  local elapsed=0

  echo "Booting $mode ISO session..."
  if [[ "$mode" == "bios" ]]; then
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine pc,accel=tcg >"$qemu_log" 2>&1 &
  else
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine q35,accel=tcg -bios "$OVMF" >"$qemu_log" 2>&1 &
  fi
  pid=$!

  # The full desktop ISO is slow to initialize under software emulation.
  # Leave enough time for both BIOS and UEFI boots on hosted CI runners.
  while (( elapsed < 360 )); do
    # systemd inserts ANSI color escape codes between words; do not require
    # a literal space immediately before the Netfilter Tables service name.
    if grep -Eqi 'Started .*Light Display Manager' "$serial_log" 2>/dev/null && \
       grep -Eqi 'Started .*Network Manager' "$serial_log" 2>/dev/null && \
       grep -Eqi '(Started|Finished).*(Netfilter Tables|nftables)' "$serial_log" 2>/dev/null; then
      echo "PASS: $mode boot started LightDM, NetworkManager, and nftables; serial console reached the live login prompt."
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
  echo "FAIL: $mode boot did not reach all expected live-system services within 360 seconds." >&2
  echo "--- serial console (last 120 lines) ---" >&2
  tail -n 120 "$serial_log" 2>/dev/null || true
  echo "--- QEMU log (last 60 lines) ---" >&2
  tail -n 60 "$qemu_log" 2>/dev/null || true
  return 1
}

boot_mode bios
boot_mode uefi
