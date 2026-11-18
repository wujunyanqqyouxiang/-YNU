#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify an unpacked contest folder against its SHA-256 manifest.

This check does not create an archive, modify the folder, or run project code.
It uses the same manifest parser and package safety rules as the ZIP verifier.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

try:
    from .verify_contest_package import (
        MANIFEST_NAME,
        MAX_UNPACKED_BYTES,
        VerificationError,
        _check_path_collisions,
        is_forbidden_directory,
        is_forbidden_member,
        normalized_member_name,
        parse_manifest,
        sha256_file,
    )
except ImportError:  # Direct execution from a copied submission-tools folder.
    from verify_contest_package import (  # type: ignore[no-redef]
        MANIFEST_NAME,
        MAX_UNPACKED_BYTES,
        VerificationError,
        _check_path_collisions,
        is_forbidden_directory,
        is_forbidden_member,
        normalized_member_name,
        parse_manifest,
        sha256_file,
    )


def inspect_folder(folder_path: Path) -> dict[str, Any]:
    """Validate files, safety rules, and SHA-256 values in an unpacked folder."""
    supplied_root = Path(folder_path).expanduser()
    if supplied_root.is_symlink():
        raise VerificationError("submission folder cannot be a symbolic link")
    root = supplied_root.resolve()
    if not root.is_dir():
        raise VerificationError(f"submission folder not found: {root}")

    manifest_path = root / MANIFEST_NAME
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise VerificationError(f"missing regular {MANIFEST_NAME} at folder root")
    expected = parse_manifest(manifest_path.read_bytes())
    if MANIFEST_NAME.casefold() in {name.casefold() for name in expected}:
        raise VerificationError(f"{MANIFEST_NAME} must not hash itself")
    _check_path_collisions(list(expected))

    actual: dict[str, Path] = {}
    seen: dict[str, str] = {}
    directories: list[str] = []
    total_bytes = 0

    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise VerificationError(f"symbolic link is not allowed: {relative}")
        name = normalized_member_name(relative)
        if path.is_dir():
            directories.append(name)
            if is_forbidden_directory(name):
                raise VerificationError(f"forbidden directory: {name}/")
            continue
        if not path.is_file():
            raise VerificationError(f"unsupported filesystem entry: {name}")
        if name == MANIFEST_NAME:
            continue
        if is_forbidden_member(name):
            raise VerificationError(f"forbidden file: {name}")
        folded = name.casefold()
        if folded in seen:
            raise VerificationError(
                f"case-insensitive duplicate path: {seen[folded]} and {name}")
        seen[folded] = name
        actual[name] = path
        total_bytes += path.stat().st_size
        if total_bytes > MAX_UNPACKED_BYTES:
            raise VerificationError(
                f"folder exceeds {MAX_UNPACKED_BYTES} unpacked bytes")

    for name in directories:
        folded = name.casefold()
        if folded in seen and seen[folded] != name:
            raise VerificationError(
                f"case-insensitive duplicate path: {seen[folded]} and {name}")
        seen.setdefault(folded, name)

    missing = sorted(set(expected) - set(actual))
    unlisted = sorted(set(actual) - set(expected))
    if missing:
        raise VerificationError("manifest files are missing: " + ", ".join(missing[:10]))
    if unlisted:
        raise VerificationError("unlisted files are present: " + ", ".join(unlisted[:10]))

    mismatches = [
        name for name, expected_hash in expected.items()
        if sha256_file(actual[name]) != expected_hash
    ]
    if mismatches:
        raise VerificationError("SHA-256 mismatch: " + ", ".join(mismatches[:10]))

    return {
        "folder": str(root),
        "payload_files": len(actual),
        "payload_bytes": total_bytes,
        "missing_files": 0,
        "unlisted_files": 0,
        "hash_mismatches": 0,
        "forbidden_entries": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify an unpacked contest folder without creating a ZIP.")
    parser.add_argument("folder", type=Path, help="uncompressed contest folder")
    args = parser.parse_args(argv)
    try:
        result = inspect_folder(args.folder)
    except (OSError, VerificationError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(
        "PASS: {payload_files} payload files, {payload_bytes} bytes; "
        "manifest hashes and package safety rules match.".format(**result)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
