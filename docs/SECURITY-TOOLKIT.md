# Darth Security Toolkit and Dashboards

Darth Linux separates the lightweight base image from optional specialist tools. Install the expanded set from an updated Arch installation:

    sudo bash scripts/install-security-tools.sh

The installer asks for confirmation, updates the system as a complete Arch upgrade, and installs the optional packages. It does not launch scans or change wireless/network settings.

## Reconnaissance and network diagnostics

- nmap: host discovery and service inventory for explicitly authorized targets.
- arp-scan, netdiscover: local-link device discovery on networks you administer.
- tcpdump, wireshark-cli: packet capture and protocol troubleshooting.
- bind tools, whois, mtr, iperf3, traceroute: DNS, registration, route, and performance diagnostics.
- openbsd-netcat: basic TCP/UDP connectivity troubleshooting.

## Web application assessment

- nikto: web-server configuration checks.
- sqlmap: SQL-injection validation in a deliberately vulnerable lab or an application you are authorized to test.
- gobuster, ffuf, dirb: content discovery and controlled fuzzing against an approved test target.
- mitmproxy: inspect application traffic when you control the client and have permission to inspect the traffic.
- testssl.sh: review TLS configuration and supported protocol/cipher posture.
- dnsrecon: DNS configuration and enumeration for domains within an approved assessment.

Use conservative request rates. Do not run fuzzers against public services without written authorization; high request volumes can disrupt availability.

## Wireless lab auditing

- aircrack-ng, hcxtools: assess wireless networks and captures from your own lab equipment. Do not attempt access to networks without permission.

## Password auditing

- john, hashcat: audit password strength using hashes you are authorized to handle. Never use leaked or third-party credential data.

## Forensics and defensive checks

- testdisk, sleuthkit, foremost, yara: file recovery, evidence inspection, carving, and rule-based file analysis.
- clamav, lynis, rkhunter: on-demand malware scanning, system hardening review, and heuristic rootkit checks.

## Original Darth utilities

- darth-audit: read-only local snapshot of kernel, firewall/network service status, block-device/filesystem view, listening sockets, and SSH server configuration.
- darth-scope-scan: Nmap host discovery restricted to a private IPv4 range no larger than /24, with explicit authorization confirmation.
- darth-center: read-only system and security status dashboard.
- darth-av-scan /path: on-demand ClamAV scan. It does not automatically delete or quarantine files.

## Responsible use

Only assess systems and wireless networks you own or have explicit written permission to test. Keep written scope, approved IP ranges/domains, test windows, rate limits, and emergency contacts. A tool's presence does not grant permission to use it.

The dashboard is informational, not an intrusion-detection system. Antivirus and rootkit tools can miss threats and can produce false positives. Real-time antivirus scanning remains opt-in because of memory cost.

## Build validation

The ISO workflow resolves packages in a clean Arch Linux container. The optional toolkit installer is syntax-checked in CI; package installation is validated separately on an updated Arch host.
