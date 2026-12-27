# Darth Linux 0.6 — Command Edition

Darth Linux 0.6 focuses on making the live desktop feel like a cohesive operating system rather than a lightly themed Arch session.

## What changed

- **Darth identity:** /etc/os-release reports DarthLinux 0.6 Command Edition with ID=darthlinux and ID_LIKE=arch. Arch remains the package and kernel base.
- **Sith-inspired boot and desktop art:** the boot splash and default wallpaper use original Darth mask artwork; the welcome screen reuses the same emblem.
- **Darth Welcome:** a first-login GTK4 command deck provides direct access to Darth Settings, Darth Store, Command Center, and Watchtower. It can also be launched from the applications menu or dock.
- **Visible first-party apps:** desktop shortcuts are installed for Welcome, Settings, Store, Command Center, Watchtower, and Files. Store, Watchtower, and Welcome are also pinned to Plank.
- **Darth Store:** a dedicated built-in Darth Apps section launches the first-party Settings, Welcome, Command Center, Watchtower, AI Manager, Notes, and Driver Manager tools. Flatpak is included in the image; Flathub remains opt-in so network downloads happen only after the user chooses.
- **Audio baseline:** include the complete PipeWire audio support package, ALSA utilities, and SOF firmware; start PipeWire sockets and WirePlumber at XFCE login.

## Safety and scope

- This release remains an Arch-based distribution. ID_LIKE=arch deliberately preserves compatibility detection.
- Darth Store continues to use official package transactions with confirmation and a dependency preview. AUR results remain discovery-only; the Store does not execute AUR build scripts.
- Flathub is user-scoped and opt-in.
- The audio autostart only starts the user's PipeWire/WirePlumber services. It does not change mixer levels or select an output device.
- No partitioning, installation, or Windows changes are performed by the live desktop.

## Validation still required

CI static checks and GTK behavior tests must pass. The ISO must then be built and booted in BIOS/UEFI VMs and on physical hardware. Physical checks must include first-login Welcome, menu/dock launchers, Radeon graphics, HDMI audio, analog audio, microphone input, network, and suspend/resume. Do not call the release complete until these checks are recorded in docs/TESTING.md.
