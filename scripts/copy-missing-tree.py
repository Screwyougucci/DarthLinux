#!/usr/bin/env python3
"""Copy missing configuration defaults without changing existing user files or directories."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def copy_missing_tree(source: Path, destination: Path) -> None:
    source = source.absolute()
    destination = destination.absolute()

    if source.is_symlink() or not source.is_dir():
        raise ValueError(f"source must be a real directory: {source}")
    if destination.is_symlink():
        raise ValueError(f"destination must not be a symlink: {destination}")

    destination.mkdir(parents=True, exist_ok=True)

    for current, directories, files in os.walk(source, topdown=True, followlinks=False):
        source_dir = Path(current)
        relative_dir = source_dir.relative_to(source)
        target_dir = destination / relative_dir

        if target_dir.is_symlink():
            directories[:] = []
            continue
        if target_dir.exists() and not target_dir.is_dir():
            directories[:] = []
            continue

        if not target_dir.exists():
            target_dir.mkdir()
            shutil.copystat(source_dir, target_dir, follow_symlinks=False)

        # Never traverse a user-owned symlink or replace a conflicting file
        # with a directory from the defaults tree.
        for name in list(directories):
            source_child = source_dir / name
            target_child = target_dir / name
            if source_child.is_symlink():
                directories.remove(name)
                if not os.path.lexists(target_child):
                    target_child.symlink_to(os.readlink(source_child))
            elif os.path.lexists(target_child):
                if target_child.is_symlink() or not target_child.is_dir():
                    directories.remove(name)
            else:
                target_child.mkdir()
                shutil.copystat(source_child, target_child, follow_symlinks=False)

        for name in files:
            source_file = source_dir / name
            target_file = target_dir / name
            if os.path.lexists(target_file):
                continue
            if source_file.is_symlink():
                target_file.symlink_to(os.readlink(source_file))
            elif source_file.is_file():
                shutil.copy2(source_file, target_file, follow_symlinks=False)


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: copy-missing-tree.py SOURCE DESTINATION", file=sys.stderr)
        return 2
    try:
        copy_missing_tree(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError) as exc:
        print(f"Cannot copy configuration defaults: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
