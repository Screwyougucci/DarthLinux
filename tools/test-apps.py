#!/usr/bin/env python3
"""Functional smoke tests for Darth Linux apps. No host firewall or disks are modified."""
from __future__ import annotations
import os, shutil, subprocess, sys, tarfile, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"

def run(args, *, input_text=None, env=None, timeout=30):
    merged = os.environ.copy()
    if env: merged.update(env)
    argv = [str(x) for x in args]
    # Source scripts are installed executable by the installer; CI invokes
    # them through their shebang because Git tracks these source files as data.
    candidate = Path(argv[0])
    if candidate.is_file() and candidate.parent == TOOLS and not os.access(candidate, os.X_OK):
        first = candidate.read_text(encoding="utf-8").splitlines()[0] if candidate.stat().st_size else ""
        if "python" in first:
            argv.insert(0, sys.executable)
        elif "bash" in first or first in ("#!/bin/sh", "#!/usr/bin/env sh"):
            argv.insert(0, "bash")
        else:
            raise AssertionError("Cannot determine test interpreter for " + str(candidate) + ": " + repr(first))
    return subprocess.run(argv, input=input_text, text=True,
        capture_output=True, env=merged, timeout=timeout, check=False)

def fake_command(directory, name, body):
    path = directory / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path

class DarthFunctionalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="darth-qa-")
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"; self.home.mkdir()
        self.bin = self.root / "bin"; self.bin.mkdir()
        self.env = {"HOME": str(self.home), "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", "")}
    def tearDown(self): self.tmp.cleanup()

    def test_security_toolkit_installer_uses_official_repo_packages(self):
        if os.geteuid() != 0:
            self.skipTest("Installer behavior test uses a fake pacman and requires the isolated CI root user.")
        marker = self.root / "pacman-args.txt"
        fake_command(self.bin, "pacman",
            'printf "%s\\n" "$@" > "$DARTH_PACMAN_ARGS"')
        result = run(["bash", ROOT / "scripts/install-security-tools.sh"],
                     input_text="y\n",
                     env={**self.env, "DARTH_PACMAN_ARGS": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = marker.read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[:3], ["-Syu", "--needed", "--"])
        for package in ("arp-scan", "bind-tools", "ssh-audit", "checksec", "gitleaks",
                        "bandit", "wavemon", "testssl.sh"):
            self.assertIn(package, args[3:])
        for unsupported in ("bind", "netdiscover", "ffuf", "dirb", "dnsrecon"):
            self.assertNotIn(unsupported, args[3:])

    def test_installer_session_cancels_on_eof_before_launch(self):
        marker = self.root / "archinstall-called"
        fake_command(self.bin, "archinstall",
            'touch "$DARTH_ARCHINSTALL_MARKER"')
        result = run([TOOLS / "darth-installer-session"], input_text="",
                     env={**self.env, "DARTH_ARCHINSTALL_MARKER": str(marker)})
        self.assertEqual(result.returncode, 130, result.stdout + result.stderr)
        self.assertFalse(marker.exists(), "EOF at the confirmation prompt must not launch archinstall.")
        self.assertIn("cancelled", result.stdout.lower())

    def test_hardware_check_report_and_self_test(self):
        smoke = run([TOOLS / "darth-hwcheck", "--self-test"], env=self.env)
        self.assertEqual(smoke.returncode, 0, smoke.stdout + smoke.stderr)
        report = run([TOOLS / "darth-hwcheck", "--json"], env=self.env)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn('"product": "Darth Linux Hardware Check"', report.stdout)

    def test_scope_scan_blocks_public_and_oversized_ranges(self):
        public = run([TOOLS / "darth-scope-scan", "8.8.8.8/32"], env=self.env)
        self.assertNotEqual(public.returncode, 0)
        self.assertIn("RFC1918 private IPv4", public.stderr + public.stdout)
        wide = run([TOOLS / "darth-scope-scan", "10.0.0.0/8"], env=self.env)
        self.assertNotEqual(wide.returncode, 0)
        self.assertIn("exceeds /24", wide.stderr + wide.stdout)
        excessive_timeout = run([TOOLS / "darth-scope-scan", "192.168.56.0/24", "--timeout", "601"], env=self.env)
        self.assertNotEqual(excessive_timeout.returncode, 0)
        self.assertIn("between 1 and 600", excessive_timeout.stderr + excessive_timeout.stdout)
        for special in ("127.0.0.1/32", "169.254.0.0/24", "0.0.0.0/24"):
            blocked = run([TOOLS / "darth-scope-scan", special], env=self.env)
            self.assertNotEqual(blocked.returncode, 0, special)
            self.assertIn("RFC1918 private", blocked.stderr + blocked.stdout)

    def test_scope_scan_authorized_private_lab_invokes_nmap_safely(self):
        marker = self.root / "nmap-args.txt"
        fake_command(self.bin, "nmap", 'printf "%s\\n" "$@" > "$DARTH_NMAP_MARKER"\nexit 0')
        result = run([TOOLS / "darth-scope-scan", "192.168.56.0/24"],
            input_text="I HAVE PERMISSION\n", env={**self.env, "DARTH_NMAP_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(marker.read_text().splitlines(), ["-sn", "-n", "192.168.56.0/24"])

    def test_recovery_backup_restore_round_trip(self):
        source = self.root / "source"; source.mkdir()
        (source / "hello.txt").write_text("Darth recovery test\n", encoding="utf-8")
        archive = self.root / "backup.tar.gz"
        backup = run([TOOLS / "darth-recovery", "backup", source, archive], env=self.env)
        self.assertEqual(backup.returncode, 0, backup.stdout + backup.stderr)
        destination = self.root / "restored"
        restore = run([TOOLS / "darth-recovery", "restore", archive, destination],
            input_text="RESTORE\n", env=self.env)
        self.assertEqual(restore.returncode, 0, restore.stdout + restore.stderr)
        self.assertEqual((destination / "source" / "hello.txt").read_text(encoding="utf-8"), "Darth recovery test\n")

    def test_recovery_backup_never_overwrites_existing_archive(self):
        source = self.root / "backup-source"
        source.mkdir()
        (source / "file.txt").write_text("new backup", encoding="utf-8")
        archive = self.root / "existing.tar.gz"
        archive.write_bytes(b"keep existing bytes")
        result = run([TOOLS / "darth-recovery", "backup", source, archive], env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(archive.read_bytes(), b"keep existing bytes")
        self.assertEqual(list(self.root.glob(".existing.tar.gz.*.partial")), [])

    def test_recovery_rejects_symlink_pivot_archive(self):
        import io
        archive = self.root / "symlink-pivot.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            link = tarfile.TarInfo("pivot")
            link.type = tarfile.SYMTYPE
            link.linkname = "../outside"
            tf.addfile(link)
            info = tarfile.TarInfo("pivot/escaped.txt")
            payload = b"must not escape"
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        destination = self.root / "pivot-restore"
        result = run([TOOLS / "darth-recovery", "restore", archive, destination],
                     input_text="RESTORE\n", env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "outside" / "escaped.txt").exists())

    def test_recovery_rejects_archive_path_traversal(self):
        import io
        archive = self.root / "unsafe.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("../escaped.txt"); payload = b"must not escape"; info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        destination = self.root / "restore-target"
        result = run([TOOLS / "darth-recovery", "restore", archive, destination],
            input_text="RESTORE\n", env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "escaped.txt").exists())

    def test_sentinel_clean_scan_detection_and_quarantine(self):
        fake_command(self.bin, "clamscan",
            'if [ "$DARTH_TEST_DETECT" = "1" ]; then printf "%s: Eicar-Test-Signature FOUND\\n" "$DARTH_TEST_TARGET"; exit 1; '
            'else printf "%s: OK\\n" "$DARTH_TEST_TARGET"; exit 0; fi')
        target = self.root / "sample.txt"; target.write_text("harmless test fixture", encoding="utf-8")
        base_env = {**self.env, "DARTH_TEST_TARGET": str(target), "DARTH_TEST_DETECT": "0"}
        clean = run([TOOLS / "darth-sentinel", target], env=base_env)
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertTrue(target.exists())
        detected = run([TOOLS / "darth-sentinel", target], env={**base_env, "DARTH_TEST_DETECT": "1"})
        self.assertEqual(detected.returncode, 1, detected.stdout + detected.stderr)
        self.assertTrue(target.exists(), "Sentinel must not move files without --quarantine")
        quarantined = run([TOOLS / "darth-sentinel", target, "--quarantine"],
            input_text="QUARANTINE FILES\n", env={**base_env, "DARTH_TEST_DETECT": "1"})
        self.assertEqual(quarantined.returncode, 0, quarantined.stdout + quarantined.stderr)
        self.assertFalse(target.exists())
        manifest = self.home / ".local/share/darth/quarantine/manifest.jsonl"
        self.assertTrue(manifest.is_file())
        self.assertIn("Eicar-Test-Signature", manifest.read_text(encoding="utf-8"))

    def test_guardian_enable_and_disable_are_confirmed_and_scoped(self):
        if os.geteuid() != 0:
            self.skipTest("Guardian enable/disable integration test requires root in the isolated CI container.")

        calls = self.root / "guardian-calls.txt"
        fake_command(self.bin, "systemctl",
            'printf "systemctl %s\\n" "$*" >> "$DARTH_GUARDIAN_CALLS"; if [ "$1" = "is-active" ]; then exit 1; fi; exit 0')
        fake_command(self.bin, "nft",
            'printf "nft %s\\n" "$*" >> "$DARTH_GUARDIAN_CALLS"; exit 0')

        enable = run([TOOLS / "darth-guardian", "enable"],
            input_text="ENABLE FIREWALL\n",
            env={**self.env, "DARTH_GUARDIAN_CALLS": str(calls)})
        self.assertEqual(enable.returncode, 0, enable.stdout + enable.stderr)
        enabled_calls = calls.read_text(encoding="utf-8").splitlines()
        self.assertEqual(enabled_calls, [
            "systemctl enable nftables",
            "systemctl is-active --quiet nftables",
            "systemctl start nftables",
        ])

        calls.write_text("", encoding="utf-8")
        disable = run([TOOLS / "darth-guardian", "disable"],
            input_text="DISABLE FIREWALL\n",
            env={**self.env, "DARTH_GUARDIAN_CALLS": str(calls)})
        self.assertEqual(disable.returncode, 0, disable.stdout + disable.stderr)
        self.assertEqual(calls.read_text(encoding="utf-8").splitlines(),
            ["nft list table inet darth_filter", "nft destroy table inet darth_filter"])

        calls.write_text("", encoding="utf-8")
        cancelled = run([TOOLS / "darth-guardian", "disable"],
            input_text="NO\n",
            env={**self.env, "DARTH_GUARDIAN_CALLS": str(calls)})
        self.assertNotEqual(cancelled.returncode, 0)
        self.assertEqual(calls.read_text(encoding="utf-8"), "",
            "Cancelled firewall change must not invoke nft or systemctl.")


    def test_guardian_disable_when_already_absent_is_safe(self):
        calls = self.root / "guardian-absent-calls.txt"
        fake_command(self.bin, "nft",
            'printf "nft %s\\n" "$*" >> "$DARTH_GUARDIAN_CALLS"; if [ "$1" = "list" ]; then exit 1; fi; exit 0')
        result = run([TOOLS / "darth-guardian", "disable"],
                     input_text="DISABLE FIREWALL\n",
                     env={**self.env, "DARTH_GUARDIAN_CALLS": str(calls)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("already absent", result.stdout)
        self.assertEqual(calls.read_text(encoding="utf-8").splitlines(),
                         ["nft list table inet darth_filter"])

    def test_recovery_rejects_archives_with_too_many_entries(self):
        archive = self.root / "too-many-entries.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            for index in range(10001):
                info = tarfile.TarInfo(f"entry-{index}")
                info.size = 0
                tf.addfile(info)
        destination = self.root / "limited-restore"
        result = run([TOOLS / "darth-recovery", "restore", archive, destination],
                     input_text="RESTORE\n", env=self.env, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("10,000-entry", result.stdout + result.stderr)
        self.assertFalse(any(destination.iterdir()) if destination.exists() else False)

    def test_recovery_rejects_archives_over_expanded_size_limit(self):
        import gzip
        archive = self.root / "oversized.tar.gz"
        member = tarfile.TarInfo("oversized.bin")
        member.size = 2 * 1024 * 1024 * 1024 + 1
        # A header-only fixture is sufficient: restore must reject the declared
        # expanded size before trying to read or extract the file payload.
        with gzip.open(archive, "wb") as stream:
            stream.write(member.tobuf())
            stream.write(bytes(1024))
        destination = self.root / "oversized-restore"
        result = run([TOOLS / "darth-recovery", "restore", archive, destination],
                     input_text="RESTORE\n", env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("2 GiB expanded", result.stdout + result.stderr)
        self.assertFalse(any(destination.iterdir()) if destination.exists() else False)

    def test_recovery_noninteractive_restore_cancels_cleanly(self):
        import io
        archive = self.root / "noninteractive.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            info = tarfile.TarInfo("safe.txt")
            payload = b"safe"
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        destination = self.root / "noninteractive-restore"
        result = run([TOOLS / "darth-recovery", "restore", archive, destination],
                     input_text="", env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cancelled", result.stdout + result.stderr)
        self.assertFalse(destination.exists())

    def test_redlab_detects_tshark_from_wireshark_cli(self):
        fake_command(self.bin, "tshark", "exit 0")
        result = run([TOOLS / "darth-redlab"], env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[OK] tshark", result.stdout)
        self.assertIn("wireshark-cli provides tshark", result.stdout)

    def test_firewall_invalid_state_drop_precedes_guest_exceptions(self):
        config = (ROOT / "profiles/darth/airootfs/etc/nftables.conf").read_text(encoding="utf-8")
        self.assertLess(config.index("ct state invalid drop"), config.index('iifname "virbr*" udp dport'))
        self.assertLess(config.index("ct state invalid drop"), config.index("ct state established,related accept"))

    def test_firewall_limits_libvirt_guest_access(self):
        config = (ROOT / "profiles/darth/airootfs/etc/nftables.conf").read_text(encoding="utf-8")
        self.assertIn('iifname "virbr*" udp dport { 53, 67, 547 } accept', config)
        self.assertIn('iifname "virbr*" tcp dport 53 accept', config)
        self.assertNotIn('iifname "virbr*" accept', config)


    def test_guardian_status_reports_darth_table(self):
        fake_command(self.bin, "nft", 'printf "table inet darth_filter { }\\n"\nexit 0')
        fake_command(self.bin, "systemctl", 'printf "active\\n"\nexit 0')
        result = run([TOOLS / "darth-guardian", "status"], env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Darth firewall: active", result.stdout)
        self.assertIn("nftables service: active", result.stdout)

    def test_av_scanner_runs_fixture_and_preserves_target(self):
        fake_command(self.bin, "systemctl", "exit 1")
        fake_command(self.bin, "freshclam", "echo 'fixture updater unavailable' >&2\nexit 1")
        fake_command(self.bin, "clamscan", 'echo "$*" >> "$DARTH_CLAMSCAN_ARGS"\nexit 0')
        target = self.root / "av-sample.txt"; target.write_text("harmless AV fixture", encoding="utf-8")
        args_log = self.root / "clamscan-args.txt"
        result = run([TOOLS / "darth-av-scan", target],
            env={**self.env, "DARTH_CLAMSCAN_ARGS": str(args_log)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Scanning:", result.stdout)
        self.assertTrue(target.exists())
        self.assertIn("--infected --recursive", args_log.read_text())

    def test_gtk_apps_start_and_remain_alive(self):
        required = ("xvfb-run", "dbus-run-session", "timeout")
        missing = [name for name in required if not shutil.which(name)]
        if missing: self.fail("GTK runtime test dependencies missing: " + ", ".join(missing))
        apps = ("darth-ai-manager", "darth-control-center", "darth-driver-manager",
            "darth-notes", "darth-proxy", "darth-settings", "darth-store", "darth-watchtower")
        failures = []
        for app in apps:
            result = run(["xvfb-run", "-a", "dbus-run-session", "--", "timeout",
                "--signal=TERM", "--kill-after=2s", "5s", sys.executable, TOOLS / app],
                env=self.env, timeout=12)
            if result.returncode != 124:
                failures.append(f"{app}: exit {result.returncode}\n{result.stdout}\n{result.stderr}")
        self.assertFalse(failures, "\n\n".join(failures))

    def test_read_only_diagnostics_and_red_lab(self):
        for app in ("darth-audit", "darth-privacy", "darth-redlab"):
            result = run([TOOLS / app], env=self.env, timeout=20)
            self.assertEqual(result.returncode, 0, app + "\n" + result.stdout + result.stderr)

    def test_file_and_terminal_launchers_forward_arguments(self):
        marker = self.root / "launcher-args.txt"
        fake_command(self.bin, "thunar",
            'printf "%s\\n" "$GTK_THEME" > "$DARTH_LAUNCH_MARKER"; printf "<%s>\\n" "$@" >> "$DARTH_LAUNCH_MARKER"')
        file_arg = self.root / "folder with spaces"
        result = run([TOOLS / "darth-files", file_arg],
            env={**self.env, "DARTH_LAUNCH_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stderr)
        values = marker.read_text().splitlines()
        self.assertEqual(values, ["Darth-Command", f"<{file_arg}>"])

        fake_command(self.bin, "xfce4-terminal",
            'printf "%s\\n" "$@" > "$DARTH_LAUNCH_MARKER"')
        result = run([TOOLS / "darth-terminal", "--working-directory", str(self.root)],
            env={**self.env, "DARTH_LAUNCH_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(marker.read_text().splitlines(),
            ["--icon=darth-linux", "--title=DARTH // TERMINAL", "--working-directory", str(self.root)])

    def test_lockdown_uses_available_session_lock(self):
        marker = self.root / "lock-called"
        fake_command(self.bin, "xflock4", 'printf locked > "$DARTH_LOCK_MARKER"\nexit 0')
        result = run([TOOLS / "darth-lockdown"],
            env={**self.env, "DARTH_LOCK_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(marker.read_text(), "locked")

    def test_lockdown_falls_back_when_xfce_locker_fails(self):
        calls = self.root / "lock-fallback-calls.txt"
        fake_command(self.bin, "xflock4",
            'printf "xfce\\n" >> "$DARTH_LOCK_CALLS"; exit 1')
        fake_command(self.bin, "loginctl",
            'printf "loginctl %s\\n" "$*" >> "$DARTH_LOCK_CALLS"; exit 0')
        result = run([TOOLS / "darth-lockdown"],
            env={**self.env, "DARTH_LOCK_CALLS": str(calls)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(calls.read_text(encoding="utf-8").splitlines(),
                         ["xfce", "loginctl lock-session"])

    def test_lockdown_fails_if_all_available_lockers_fail(self):
        fake_command(self.bin, "xflock4", "exit 1")
        fake_command(self.bin, "loginctl", "exit 1")
        result = run([TOOLS / "darth-lockdown"], env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No supported session-lock command succeeded",
                      result.stdout + result.stderr)

    def test_installer_launcher_and_session_use_safe_wrapper(self):
        marker = self.root / "installer-args.txt"
        fake_command(self.bin, "xfce4-terminal", 'printf "%s\\n" "$@" > "$DARTH_INSTALLER_MARKER"\nexit 0')
        fake_command(self.bin, "darth-installer-session", "exit 0")
        result = run([TOOLS / "darth-installer"], env={**self.env, "DARTH_INSTALLER_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = marker.read_text().splitlines()
        self.assertIn("--hold", args)
        self.assertTrue(any(arg == "darth-installer-session" or arg == "--command=darth-installer-session" for arg in args))

        # Exercise the session script with a fake archinstall binary, never the real installer.
        fake_command(self.bin, "archinstall", 'printf launched > "$DARTH_ARCHINSTALL_MARKER"\nexit 0')
        fake_command(self.bin, "sudo", 'printf "%s\\n" "$@" > "$DARTH_SUDO_MARKER"\nexit 0')
        marker2 = self.root / "archinstall-called"
        result = run([TOOLS / "darth-installer-session"], input_text="\n\n",
            env={**self.env, "TERM": "xterm", "DARTH_ARCHINSTALL_MARKER": str(marker2),
                 "DARTH_SUDO_MARKER": str(self.root / "sudo-args.txt")}, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # CI containers run as root; otherwise the fake sudo wrapper safely intercepts it.
        if marker2.exists():
            self.assertEqual(marker2.read_text(), "launched")
        else:
            self.assertIn("archinstall", (self.root / "sudo-args.txt").read_text())

    def test_center_dashboard_runs_until_stopped(self):
        env = {**self.env, "TERM": "xterm", "PYTHONUNBUFFERED": "1"}
        result = run(["timeout", "--signal=TERM", "2s", sys.executable, TOOLS / "darth-center"],
            env=env, timeout=6)
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)

    def test_runtime_regressions_are_guarded(self):
        ai_source = (TOOLS / "darth-ai-manager").read_text(encoding="utf-8")
        self.assertIn("import threading", ai_source)
        proxy_source = (TOOLS / "darth-proxy").read_text(encoding="utf-8")
        self.assertIn("Firefox does not accept HTTP proxy credentials", proxy_source)

    def test_audit_reports_os_kernel_firewall_network_storage_and_ssh(self):
        fake_command(self.bin, "uname", 'printf "fixture-kernel\\n"')
        fake_command(self.bin, "systemctl", 'printf "active\\n"')
        fake_command(self.bin, "lsblk", 'printf "nvme0n1 disk crypto_LUKS /\\n"')
        fake_command(self.bin, "ss", 'printf "LISTEN 127.0.0.1:22\\n"')
        fake_command(self.bin, "sshd", 'printf "permitrootlogin no\\npasswordauthentication no\\n"')
        result = run([TOOLS / "darth-audit"], env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for expected in ("[OS]", "[Kernel] fixture-kernel", "[Firewall] active",
                         "[Network manager] active", "crypto_LUKS",
                         "LISTEN 127.0.0.1:22", "passwordauthentication no",
                         "Read-only snapshot only"):
            self.assertIn(expected, result.stdout)

    def test_privacy_report_reads_only_network_and_service_state(self):
        marker = self.root / "privacy-calls.txt"
        fake_command(self.bin, "ss",
            'printf "LISTEN 127.0.0.1:8080\\n"; printf "ss\\n" >> "$DARTH_PRIVACY_CALLS"')
        fake_command(self.bin, "nmcli",
            'printf "home-wifi:802-11-wireless:wlan0\\n"; printf "nmcli\\n" >> "$DARTH_PRIVACY_CALLS"')
        fake_command(self.bin, "systemctl",
            'printf "NetworkManager.service enabled\\n"; printf "systemctl\\n" >> "$DARTH_PRIVACY_CALLS"')
        result = run([TOOLS / "darth-privacy"],
            env={**self.env, "DARTH_PRIVACY_CALLS": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Listening network sockets", result.stdout)
        self.assertIn("127.0.0.1:8080", result.stdout)
        self.assertIn("home-wifi", result.stdout)
        self.assertIn("NetworkManager.service enabled", result.stdout)
        self.assertIn("No settings were changed", result.stdout)
        self.assertEqual(set(marker.read_text().splitlines()), {"ss", "nmcli", "systemctl"})

    def test_red_lab_inventory_marks_available_and_missing_tools(self):
        fake_command(self.bin, "nmap", "exit 0")
        fake_command(self.bin, "tcpdump", "exit 0")
        result = run([TOOLS / "darth-redlab"], env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[OK] nmap", result.stdout)
        self.assertIn("[OK] tcpdump", result.stdout)
        self.assertIn("[--] tshark not installed", result.stdout)
        self.assertIn("darth-scope-scan 192.168.56.0/24", result.stdout)
        self.assertIn("AUTHORIZED TESTING", result.stdout)

    def test_installer_wrapper_launches_only_the_safe_session_terminal(self):
        marker = self.root / "installer-wrapper-args.txt"
        fake_command(self.bin, "xfce4-terminal",
            'printf "%s\\n" "$@" > "$DARTH_INSTALLER_WRAPPER_MARKER"')
        fake_command(self.bin, "darth-installer-session", "exit 0")
        result = run([TOOLS / "darth-installer"],
            env={**self.env, "DARTH_INSTALLER_WRAPPER_MARKER": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = marker.read_text(encoding="utf-8").splitlines()
        self.assertIn("--hold", args)
        self.assertIn("--icon=darth-linux", args)
        self.assertTrue(any("darth-installer-session" in arg for arg in args))

    def test_center_dashboard_metrics_and_firewall_error_states(self):
        import runpy
        center = runpy.run_path(str(TOOLS / "darth-center"), run_name="darth_center_test")
        self.assertRegex(center["memory"](), r"MiB used / .* MiB total")
        self.assertRegex(center["cpu"](), r"^[0-9]+(?:\.[0-9]+)?%$")
        center["subprocess"] = type("FakeSubprocess", (), {
            "run": staticmethod(lambda *args, **kwargs: type("Result", (), {
                "returncode": 1, "stdout": "", "stderr": "No such file or directory"
            })()),
            "TimeoutExpired": subprocess.TimeoutExpired,
        })
        self.assertEqual(center["firewall_rules_status"](), "not loaded")
        self.assertTrue(center["command"](["uname", "-r"]))
        self.assertIsInstance(center["clam_db_time"](), str)

    def test_av_scan_rejects_missing_target_before_running_any_scanner(self):
        result = run([TOOLS / "darth-av-scan"], env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage: darth-av-scan", result.stderr)


    def test_sentinel_refuses_top_level_symlink(self):
        real = self.root / "real.txt"
        real.write_text("benign fixture", encoding="utf-8")
        link = self.root / "linked.txt"
        link.symlink_to(real)
        fake_command(self.bin, "clamscan", "exit 0")
        result = run([TOOLS / "darth-sentinel", link], env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr.lower())
        self.assertTrue(real.exists())

    def test_sentinel_exclusions_are_forwarded_to_clamav(self):
        marker = self.root / "clam-args.txt"
        fake_command(self.bin, "clamscan", 'printf "%s\\n" "$@" > "$DARTH_CLAM_ARGS"; exit 0')
        target = self.root / "scan-me"
        target.mkdir()
        result = run([TOOLS / "darth-sentinel", target, "--exclude", ".*\\.tmp$",
                      "--exclude-dir", ".*/cache(/.*)?$"],
                     env={**self.env, "DARTH_CLAM_ARGS": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = marker.read_text(encoding="utf-8").splitlines()
        self.assertIn("--exclude=.*\\.tmp$", args)
        self.assertIn("--exclude-dir=.*/cache(/.*)?$", args)


    def test_sentinel_unparsed_detection_status_is_not_clean(self):
        fake_command(self.bin, "clamscan", "exit 1")
        target = self.root / "unparsed-detection.txt"
        target.write_text("fixture", encoding="utf-8")
        result = run([TOOLS / "darth-sentinel", target], env=self.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to report a clean scan", result.stderr.lower())
        self.assertTrue(target.exists())


    def test_sentinel_scanner_errors_do_not_look_clean(self):
        fake_command(self.bin, "clamscan", 'echo "Permission denied" >&2; exit 2')
        target = self.root / "restricted.txt"
        target.write_text("fixture", encoding="utf-8")
        result = run([TOOLS / "darth-sentinel", target], env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("failed with exit code 2", result.stderr)
        self.assertTrue(target.exists())

    def test_sentinel_quarantine_can_be_restored_without_overwrite(self):
        target = self.root / "restore-me.txt"
        target.write_text("harmless reversible fixture", encoding="utf-8")
        fake_command(self.bin, "clamscan",
            'printf "%s: Eicar-Test-Signature FOUND\\n" "$DARTH_TEST_TARGET"; exit 1')
        env = {**self.env, "DARTH_TEST_TARGET": str(target)}
        moved = run([TOOLS / "darth-sentinel", target, "--quarantine"],
                    input_text="QUARANTINE FILES\n", env=env)
        self.assertEqual(moved.returncode, 0, moved.stdout + moved.stderr)
        self.assertFalse(target.exists())
        quarantine = self.home / ".local/share/darth/quarantine"
        stored = next(p for p in quarantine.iterdir() if p.name != "manifest.jsonl")
        restored = run([TOOLS / "darth-sentinel", "--restore", stored.name], env=env)
        self.assertEqual(restored.returncode, 0, restored.stdout + restored.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "harmless reversible fixture")
        moved_again = run([TOOLS / "darth-sentinel", target, "--quarantine"],
                          input_text="QUARANTINE FILES\n", env=env)
        self.assertEqual(moved_again.returncode, 0, moved_again.stdout + moved_again.stderr)
        target.write_text("do not overwrite", encoding="utf-8")
        stored2 = next(p for p in quarantine.iterdir() if p.name != "manifest.jsonl")
        blocked = run([TOOLS / "darth-sentinel", "--restore", stored2.name], env=env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), "do not overwrite")

    def test_scope_scan_propagates_nmap_failure(self):
        fake_command(self.bin, "nmap", "exit 7")
        result = run([TOOLS / "darth-scope-scan", "192.168.56.0/24"],
                     input_text="I HAVE PERMISSION\n", env=self.env)
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn("Nmap failed", result.stderr)

    def test_scope_scan_timeout_is_reported(self):
        fake_command(self.bin, "nmap", "exec sleep 5")
        result = run([TOOLS / "darth-scope-scan", "192.168.56.0/24", "--timeout", "1"],
                     input_text="I HAVE PERMISSION\n", env=self.env, timeout=4)
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        self.assertIn("timed out", result.stderr.lower())

    def test_scope_scan_missing_authorization_is_safe(self):
        fake_command(self.bin, "nmap", "exit 0")
        result = run([TOOLS / "darth-scope-scan", "192.168.56.0/24"],
                     input_text="", env=self.env)
        self.assertEqual(result.returncode, 130)
        self.assertIn("no scan was started", result.stderr)



    def test_sentinel_timeout_does_not_quarantine_or_report_clean(self):
        fake_command(self.bin, "clamscan", "sleep 5; exit 0")
        target = self.root / "slow-scan.txt"
        target.write_text("must remain untouched", encoding="utf-8")
        result = run([TOOLS / "darth-sentinel", target, "--timeout", "1"],
                     env=self.env, timeout=4)
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        self.assertIn("timed out", result.stderr.lower())
        self.assertTrue(target.exists())
        self.assertFalse((self.home / ".local/share/darth/quarantine").exists())



    def test_av_scan_rejects_top_level_symlink(self):
        real = self.root / "av-real.txt"
        real.write_text("benign", encoding="utf-8")
        link = self.root / "av-link.txt"
        link.symlink_to(real)
        result = run([TOOLS / "darth-av-scan", link], env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symbolic link", result.stderr.lower())
        self.assertTrue(real.exists())

    def test_av_scan_forwards_exclusions_and_timeout(self):
        marker = self.root / "av-args.txt"
        fake_command(self.bin, "systemctl", "exit 1")
        fake_command(self.bin, "freshclam", "exit 1")
        fake_command(self.bin, "clamscan", 'printf "%s\\n" "$*" > "$DARTH_AV_ARGS"; exit 0')
        target = self.root / "av-dir"
        target.mkdir()
        result = run([TOOLS / "darth-av-scan", "--timeout", "15", "--exclude", ".*\\.tmp$",
                      "--exclude-dir", ".*/cache(/.*)?$", target],
                     env={**self.env, "DARTH_AV_ARGS": str(marker)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        args = marker.read_text(encoding="utf-8")
        self.assertIn("--exclude=.*\\.tmp$", args)
        self.assertIn("--exclude-dir=.*/cache(/.*)?$", args)
        self.assertIn("--follow-file-symlinks=0", args)

    def test_av_scan_timeout_is_not_reported_clean(self):
        fake_command(self.bin, "systemctl", "exit 1")
        fake_command(self.bin, "freshclam", "exit 1")
        fake_command(self.bin, "clamscan", "sleep 5; exit 0")
        target = self.root / "slow-av.txt"
        target.write_text("keep me", encoding="utf-8")
        result = run([TOOLS / "darth-av-scan", "--timeout", "1", target],
                     env=self.env, timeout=4)
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        self.assertIn("timed out", result.stderr.lower())
        self.assertTrue(target.exists())


    def test_real_clamav_eicar_detection_and_benign_false_positive_check(self):
        clamscan = shutil.which("clamscan")
        self.assertIsNotNone(clamscan, "CI installs ClamAV; a missing real scanner is a test failure.")
        eicar_bytes = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
        database = self.root / "clamav-test-db"
        database.mkdir()
        signature = database / "darth-eicar-test.ndb"
        signature.write_text("Darth.Test.EICAR:0:*:" + eicar_bytes.hex() + "\n", encoding="ascii")
        eicar = self.root / "eicar.com"
        eicar.write_bytes(eicar_bytes)
        benign = self.root / "ordinary-notes.txt"
        benign.write_text("A harmless note about Linux package management.\\n", encoding="utf-8")
        detected = subprocess.run([clamscan, "--database", str(database), "--infected", "--no-summary", "--", str(eicar)],
                                  text=True, capture_output=True, timeout=30, check=False)
        clean = subprocess.run([clamscan, "--database", str(database), "--infected", "--no-summary", "--", str(benign)],
                               text=True, capture_output=True, timeout=30, check=False)
        self.assertEqual(detected.returncode, 1, detected.stdout + detected.stderr)
        self.assertRegex(detected.stdout, r"Darth\.Test\.EICAR(?:\.UNOFFICIAL)? FOUND")
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertNotIn("FOUND", clean.stdout)
        self.assertTrue(eicar.exists(), "Scanner must detect without deleting its fixture.")
        self.assertTrue(benign.exists(), "Scanner must leave benign files untouched.")

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DarthFunctionalTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
