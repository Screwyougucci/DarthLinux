#!/usr/bin/env python3
"""Regression tests for repeatable installer copies and user preference preservation."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPERS = ROOT / "scripts/install-helpers.sh"
INSTALLER = ROOT / "scripts/install-custom-tools.sh"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_shell(script: str, *args: Path) -> None:
    result = subprocess.run(
        ["bash", "-c", script, "darth-installer-test", *(str(arg) for arg in args)],
        text=True,
        capture_output=True,
        check=False,
    )
    require(
        result.returncode == 0,
        "Installer copy helper failed:\\n" + result.stdout + result.stderr,
    )


def main() -> int:
    installer = INSTALLER.read_text(encoding="utf-8")
    require(
        'source "$ROOT/scripts/install-helpers.sh"' in installer,
        "Post-install script does not load the tested copy helpers.",
    )
    require(
        'copy_tree_contents "$THEME_SOURCE" "/usr/share/themes/Darth-Command"' in installer,
        "GTK theme is not installed with the repeat-safe content copier.",
    )
    require(
        'copy_tree_contents "$ICON_THEME_SOURCE" "/usr/share/icons/Darth-Command"' in installer,
        "Icon theme is not installed with the repeat-safe content copier.",
    )
    require(
        'copy_missing_tree /etc/skel/.config "$user_config"' in installer,
        "User defaults are not copied with the no-overwrite helper.",
    )
    require(
        'chown -R "$SUDO_USER:$user_group" "$user_config"' in installer,
        "Newly copied defaults are not returned to the target user.",
    )
    require(
        'if [[ -L "$user_config" ]]' in installer,
        "Installer does not protect against a symlinked user configuration directory.",
    )

    with tempfile.TemporaryDirectory(prefix="darth-installer-copy-test-") as temp:
        root = Path(temp)
        source_theme = root / "source-theme"
        target_theme = root / "target-theme"
        (source_theme / "gtk-3.0").mkdir(parents=True)
        (source_theme / "gtk-3.0/gtk.css").write_text("new theme asset\\n", encoding="utf-8")
        (target_theme / "gtk-3.0").mkdir(parents=True)
        (target_theme / "gtk-3.0/gtk.css").write_text("old theme asset\\n", encoding="utf-8")

        run_shell(
            'source "$1"; copy_tree_contents "$2" "$3"; copy_tree_contents "$2" "$3"',
            HELPERS, source_theme, target_theme,
        )
        require(
            (target_theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8") == "new theme asset\\n",
            "Rerunning the installer did not refresh the existing theme asset.",
        )
        require(
            not (target_theme / "source-theme").exists()
            and not (target_theme / "Darth-Command").exists(),
            "Repeat installation nested the source directory inside the active theme.",
        )

        skeleton = root / "skeleton-config"
        user_config = root / "user-config"
        (skeleton / "xfce4").mkdir(parents=True)
        user_config.mkdir()
        (skeleton / "xfce4/xfconf.xml").write_text("default settings\\n", encoding="utf-8")
        (skeleton / "gtk.css").write_text("default theme\\n", encoding="utf-8")
        (user_config / "xfce4").mkdir()
        user_config.chmod(0o700)
        (user_config / "xfce4").chmod(0o700)
        (user_config / "xfce4/xfconf.xml").write_text("my customized settings\\n", encoding="utf-8")

        run_shell(
            'source "$1"; copy_missing_tree "$2" "$3"; copy_missing_tree "$2" "$3"',
            HELPERS, skeleton, user_config,
        )
        require(
            (user_config / "xfce4/xfconf.xml").read_text(encoding="utf-8") == "my customized settings\\n",
            "Installer overwrote an existing user-customized XFCE configuration.",
        )
        require(
            (user_config / "gtk.css").read_text(encoding="utf-8") == "default theme\\n",
            "Installer failed to add a missing default GTK configuration.",
        )
        require(
            user_config.stat().st_mode & 0o777 == 0o700,
            "Existing .config directory permissions were changed.",
        )
        require(
            (user_config / "xfce4").stat().st_mode & 0o777 == 0o700,
            "Existing XFCE directory permissions were changed.",
        )

    print("PASS: repeated theme/icon asset copies update files without nesting directories.")
    print("PASS: user configuration defaults are added only when missing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
