# Darth Security Toolkit and Dashboards

Darth Linux separates the lightweight base image from optional specialist tools. Install the expanded set from an updated Arch installation:

    sudo bash scripts/install-security-tools.sh

The installer asks for confirmation, updates the system as a complete Arch upgrade, and installs the optional packages. It does not launch scans or change wireless/network settings.

The optional installer uses only package names resolved from the official Arch repositories. It deliberately omits unsupported or third-party-only package names; the full Wireshark GUI, DNSRecon, ffuf, dirb and netdiscover are not installed by this helper.\n\n## Reconnaissance and network diagnostics

- nmap: host discovery and service inventory for explicitly authorized targets.
- arp-scan: local-link device discovery on networks you administer.
- tcpdump, wireshark-cli: packet capture and protocol troubleshooting.
- whois, mtr, iperf3, traceroute: registration, route, and performance diagnostics.
- openbsd-netcat: basic TCP/UDP connectivity troubleshooting.

## Web application assessment

- nikto: web-server configuration checks.
- sqlmap: SQL-injection validation in a deliberately vulnerable lab or an application you are authorized to test.
- gobuster: content discovery against an approved test target.
- mitmproxy: inspect application traffic when you control the client and have permission to inspect the traffic.
- testssl.sh: review TLS configuration and supported protocol/cipher posture.
- DNSRecon is not included in the official-repository installer; review any third-party package source independently before use.

Use conservative request rates. Do not run fuzzers against public services without written authorization; high request volumes can disrupt availability.

## Wireless lab auditing

- aircrack-ng, hcxtools: assess wireless networks and captures from your own lab equipment. Do not attempt access to networks without permission.

## Password auditing

- john, hashcat: audit password strength using hashes you are authorized to handle. Never use leaked or third-party credential data.

## Forensics and defensive checks

- testdisk, sleuthkit, foremost, yara: file recovery, evidence inspection, carving, and rule-based file analysis.
- clamav: on-demand malware scanning; lynis and rkhunter: system hardening review and heuristic rootkit checks.\n- ssh-audit: SSH server/client cryptographic configuration review.\n- checksec: inspect ELF and kernel hardening properties.\n- gitleaks: detect accidentally committed secrets in Git repositories.\n- bandit: static security linting for Python source.\n- wavemon: lightweight wireless link/status monitor.

## Original Darth utilities

- darth-audit: read-only local snapshot of kernel, firewall/network service status, block-device/filesystem view, listening sockets, and SSH server configuration.
- darth-scope-scan: Nmap host discovery restricted to RFC1918 private IPv4 lab ranges no larger than /24, with explicit authorization confirmation and a 180-second default timeout (`--timeout seconds`).
- darth-center: read-only system and security status dashboard.
- darth-sentinel /path: ClamAV scan with optional confirmed quarantine. Detections are never moved unless you pass `--quarantine` and enter `QUARANTINE FILES`.
- darth-av-scan /path: on-demand ClamAV scan. It does not automatically delete or quarantine files.

### Antivirus examples

    darth-sentinel ~/Downloads
    darth-sentinel ~/Downloads --exclude '.*\.tmp$' --exclude-dir '.*/cache(/.*)?$'
    darth-sentinel ~/Downloads --quarantine
    darth-sentinel --restore <quarantined-filename>
    darth-av-scan --timeout 900 --exclude '.*\.tmp$' ~/Downloads

Sentinel stores quarantined files under `~/.local/share/darth/quarantine`, with a private manifest and SHA-256 checks. Restore refuses to overwrite an existing destination and refuses files whose hash no longer matches the manifest. Cross-filesystem moves are copied and verified before the source is removed. A pending manifest event is written before a move so an interrupted move can be recovered if the file reached quarantine.

Both scanners follow neither file nor directory symlinks while scanning, reject a top-level symlink, and treat timeout or ClamAV error exit codes as an incomplete scan—not a clean result. Sentinel exits 0 for no detections, 1 for detections/cancellation, 124 for timeout, and 130 when interrupted. `darth-av-scan` uses ClamAV's standard exit codes (0 clean, 1 detections, other codes errors/timeouts).

ClamAV only detects threats covered by its installed signatures and heuristics. Keep signatures updated, review detections before quarantine, and do not treat a clean scan as proof that a system is malware-free.

## Responsible use

Only assess systems and wireless networks you own or have explicit written permission to test. Keep written scope, approved IP ranges/domains, test windows, rate limits, and emergency contacts. A tool's presence does not grant permission to use it.

The dashboard is informational, not an intrusion-detection system. Antivirus and rootkit tools can miss threats and can produce false positives. Real-time antivirus scanning remains opt-in because of memory cost.

## Build validation

The ISO workflow resolves packages in a clean Arch Linux container. CI validates application behavior, the real ClamAV integration using a local harmless EICAR test signature, firewall configuration syntax, and the live OS profile. Package installation still needs validation on a real Arch host.
