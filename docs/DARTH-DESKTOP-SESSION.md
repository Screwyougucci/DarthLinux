# Darth desktop session

Darth Linux 0.6 now offers a dedicated LightDM session named **Darth Linux**. It starts the first-party Darth Command Deck as the desktop surface and does not start the XFCE desktop session or XFCE panel.

The session uses Xfwm4 as its window manager, plus small background helpers for display settings, power management, networking and Bluetooth. The visible desktop and application-launching experience belongs to Darth Shell. This keeps a stable X11 window-management layer while the project develops its own shell; it does not claim to ship a new compositor.

The session starts the PipeWire user audio graph before launching the Command Deck. Audio still requires physical-device testing across HDMI, analog and USB outputs.

## Session launch
- LightDM session ID: `darth`
- Session executable: `/usr/local/bin/darth-session`
- Main desktop: `darth-shell`
- Window manager: `xfwm4`
- No XFCE panel or XFCE desktop session is launched.
