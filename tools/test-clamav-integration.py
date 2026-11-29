#!/usr/bin/env python3
"""Integration-test Darth antivirus apps with the real ClamAV engine and a local EICAR signature."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
# The standard harmless EICAR antivirus test string; this is not executable malware.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def require(condition: bool, message: str, result: subprocess.CompletedProcess[str] | None = None) -> None:
    if condition:
        return
    detail = ""
    if result is not None:
        detail = f"\nexit={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    raise AssertionError(message + detail)


def write_command(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text("#!/bin/bash\nset -euo pipefail\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def run(args: list[object], *, env: dict[str, str], input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(arg) for arg in args],
        input=input_text,
        text=True,
        capture_output=True,
        env=env,
        timeout=45,
        check=False,
    )


def main() -> int:
    real_clamscan = shutil.which("clamscan")
    require(bool(real_clamscan), "Real ClamAV clamscan binary is required for this integration test.")

    with tempfile.TemporaryDirectory(prefix="darth-clamav-integration-") as temporary:
        root = Path(temporary)
        home = root / "home"
        bindir = root / "bin"
        database = root / "database"
        home.mkdir()
        bindir.mkdir()
        database.mkdir()

        # A deterministic local NDB signature lets the real ClamAV engine detect the
        # harmless EICAR test string without downloading or trusting an external DB.
        signature = database / "darth-eicar-test.ndb"
        signature.write_text("Darth.Test.EICAR:0:*:" + EICAR.hex() + "\n", encoding="ascii")

        clamscan_args = root / "clamscan-args.txt"
        write_command(
            bindir,
            "clamscan",
            'if [ -n "$DARTH_CLAMSCAN_ARGS" ]; then printf "%s\\n" "$@" >> "$DARTH_CLAMSCAN_ARGS"; fi\n'
            'exec "$DARTH_REAL_CLAMSCAN" --database="$DARTH_TEST_CLAMDB" "$@"',
        )
        # The AV wrapper can try to inspect systemd and refresh signatures. Keep both
        # operations isolated and predictable; only the scanner itself is real.
        write_command(bindir, "systemctl", "exit 1")
        write_command(bindir, "freshclam", "echo 'Network updates intentionally disabled in the integration test.' >&2\nexit 1")

        env = os.environ.copy()
        env.update({
            "HOME": str(home),
            "PATH": str(bindir) + os.pathsep + env.get("PATH", ""),
            "DARTH_REAL_CLAMSCAN": str(real_clamscan),
            "DARTH_TEST_CLAMDB": str(database),
            "DARTH_CLAMSCAN_ARGS": str(clamscan_args),
        })

        clean = root / "clean sample.txt"
        clean.write_text("ordinary harmless text fixture\n", encoding="utf-8")
        clean_scan = run([sys.executable, TOOLS / "darth-sentinel", clean], env=env)
        require(clean_scan.returncode == 0, "Sentinel should report a clean file as clean.", clean_scan)
        require(clean.exists(), "A clean file must remain untouched.")

        excluded_file = root / "excluded-eicar.com"
        excluded_file.write_bytes(EICAR)
        excluded_scan = run(
            [sys.executable, TOOLS / "darth-sentinel", excluded_file,
             "--exclude", ".*excluded-eicar\\.com$"],
            env=env,
        )
        require(excluded_scan.returncode == 0, "Sentinel file exclusion should suppress only the matching test fixture.", excluded_scan)
        require(excluded_file.exists(), "An excluded file must not be changed.")

        excluded_parent = root / "exclude-parent"
        excluded_parent.mkdir()
        excluded_dir = excluded_parent / "excluded-directory"
        excluded_dir.mkdir()
        excluded_nested = excluded_dir / "nested-eicar.com"
        excluded_nested.write_bytes(EICAR)
        excluded_dir_scan = run(
            [sys.executable, TOOLS / "darth-sentinel", excluded_parent,
             "--exclude-dir", ".*/excluded-directory(/.*)?$"],
            env=env,
        )
        require(excluded_dir_scan.returncode == 0, "Sentinel directory exclusion should suppress the excluded test directory.", excluded_dir_scan)
        require(excluded_nested.exists(), "An excluded directory's contents must remain untouched.")


        symlink_dir = root / "symlink-scan"
        symlink_dir.mkdir()
        symlink_target = root / "symlink-target-eicar.com"
        symlink_target.write_bytes(EICAR)
        symlink_path = symlink_dir / "linked-eicar.com"
        symlink_path.symlink_to(symlink_target)
        symlink_scan = run([sys.executable, TOOLS / "darth-sentinel", symlink_dir], env=env)
        require(symlink_scan.returncode == 0, "Nested file symlinks must not be followed by the scanner.", symlink_scan)
        require(symlink_path.is_symlink() and symlink_target.exists(),
                "Symlink scanning must not move or modify its target.")

        infected_dir = root / "folder with spaces"
        infected_dir.mkdir()
        infected = infected_dir / "eicar sample.com"
        infected.write_bytes(EICAR)

        detection = run([sys.executable, TOOLS / "darth-sentinel", infected], env=env)
        require(detection.returncode == 1, "Sentinel should return 1 when the real ClamAV engine detects EICAR.", detection)
        require("Darth.Test.EICAR" in detection.stdout, "Sentinel did not report the real ClamAV signature.", detection)
        require(infected.exists(), "Detection without --quarantine must not move or delete the sample.")

        cancelled = run(
            [sys.executable, TOOLS / "darth-sentinel", infected, "--quarantine"],
            env=env,
            input_text="NO\n",
        )
        require(cancelled.returncode != 0, "Quarantine must stop when the confirmation phrase is not entered.", cancelled)
        require(infected.exists(), "Cancelled quarantine must leave the original file untouched.")

        quarantined = run(
            [sys.executable, TOOLS / "darth-sentinel", infected, "--quarantine"],
            env=env,
            input_text="QUARANTINE FILES\n",
        )
        require(quarantined.returncode == 0, "Confirmed quarantine should complete.", quarantined)
        require(not infected.exists(), "Confirmed quarantine should remove the infected file from its original location.")
        quarantine_dir = home / ".local/share/darth/quarantine"
        manifest = quarantine_dir / "manifest.jsonl"
        require(quarantine_dir.is_dir() and manifest.is_file(), "Quarantine directory and manifest were not created.")
        require(stat.S_IMODE(quarantine_dir.stat().st_mode) == 0o700, "Quarantine directory permissions must be 0700.")
        require(stat.S_IMODE(manifest.stat().st_mode) == 0o600, "Quarantine manifest permissions must be 0600.")
        records = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
        require(len(records) == 2, "Expected pending and completed quarantine manifest records.")
        require(records[0].get("event") == "pending" and records[-1].get("event") == "quarantined",
                "Quarantine manifest event sequence is incomplete.")
        record = records[-1]
        quarantined_path = Path(record["quarantined"])
        expected_hash = hashlib.sha256(EICAR).hexdigest()
        require(record["signature"].startswith("Darth.Test.EICAR"), "Manifest signature does not match ClamAV's test signature.")
        require(record["sha256"] == expected_hash, "Manifest SHA-256 does not match the quarantined bytes.")
        require(Path(record["original"]) == infected, "Manifest does not preserve the original file path.")
        require(quarantined_path.is_file(), "Quarantined file is missing; it may have been deleted instead of moved.")
        require(quarantined_path.read_bytes() == EICAR, "Quarantine changed the original file contents.")
        with manifest.open("a", encoding="utf-8") as stream:
            stream.write('{"event":')  # simulate a crash during the final manifest append

        restored = run(
            [sys.executable, TOOLS / "darth-sentinel", "--restore", quarantined_path.name],
            env=env,
        )
        require(restored.returncode == 0, "Sentinel should restore a quarantined file with a valid manifest and hash.", restored)
        require("incomplete final manifest record" in restored.stderr,
                "Recovery should explicitly report and tolerate only a truncated final manifest record.", restored)
        require(infected.is_file() and infected.read_bytes() == EICAR,
                "Quarantine recovery did not restore the exact original test bytes.")

        # The regular scan command must also use the real engine, report detections,
        # and leave files in place. It intentionally has no delete/quarantine option.
        av_clean = root / "av clean.txt"
        av_clean.write_text("safe AV scan fixture\n", encoding="utf-8")
        clean_result = run(["bash", TOOLS / "darth-av-scan", av_clean], env=env)
        require(clean_result.returncode == 0, "darth-av-scan should return 0 for a clean file.", clean_result)
        require(av_clean.exists(), "darth-av-scan altered a clean file.")

        av_excluded = root / "av-excluded-eicar.com"
        av_excluded.write_bytes(EICAR)
        av_excluded_result = run(
            ["bash", TOOLS / "darth-av-scan", "--exclude", ".*av-excluded-eicar\\.com$", av_excluded],
            env=env,
        )
        require(av_excluded_result.returncode == 0,
                "darth-av-scan file exclusion should suppress the matching harmless EICAR fixture.",
                av_excluded_result)
        require(av_excluded.exists(), "Excluded AV fixture must remain untouched.")

        av_infected = root / "av eicar sample.com"
        av_infected.write_bytes(EICAR)
        infected_result = run(["bash", TOOLS / "darth-av-scan", av_infected], env=env)
        require(infected_result.returncode == 1, "darth-av-scan should return 1 for a detected EICAR sample.", infected_result)
        require("Darth.Test.EICAR" in infected_result.stdout, "darth-av-scan did not show the ClamAV detection.", infected_result)
        require("No files will be automatically deleted or quarantined." in infected_result.stdout,
                "darth-av-scan must clearly state its scan-only behavior.", infected_result)
        require(av_infected.exists(), "darth-av-scan must not delete or quarantine a detection.")
        require(any(home.glob("darth-clamav-scan-*.log")), "darth-av-scan did not create a timestamped scan log.")
        args = clamscan_args.read_text(encoding="utf-8")
        require("--infected" in args and "--recursive" in args, "Apps did not invoke ClamAV with infected/recursive scan flags.")

        print("PASS: real ClamAV engine detected the harmless EICAR test string with a local test signature.")
        print("PASS: clean files were preserved; Sentinel required confirmation before quarantine.")
        print("PASS: quarantine moved the sample, preserved its bytes/hash, and wrote a private manifest.")
        print("PASS: darth-av-scan detected EICAR and did not delete or quarantine it.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"CLAMAV INTEGRATION TEST FAILED: {exc}", file=sys.stderr)
        raise
