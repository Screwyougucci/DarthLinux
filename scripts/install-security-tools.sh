#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash $0" >&2
  exit 1
fi
command -v pacman >/dev/null 2>&1 || {
  echo "This helper is intended for Arch Linux." >&2
  exit 1
}

packages=(
  nmap arp-scan netdiscover tcpdump traceroute wireshark-cli
  bind whois mtr iperf3 openbsd-netcat
  nikto sqlmap gobuster ffuf dirb mitmproxy testssl.sh dnsrecon
  aircrack-ng hcxtools
  john hashcat
  testdisk sleuthkit foremost yara
  clamav lynis rkhunter ssh-audit checksec gitleaks bandit wavemon
)

cat <<'NOTICE'
DARTH // SECURITY LAB TOOLKIT

This installs tools for defensive administration and authorized security
testing. Only scan, fuzz, intercept, audit, or test systems and networks
that you own or have explicit written permission to assess.

The toolkit does not launch scans automatically. You must define and verify
your authorized target scope before using any tool.
NOTICE

read -r -p "Install the optional security toolkit? [y/N] " answer
case "$answer" in
  y|Y|yes|YES) ;;
  *) echo "Installation cancelled."; exit 0 ;;
esac

pacman -Syu --needed -- "${packages[@]}"

echo
echo "Darth security toolkit installed."
echo "Review docs/SECURITY-TOOLKIT.md before running network or web tests."
