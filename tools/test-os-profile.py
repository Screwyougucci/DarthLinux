#!/usr/bin/env python3
"""Regression-test the live ISO and installed-system integration contract."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def read(relative: str) -> str:
    path = ROOT / relative
    require(path.is_file(), f"Required OS integration file is missing: {relative}")
    return path.read_text(encoding="utf-8")


def main() -> int:
    packages = {
        line.strip()
        for line in read("profiles/darth/packages.x86_64").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    required_packages = {
        "base", "linux", "linux-firmware", "lightdm", "xfce4-session",
        "networkmanager", "nftables", "clamav", "nmap", "python",
    }
    require(required_packages <= packages, "Live ISO package list is missing: " + ", ".join(sorted(required_packages - packages)))
    require("mesa" in packages and "libva-mesa-driver" not in packages,
            "Mesa VA-API support must be requested through the actual mesa package, not its virtual provide.")
    require("util-linux" in packages and "rfkill" not in packages,
            "rfkill is supplied by util-linux and is not a standalone Arch package.")

    workflow = read(".github/workflows/build-iso.yml")
    require('pacman -Si -- "${profile_packages[@]}"' in workflow,
            "CI must resolve every live ISO package against official Arch repositories.")
    require('pacman -Si -- "${toolkit_packages[@]}"' in workflow,
            "CI must resolve every optional toolkit package against official Arch repositories.")

    require('grep -Ev "^[[:space:]]*(#|$)"' in workflow
            and 'sed -n "/^packages=(/,/^)/p"' in workflow
            and "tail -n +2 | head -n -1 | xargs -n1" in workflow,
            "Embedded CI package-list parsing must remain valid inside the single-quoted bash -c script.")

    build = read("build.sh")
    require("DARTH_CI_SERIAL_CONSOLE" in build and "console=ttyS0,115200n8" in build,
            "Build script cannot enable serial diagnostics for headless ISO boot tests.")
    for required in (
        'cp -a "$PROFILE_DIR/airootfs/." "$TMP_PROFILE/airootfs/"',
        'ln -sf /usr/lib/systemd/system/graphical.target "$TMP_PROFILE/airootfs/etc/systemd/system/default.target"',
        'ln -sf /usr/lib/systemd/system/lightdm.service "$TMP_PROFILE/airootfs/etc/systemd/system/display-manager.service"',
        'ln -sf /usr/lib/systemd/system/lightdm.service "$TMP_PROFILE/airootfs/etc/systemd/system/graphical.target.wants/lightdm.service"',
        'NetworkManager.service nftables.service',
        'virtqemud.socket virtnetworkd.socket virtstoraged.socket',
        'ln -sfn ../default.xml "$LIBVIRT_NETWORKS/autostart/default.xml"',
    ):
        require(required in build, "Live image build is missing an OS integration step: " + required)

    installer = read("scripts/install-custom-tools.sh")
    require('cp -a "$THEME_SOURCE/." /usr/share/themes/Darth-Command/' in installer,
            "Repeated installation must merge theme contents without creating a nested theme directory.")
    require('cp -a "$ICON_THEME_SOURCE/." /usr/share/icons/Darth-Command/' in installer,
            "Repeated installation must merge icon-theme contents without creating a nested theme directory.")
    require("systemctl set-default graphical.target" in installer, "Installed system does not select the graphical target.")
    require("systemctl enable NetworkManager.service nftables.service lightdm.service" in installer,
            "Installed system does not enable networking, firewall, and LightDM.")

    # The checked-in text placeholders are converted to actual systemd symlinks by build.sh.
    network_link = read("profiles/darth/airootfs/etc/systemd/system/multi-user.target.wants/NetworkManager.service")
    firewall_link = read("profiles/darth/airootfs/etc/systemd/system/multi-user.target.wants/nftables.service")
    require("NetworkManager.service" in network_link, "NetworkManager live-service link target is incorrect.")
    require("nftables.service" in firewall_link, "nftables live-service link target is incorrect.")

    firewall = read("profiles/darth/airootfs/etc/nftables.conf")
    for required in (
        "destroy table inet darth_filter",
        'iifname "lo" accept',
        "ct state established,related accept",
        "type filter hook input priority filter; policy drop;",
        "type filter hook output priority filter; policy accept;",
    ):
        require(required in firewall, "Firewall baseline is missing: " + required)
    require("flush ruleset" not in firewall, "Darth firewall must not flush rules owned by other applications.")
    require('iifname "virbr*" udp dport { 53, 67, 547 } accept' in firewall,
            "Libvirt guest bridge access must be limited to host DNS/DHCP UDP ports.")
    require('iifname "virbr*" tcp dport 53 accept' in firewall,
            "Libvirt guest bridge access must be limited to host DNS TCP.")
    require('iifname "virbr*" accept' not in firewall,
            "Libvirt guest bridge must not have unrestricted access to host services.")

    greeter = read("profiles/darth/airootfs/etc/lightdm/lightdm-gtk-greeter.conf")
    require("theme-name=Darth-Command" in greeter, "Live login screen does not use the Darth theme.")
    require((ROOT / "profiles/darth/airootfs/usr/share/themes/Darth-Command/gtk-3.0/gtk.css").is_file(),
            "Darth GTK 3 theme assets are missing.")
    require((ROOT / "profiles/darth/airootfs/usr/share/icons/Darth-Command/index.theme").is_file(),
            "Darth icon theme assets are missing.")

    print("PASS: ISO package set includes the Linux base, XFCE/LightDM, NetworkManager, nftables, and ClamAV.")
    print("PASS: build and post-install scripts configure graphical boot, networking, firewall, and libvirt.")
    print("PASS: firewall defaults deny unsolicited inbound traffic without flushing other apps' tables.")
    print("PASS: LightDM and Darth theme assets are present.")
    print("NOTE: this verifies the image integration contract; actual boot, display, Wi-Fi, audio, and hardware still need VM/physical tests.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"OS PROFILE TEST FAILED: {exc}", file=sys.stderr)
        raise
