# Darth Linux image validation checklist

Do not call an image a release until the checks below are completed and recorded.

## Build
- [ ] Build from a clean, updated Arch Linux host.
- [ ] Confirm every package resolves from enabled repositories.
- [ ] Record build date, Archiso version, package snapshot, and ISO SHA-256.
- [ ] Confirm boot in UEFI and BIOS/legacy modes where supported.

## Live session
- [ ] Boot in a VM with 2 GB RAM and record performance.
- [ ] Boot on at least one low-end physical laptop.
- [ ] Check XFCE, display, keyboard, touchpad, audio, and networking.
- [ ] Confirm NetworkManager starts.
- [ ] Confirm nftables loads and does not break required live-session behavior.

## Installation and encryption
- [ ] Run archinstall in a disposable VM.
- [ ] Verify encrypted root and swap configuration in the installer summary.
- [ ] Complete installation and reboot.
- [ ] Verify the encryption passphrase is requested before mounting encrypted root.
- [ ] Document recovery and backup procedures.

## Security and usability
- [ ] Verify no project-added telemetry services are enabled.
- [ ] Review listening sockets and firewall behavior.
- [ ] Verify package updates work.
- [ ] Test the optional toolkit installer.
- [ ] Check contrast, readability, and sensible defaults.

## Release gate
A release requires successful build logs, SHA-256 checksum, VM boot results, installation results, encryption verification, and known issues. Until then, mark images experimental.


## Darth Linux 0.6 Command Edition
- [ ] Confirm the live system reports DarthLinux 0.6 from /etc/os-release and Fastfetch.
- [ ] Confirm first-login Welcome opens once and all four main app buttons work.
- [ ] Confirm desktop shortcuts and Plank launchers open Settings, Store, Command Center, Watchtower, and Files.
- [ ] Confirm Flatpak is installed and Flathub can be enabled explicitly from Darth Store.
- [ ] Confirm PipeWire, PipeWire Pulse, and WirePlumber are active after XFCE login.
- [ ] Test HDMI audio, analog audio, microphone input, Bluetooth audio, mute, and volume controls on physical hardware.
- [ ] Confirm the Sith-inspired boot splash and wallpaper render at common resolutions.
- [ ] Confirm the live ISO remains safe for dual-boot testing and does not automatically install or repartition disks.
