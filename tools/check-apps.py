#!/usr/bin/env python3
"""Static regression checks for every bundled Darth Linux application."""
from __future__ import annotations

import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
failures: list[str] = []
checked_python = checked_shell = 0


def fail(message: str) -> None:
    failures.append(message)
    print(f"FAIL: {message}")


# Check every shipped application, not a manually maintained subset.
apps = sorted(p for p in TOOLS.glob("darth-*") if p.is_file())
if not apps:
    fail("No darth-* application files were found")

for app in apps:
    try:
        source = app.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"{app.relative_to(ROOT)} cannot be read: {exc}")
        continue
    first = source.splitlines()[0] if source.splitlines() else ""
    try:
        if "python" in first:
            compile(source, str(app), "exec")
            checked_python += 1
        elif "bash" in first or first in ("#!/bin/sh", "#!/usr/bin/env sh"):
            result = subprocess.run(["bash", "-n", str(app)], text=True, capture_output=True)
            if result.returncode:
                fail(f"{app.relative_to(ROOT)} shell syntax: {result.stderr.strip()}")
            else:
                checked_shell += 1
        else:
            fail(f"{app.relative_to(ROOT)} has an unsupported or missing interpreter: {first!r}")
    except SyntaxError as exc:
        fail(f"{app.relative_to(ROOT)} Python syntax at line {exc.lineno}: {exc.msg}")

# Desktop launchers must point to an application that is actually shipped.
packaging = ROOT / "packaging"
for desktop in sorted(packaging.glob("*.desktop")):
    text = desktop.read_text(encoding="utf-8")
    match = re.search(r"^Exec=(?:[^\s]*\s+)*(?:/usr/local/bin/)?(darth-[A-Za-z0-9_-]+)", text, re.M)
    if match and not (TOOLS / match.group(1)).is_file():
        fail(f"{desktop.relative_to(ROOT)} launches missing app {match.group(1)}")

# The live image packages every app. The ephemeral live-account bootstrap is
# intentionally excluded from the installed-system helper: it must never create
# a passwordless temporary account on an already-installed machine.
for app in apps:
    if app.name not in (ROOT / "build.sh").read_text(encoding="utf-8"):
        fail(f"build.sh does not include {app.name}")

installed_only_exclusions = {"darth-live-user-setup"}
installer_text = (ROOT / "scripts/install-custom-tools.sh").read_text(encoding="utf-8")
for app in apps:
    if app.name in installed_only_exclusions:
        if app.name in installer_text:
            fail(f"installed-system helper must not install live-only tool {app.name}")
        continue
    if app.name not in installer_text:
        fail(f"scripts/install-custom-tools.sh does not include {app.name}")

# Check shell scripts that participate in building/installing the OS.
shell_scripts = [ROOT / "build.sh", *sorted((ROOT / "scripts").glob("*.sh"))]
for script in shell_scripts:
    result = subprocess.run(["bash", "-n", str(script)], text=True, capture_output=True)
    if result.returncode:
        fail(f"{script.relative_to(ROOT)} shell syntax: {result.stderr.strip()}")

# Validate SVG and XML assets before they enter the live image.
asset_roots = [
    ROOT / "profiles/darth/airootfs/usr/share",
    ROOT / "profiles/darth/boot",
    ROOT / "profiles/darth/airootfs/etc/skel/.config/xfce4",
]
for asset_root in asset_roots:
    if not asset_root.exists():
        continue
    for asset in asset_root.rglob("*"):
        if not asset.is_file() or asset.suffix.lower() not in (".svg", ".xml"):
            continue
        try:
            ET.parse(asset)
        except (ET.ParseError, OSError) as exc:
            fail(f"{asset.relative_to(ROOT)} is invalid XML/SVG: {exc}")

print(f"Checked {len(apps)} applications: {checked_python} Python, {checked_shell} shell.")
if failures:
    print(f"{len(failures)} regression check(s) failed.")
    sys.exit(1)
print("All app, launcher, packaging, shell, XML and SVG checks passed.")
