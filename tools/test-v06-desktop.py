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
for package in ("flatpak", "pipewire-audio", "pipewire-alsa", "pipewire-pulse",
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
    require("darth-welcome.desktop" in source, f"{name} does not install the Welcome launcher")
require("SKEL_DIR/Desktop" in build, "ISO build does not create visible desktop shortcuts")
require("darth-store.desktop" in build, "ISO build does not add the Store desktop shortcut")
require("etc/os-release" in installer, "Installer does not install the DarthLinux identity")

store_source = (ROOT / "tools/darth-store").read_text(encoding="utf-8")
for token in ("DARTH APPS", "Darth Settings", "Darth Store", "Darth Command Center",
              "Darth Watchtower", "Darth AI Manager", "Darth Notes"):
    require(token in store_source, f"Darth Store is missing its built-in app entry: {token}")

welcome_desktop = (ROOT / "packaging/darth-welcome.desktop").read_text(encoding="utf-8")
require("Exec=darth-welcome" in welcome_desktop, "Welcome desktop entry has the wrong command")
autostart = PROFILE / "etc/skel/.config/autostart/darth-welcome.desktop"
require(autostart.is_file() and "darth-welcome --first-run" in autostart.read_text(encoding="utf-8"),
        "First-login Welcome autostart is missing")
audio = PROFILE / "etc/skel/.config/autostart/darth-audio-services.desktop"
require(audio.is_file() and "pipewire.socket" in audio.read_text(encoding="utf-8")
        and "wireplumber.service" in audio.read_text(encoding="utf-8"),
        "PipeWire user services are not started in XFCE")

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
print("PASS: Darth Linux 0.6 identity, Command Deck, first-login Welcome, Store shortcuts, PipeWire and artwork.")
