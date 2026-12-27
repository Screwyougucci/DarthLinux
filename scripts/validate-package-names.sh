#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

mapfile -t profile_packages < <(
  grep -Ev '^[[:space:]]*(#|$)' "$ROOT/profiles/darth/packages.x86_64" | sort -u
)
pacman -Si -- "${profile_packages[@]}"

mapfile -t toolkit_packages < <(
  sed -n '/^packages=(/,/^)/p' "$ROOT/scripts/install-security-tools.sh" | sed '1d;$d' | xargs -n1
)
pacman -Si -- "${toolkit_packages[@]}"
