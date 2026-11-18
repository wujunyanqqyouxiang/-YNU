#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Update SHA256SUMS.txt for the contest package folder after cleaning up forbidden caches."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from verify_contest_package import (  # noqa: E402
    ALLOWED_SYNTHETIC_CACHE_DIRECTORIES,
    FORBIDDEN_DIRS,
    MANIFEST_NAME,
    is_forbidden_directory,
    is_forbidden_member,
    normalized_member_name,
    sha256_file,
)
from verify_contest_folder import inspect_folder  # noqa: E402


def clean_forbidden_dirs(root: Path) -> list[str]:
    """Remove any auto-generated forbidden directories and files (__pycache__, .pytest_tmp, campus.db, etc.)."""
    removed = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        dp = Path(dirpath)
        try:
            rel = dp.relative_to(root).as_posix()
        except ValueError:
            continue
        if rel in ALLOWED_SYNTHETIC_CACHE_DIRECTORIES:
            continue
        if dp.name.casefold() in FORBIDDEN_DIRS:
            shutil.rmtree(dp, ignore_errors=True)
            removed.append(rel)
        else:
            for fname in filenames:
                fp = dp / fname
                try:
                    frel = fp.relative_to(root).as_posix()
                except ValueError:
                    continue
                if is_forbidden_member(frel):
                    try:
                        fp.unlink()
                        removed.append(frel)
                    except OSError:
                        pass
    return removed


def generate_manifest(root: Path) -> Path:
    removed = clean_forbidden_dirs(root)
    if removed:
        print(f"Cleaned {len(removed)} forbidden cache directories.")

    manifest_path = root / MANIFEST_NAME

    entries: list[tuple[str, str]] = []
    for p in root.rglob("*"):
        if p.is_dir():
            rel_dir = normalized_member_name(p.relative_to(root).as_posix())
            if is_forbidden_directory(rel_dir):
                raise RuntimeError(f"Forbidden directory remaining: {rel_dir}")
            continue
        if not p.is_file():
            continue
        rel_file = normalized_member_name(p.relative_to(root).as_posix())
        if rel_file == MANIFEST_NAME:
            continue
        if is_forbidden_member(rel_file):
            raise RuntimeError(f"Forbidden file remaining: {rel_file}")
        digest = sha256_file(p)
        entries.append((digest, rel_file))

    entries.sort(key=lambda x: x[1])

    lines = ["SHA-256 manifest; this file is intentionally excluded from its own hashes."]
    for digest, name in entries:
        lines.append(f"{digest}  {name}")

    content = "\n".join(lines) + "\n"
    manifest_path.write_bytes(content.encode("utf-8"))
    print(f"Generated {manifest_path} with {len(entries)} payload files.")
    return manifest_path


def main() -> int:
    root = TOOLS_DIR.parent
    if len(sys.argv) > 1:
        root = Path(sys.argv[1]).resolve()
    print(f"Target folder: {root}")
    generate_manifest(root)
    print("Verifying folder against manifest...")
    res = inspect_folder(root)
    print(
        "PASS: {payload_files} payload files, {payload_bytes} bytes; "
        "manifest hashes and package safety rules match.".format(**res)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
