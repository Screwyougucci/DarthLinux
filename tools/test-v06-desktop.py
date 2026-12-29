#!/usr/bin/env python3
"""Regression checks for the Darth Linux 0.6 Command Edition desktop."""
from pathlib import Path
import ast
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles/darth/airootfs"
failures = []

def require(condition, message):
    if not condition:
        failures.append(message)

version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
require(version == "0.6", f"Expected VERSION 0.6, got {version!r}")

release = (PROFILE / "etc/os-release").read_text(encoding="utf-8")
for token in ('NAME="DarthLinux"', 'PRETTY_NAME="DarthLinux 0.6 Command Edition"',
              "ID=darthlinux", "ID_LIKE=arch"):
    require(token in release, f"/etc/os-release is missing {token}")

packages = {
    line.strip() for line in (ROOT / "profiles/darth/packages.x86_64").read_text().splitlines()
    if line.strip() and not line.lstrip().startswith("#")
}
for package in ("dbus", "flatpak", "pipewire-audio", "pipewire-alsa", "pipewire-pulse",
                "wireplumber", "alsa-utils", "sof-firmware"):
    require(package in packages, f"Required 0.6 package missing: {package}")

shell = ROOT / "tools/darth-shell"
try:
    ast.parse(shell.read_text(encoding="utf-8"), filename=str(shell))
except (OSError, SyntaxError) as exc:
    failures.append(f"Darth Shell source is invalid: {exc}")

shell_desktop = ROOT / "packaging/darth-shell.desktop"
require(shell_desktop.is_file() and "Exec=darth-shell" in shell_desktop.read_text(encoding="utf-8"),
        "Darth Command Deck application launcher is missing or incorrect")
shell_autostart = PROFILE / "etc/skel/.config/autostart/darth-shell.desktop"
require(shell_autostart.is_file() and "Exec=darth-shell" in shell_autostart.read_text(encoding="utf-8"),
        "Darth Command Deck does not autostart in the live session")
for app in ("darth-store", "darth-settings", "darth-control-center", "darth-watchtower",
            "darth-sentinel", "darth-redlab", "darth-driver-manager", "darth-ai-manager",
            "darth-notes", "darth-files", "darth-terminal", "darth-recovery"):
    require(app in shell.read_text(encoding="utf-8"), f"Darth Command Deck missing app action: {app}")

welcome = ROOT / "tools/darth-welcome"
try:
    ast.parse(welcome.read_text(encoding="utf-8"), filename=str(welcome))
except (OSError, SyntaxError) as exc:
    failures.append(f"Darth Welcome source is invalid: {exc}")

for path in (ROOT / "profiles/darth/boot/splash.svg",
             PROFILE / "usr/share/backgrounds/darth-linux/wallpaper.svg",
             PROFILE / "usr/share/darth-linux/darth-mask.svg"):
    try:
        ET.parse(path)
    except (OSError, ET.ParseError) as exc:
        failures.append(f"Invalid Darth artwork {path.relative_to(ROOT)}: {exc}")

build = (ROOT / "build.sh").read_text(encoding="utf-8")
installer = (ROOT / "scripts/install-custom-tools.sh").read_text(encoding="utf-8")
for name, source in (("build.sh", build), ("installer", installer)):
    require("darth-welcome" in source, f"{name} does not install Darth Welcome")
    require("darth-shell" in source, f"{name} does not install Darth Shell")
    require("darth-session" in source, f"{name} does not install the Darth desktop session")
    require("darth-welcome.desktop" in source, f"{name} does not install the Welcome launcher")
require("SKEL_DIR/Desktop" in build, "ISO build does not create visible desktop shortcuts")
require("darth-store.desktop" in build, "ISO build does not add the Store desktop shortcut")
require("etc/os-release" in installer, "Installer does not install the DarthLinux identity")


live_setup = ROOT / "tools/darth-live-user-setup"
try:
    live_text = live_setup.read_text(encoding="utf-8")
    require("useradd" in live_text and "darth" in live_text,
            "Live account setup does not create the dedicated darth user")
    require("visudo -cf" in live_text, "Live sudoers configuration is not syntax-checked")
except OSError as exc:
    failures.append(f"Live account setup is missing: {exc}")

live_unit = PROFILE / "etc/systemd/system/darth-live-user.service"
require(live_unit.is_file(), "Live-user setup systemd service is missing")
if live_unit.is_file():
    unit_text = live_unit.read_text(encoding="utf-8")
    require("Before=lightdm.service" in unit_text and "ExecStart=/usr/local/bin/darth-live-user-setup" in unit_text,
            "Live-user setup is not ordered before LightDM")
    require("WantedBy=multi-user.target" in unit_text,
            "Live-user account must be created during multi-user startup, before graphical.target")
build_text = (ROOT / "build.sh").read_text(encoding="utf-8")
require("multi-user.target.wants/darth-live-user.service" in build_text,
        "ISO does not enable live-user creation before the graphical target")
