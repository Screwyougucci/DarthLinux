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
        target_dir = destination / source_dir.relative_to(source)
        if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
            directories[:] = []
            continue
        if not target_dir.exists():
            target_dir.mkdir()
            shutil.copystat(source_dir, target_dir, follow_symlinks=False)
        for name in list(directories):
            src, dst = source_dir / name, target_dir / name
            if src.is_symlink():
                directories.remove(name)
                if not os.path.lexists(dst):
                    dst.symlink_to(os.readlink(src))
            elif os.path.lexists(dst):
                if dst.is_symlink() or not dst.is_dir():
                    directories.remove(name)
            else:
                dst.mkdir()
                shutil.copystat(src, dst, follow_symlinks=False)
        for name in files:
            src, dst = source_dir / name, target_dir / name
            if os.path.lexists(dst):
                continue
            if src.is_symlink():
                dst.symlink_to(os.readlink(src))
            elif src.is_file():
                shutil.copy2(src, dst, follow_symlinks=False)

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
