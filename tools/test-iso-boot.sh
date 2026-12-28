#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: test-iso-boot.sh path/to/darth-linux.iso" >&2
  exit 2
fi

ISO="$(realpath "$1")"
QEMU="$(command -v qemu-system-x86_64 || true)"
[[ -n "$QEMU" ]] || { echo "qemu-system-x86_64 is required." >&2; exit 1; }

# OVMF package variants do not all use a literal CODE -> VARS filename
# substitution. Prefer a firmware pair with matching names, and account for
# Ubuntu's Secure Boot CODE image, whose variable store is commonly named
# OVMF_VARS_4M.ms.fd rather than OVMF_VARS_4M.secboot.fd.
OVMF_CODE=""
OVMF_VARS=""
while IFS= read -r candidate_code; do
  candidate_vars="${candidate_code/OVMF_CODE/OVMF_VARS}"
  if [[ -f "$candidate_vars" ]]; then
    OVMF_CODE="$candidate_code"
    OVMF_VARS="$candidate_vars"
    break
  fi

  if [[ "$(basename "$candidate_code")" == "OVMF_CODE_4M.secboot.fd" ]]; then
    candidate_vars="$(dirname "$candidate_code")/OVMF_VARS_4M.ms.fd"
    if [[ -f "$candidate_vars" ]]; then
      OVMF_CODE="$candidate_code"
      OVMF_VARS="$candidate_vars"
      break
    fi
  fi
done < <(find /usr/share/OVMF /usr/share/ovmf -type f -iname 'OVMF_CODE*.fd' -print 2>/dev/null | sort)

[[ -n "$OVMF_CODE" && -n "$OVMF_VARS" ]] || {
  echo "A matching OVMF_CODE/OVMF_VARS firmware pair was not found; install the ovmf package." >&2
  echo "Available OVMF files:" >&2
  find /usr/share/OVMF /usr/share/ovmf -maxdepth 1 -type f -iname 'OVMF_*.fd' -print 2>/dev/null >&2 || true
  exit 1
}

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
  local timeout=300

  echo "Booting $mode ISO session..."
  if [[ "$mode" == "bios" ]]; then
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine pc,accel=tcg -nic user,model=e1000 >"$qemu_log" 2>&1 &
  else
    # OVMF uses separate read-only code and writable variable-store flash.
    # Copy the template so CI never modifies the host firmware package.
    cp "$OVMF_VARS" "$vars_copy"
    "$QEMU" -m 4096 -smp 2 -display none -serial "file:$serial_log" -monitor none \
      -no-reboot -no-shutdown -cdrom "$ISO" -boot d -machine q35,accel=tcg \
      -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
      -drive "if=pflash,format=raw,file=$vars_copy" -nic user,model=e1000 >"$qemu_log" 2>&1 &
  fi
  pid=$!

  while (( elapsed < timeout )); do
    # The VM is intentionally headless (-display none), so systemd may not
    # report the graphical target even when LightDM starts successfully.
    # Verify the live login prompt and the critical services instead.
    # systemd's ANSI color/control sequences can split service names in
    # the raw serial capture. Normalize the log before matching so the
    # headless test checks actual boot messages rather than terminal styling.
    local clean_serial_log="$TMP/$mode.serial.clean.log"
    if [[ -f "$serial_log" ]]; then
      sed -E 's/\x1B\[[0-9;?]*[ -/]*[@-~]//g; s/\r//g' "$serial_log" > "$clean_serial_log"
    fi
    if grep -Eqi 'Started .*Light Display Manager' "$clean_serial_log" 2>/dev/null &&
       grep -Eqi 'Started .*Network Manager' "$clean_serial_log" 2>/dev/null &&
       grep -Eqi '(Started|Finished).* (Netfilter Tables|nftables)' "$clean_serial_log" 2>/dev/null &&
       grep -Eqi 'darth-linux login:' "$clean_serial_log" 2>/dev/null; then
      echo "PASS: $mode boot reached the live login prompt; LightDM, NetworkManager, and nftables started."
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