require("graphical.target.wants/darth-live-user.service" not in build_text,
        "Live-user creation must not race LightDM at graphical-target startup")

lightdm = PROFILE / "etc/lightdm/lightdm.conf"
require(lightdm.is_file(), "Darth LightDM seat configuration is missing")
if lightdm.is_file():
    lightdm_text = lightdm.read_text(encoding="utf-8")
    require("autologin-user=darth" in lightdm_text and "autologin-session=darth" in lightdm_text,
            "LightDM does not autologin the unprivileged live user into the Darth desktop session")
    require("autologin-user=root" not in lightdm_text,
            "LightDM must never autologin root")
greeter_text = (PROFILE / "etc/lightdm/lightdm-gtk-greeter.conf").read_text(encoding="utf-8")
require("hide-users=true" in greeter_text and "show-manual-login=false" in greeter_text,
        "Live greeter must hide root/manual login and use the configured Darth autologin")

require("darth-live-user.service" in build and "darth-live-user-setup" in build
        and "/etc/systemd/system/darth-live-user.service" in build,
        "ISO build does not install and correctly enable live-user setup")
require("No root login or account creation is required" in shell.read_text(encoding="utf-8"),
        "Command Deck does not explain the live-session login")


session_script = ROOT / "tools/darth-session"
require(session_script.is_file(), "Darth session launcher is missing")
if session_script.is_file():
    session_text = session_script.read_text(encoding="utf-8")
    require("exec darth-shell" in session_text and "xfwm4" in session_text and "darth-session.log" in session_text,
            "Darth session does not start its own shell with a window manager")
session_entry = ROOT / "packaging/darth.desktop"
require(session_entry.is_file() and "Exec=dbus-run-session -- /usr/local/bin/darth-session" in session_entry.read_text(encoding="utf-8"),
        "Darth desktop session entry is missing or incorrect")
require("darth-session" in build and "usr/share/xsessions" in build,
        "ISO build does not register the dedicated Darth session")
require("darth-session" in installer and "usr/share/xsessions" in installer,
        "Installed-system helper does not offer the Darth session")
if lightdm.is_file():
    require("user-session=darth" in lightdm_text and "autologin-session=darth" in lightdm_text,
            "Live LightDM is not selecting the Darth session")

store_source = (ROOT / "tools/darth-store").read_text(encoding="utf-8")

# Every first-party Store listing must map to a real script and be installed by the ISO.
store_tree = ast.parse(store_source, filename="tools/darth-store")
store_commands = None
for node in store_tree.body:
    if isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Name) and target.id == "DARTH_APPS" for target in node.targets
    ):
        store_commands = [entry[1] for entry in ast.literal_eval(node.value)]
        break
require(store_commands is not None, "Darth Store has no parseable first-party app catalog")
if store_commands is not None:
    for command in store_commands:
        require((ROOT / "tools" / command).is_file(),
                f"Darth Store advertises a missing first-party app: {command}")
        require(command in build, f"ISO build does not install Store app: {command}")

for token in ("DARTH APPS", "Darth Command Deck", "Darth Settings", "Darth Store", "Darth Command Center",
              "Darth Watchtower", "Darth AI Manager", "Darth Notes", "Darth Sentinel", "Darth Red Lab", "Darth Recovery"):
    require(token in store_source, f"Darth Store is missing its built-in app entry: {token}")

welcome_desktop = (ROOT / "packaging/darth-welcome.desktop").read_text(encoding="utf-8")
require("Exec=darth-welcome" in welcome_desktop, "Welcome desktop entry has the wrong command")
welcome_autostart = PROFILE / "etc/skel/.config/autostart/darth-welcome.desktop"
require(not welcome_autostart.exists(),
        "Welcome and Command Deck would compete for the first-login screen")
session_source = session_script.read_text(encoding="utf-8")
require("pipewire.socket" in session_source and "wireplumber.service" in session_source,
        "Darth desktop session does not start PipeWire user services")

for desktop in ("darth-welcome.desktop", "darth-control-center.desktop", "darth-settings.desktop",
                "darth-store.desktop", "darth-watchtower.desktop", "darth-files.desktop"):
    require((ROOT / "packaging" / desktop).is_file(), f"Missing packaged desktop entry: {desktop}")
    require(desktop in build, f"Desktop shortcut is not installed by build.sh: {desktop}")

for name, target in (("store.dockitem", "darth-store.desktop"),
                     ("watchtower.dockitem", "darth-watchtower.desktop"),
                     ("welcome.dockitem", "darth-welcome.desktop")):
    path = PROFILE / "etc/skel/.config/plank/dock1/launchers" / name
    require(path.is_file() and target in path.read_text(encoding="utf-8"),
            f"Dock launcher missing or incorrect: {name}")

if failures:
    for failure in failures:
        print("FAIL:", failure)
    sys.exit(1)
print("PASS: Darth Linux 0.6 identity, Command Deck, live-user autologin, complete first-party app catalog, PipeWire and artwork.")
