# Darth Linux 0.6 — Command Deck redesign

## User-facing direction
Darth Linux must present a first-party command desktop, not a lightly themed generic desktop. The Command Deck is the primary landing surface and exposes the bundled Darth applications directly.

## Current implementation
- `darth-shell` is a persistent GTK4 command deck with first-party launch actions.
- The shell exposes Store, Settings, Command Center, Watchtower, Sentinel, Red Lab, Driver Manager, AI Manager, Notes, Files, Terminal and Recovery.
- It is launched automatically in the live XFCE session and can also be opened from the application menu.
- The existing desktop environment remains the session/compositor foundation for this iteration; this is not yet a fully independent window manager or compositor.

## Login clarity
The live image must not leave a first-time user guessing at the greeter. The build must provide a visible, tested login instruction or a safe live-user autologin. Do not enable an unrestricted root graphical session merely to hide the login prompt. Confirm the Archiso live account and its credentials from the generated image before documenting them.

## Release gates
1. Confirm every app command exists in the ISO and opens a real window.
2. Test Store install/remove flows with authentication and rollback/error messages.
3. Test the Command Deck at 1024x768 and 1920x1080.
4. Test sound output and input on real hardware.
5. Test live login from cold boot without requiring the user to guess credentials.
6. Verify app launch, settings persistence and desktop session after installation.
