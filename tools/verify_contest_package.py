#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independently verify a contest ZIP and optionally run its isolated checks.

Examples (run from the repository root)::

    python tools/verify_contest_package.py dist/contest.zip \
        --stage-dir dist/AgentGuard-参赛包-20261104-rev35
    python tools/verify_contest_package.py dist/contest.zip \
        --extract-to C:/CodexAgentGuardVerify/rev35 --full

Extraction is refused when the destination already exists.  The script never
deletes an extraction, creates a database only inside a fresh extracted copy,
clears model keys before tests, and keeps JUnit output outside the package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


MANIFEST_NAME = "SHA256SUMS.txt"
REQUIRED_DISTILLATION_DOCS_REV47 = frozenset({
    "项目/yxy-agent/功能蒸馏与实现对照.md",
    "项目/yxy-agent/原智能体功能蒸馏最终版.md",
})
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
FORBIDDEN_DIRS = {
    ".git", ".pytest_cache", ".pytest_tmp", ".judge_cache", "__pycache__",
    ".venv", "venv", "node_modules", "_audit_out", "logs", "var",
}
FORBIDDEN_SUFFIXES = {
    ".db", ".sqlite", ".sqlite3", ".pkl", ".zip", ".pyc", ".pyo", ".log",
}
FORBIDDEN_NAMES = {"review-queue-internal.json", "review-merge-internal.json"}

# The release archive intentionally includes these deterministic synthetic cache
# inputs for reproducible SUT-B checks. Keep this exception path-exact.
ALLOWED_SYNTHETIC_CACHE_FILES = frozenset({
    "项目/unipolicy/var/index-synthetic/index.pkl",
    "项目/unipolicy/var/index-synthetic/version_graph.json",
})
ALLOWED_SYNTHETIC_CACHE_DIRECTORIES = frozenset({
    "项目/unipolicy/var",
    "项目/unipolicy/var/index-synthetic",
})


class VerificationError(RuntimeError):
    """A package did not satisfy a release gate."""


def sha256_stream(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return sha256_stream(stream)


def normalized_member_name(name: str) -> str:
    """Validate a ZIP path and return its slash-normalized relative name."""
    if not name or "\\" in name or "\x00" in name:
        raise VerificationError(f"invalid ZIP path: {name!r}")
    trimmed = name[:-1] if name.endswith("/") else name
    posix = PurePosixPath(trimmed)
    windows = PureWindowsPath(trimmed)
    if (not trimmed or posix.is_absolute() or windows.is_absolute()
            or windows.drive or any(part in {"", ".", ".."} for part in posix.parts)
            or any(":" in part for part in posix.parts)):
        raise VerificationError(f"unsafe ZIP path: {name!r}")
    return posix.as_posix()


def is_forbidden_member(name: str) -> bool:
    path = PurePosixPath(name)
    if path.as_posix() in ALLOWED_SYNTHETIC_CACHE_FILES:
        return False
    parts = path.parts
    if any(part.casefold() in FORBIDDEN_DIRS for part in parts[:-1]):
        return True
    leaf = path.name
    if leaf == ".env" or (leaf.startswith(".env.") and leaf != ".env.example"):
        return True
    if leaf in FORBIDDEN_NAMES or path.suffix.casefold() in FORBIDDEN_SUFFIXES:
        return True
    return False


def is_forbidden_directory(name: str) -> bool:
    path = PurePosixPath(name.rstrip("/"))
    if path.as_posix() in ALLOWED_SYNTHETIC_CACHE_DIRECTORIES:
        return False
    return any(part.casefold() in FORBIDDEN_DIRS for part in path.parts)


def parse_manifest(raw: bytes) -> dict[str, str]:
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError as exc:
        raise VerificationError("SHA256SUMS.txt is not UTF-8") from exc
    rows: dict[str, str] = {}
    seen: set[str] = set()
    for line_no, line in enumerate(lines, 1):
        if line_no == 1 and line.startswith("SHA-256 manifest;"):
            continue
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})  (.+)", line)
        if not match:
            raise VerificationError(f"invalid SHA256SUMS.txt line {line_no}")
        digest, raw_name = match.groups()
        name = normalized_member_name(raw_name)
        key = name.casefold()
        if key in seen:
            raise VerificationError(f"duplicate manifest path: {name}")
        seen.add(key)
        rows[name] = digest.lower()
    if not rows:
        raise VerificationError("SHA256SUMS.txt contains no payload entries")
    return rows


def _check_path_collisions(names: list[str]) -> None:
    files = {name.casefold() for name in names}
    for name in names:
        parts = PurePosixPath(name).parts
        for end in range(1, len(parts)):
            parent = PurePosixPath(*parts[:end]).as_posix().casefold()
            if parent in files:
                raise VerificationError(f"file/directory path collision: {name}")


def inspect_archive(archive_path: Path) -> dict[str, object]:
    if not archive_path.is_file():
        raise VerificationError(f"archive not found: {archive_path}")
    archive_size = archive_path.stat().st_size
    if archive_size > MAX_ARCHIVE_BYTES:
        raise VerificationError(f"archive exceeds {MAX_ARCHIVE_BYTES} bytes")

    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise VerificationError(f"cannot open ZIP: {exc}") from exc

    with archive:
        infos = archive.infolist()
        if not infos:
            raise VerificationError("ZIP is empty")
        names: list[str] = []
        info_by_name: dict[str, zipfile.ZipInfo] = {}
        seen: set[str] = set()
        total_unpacked = 0
        forbidden: list[str] = []
        for info in infos:
            name = normalized_member_name(info.filename)
            key = name.casefold()
            if key in seen:
                raise VerificationError(f"duplicate ZIP path: {name}")
            seen.add(key)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise VerificationError(f"symbolic link is not allowed: {name}")
            total_unpacked += info.file_size
            if total_unpacked > MAX_UNPACKED_BYTES:
                raise VerificationError("ZIP expands beyond the 1 GiB safety limit")
            if not info.is_dir():
                names.append(name)
                info_by_name[name] = info
                if is_forbidden_member(name):
                    forbidden.append(name)
            elif is_forbidden_directory(name):
                forbidden.append(name + "/")
        _check_path_collisions(names)
        if forbidden:
            raise VerificationError("forbidden package entries: " + ", ".join(forbidden[:10]))

        revision_match = re.search(r"-rev(\\d+)\\.zip$", archive_path.name)
        if revision_match and int(revision_match.group(1)) >= 47:
            missing_distillation_docs = sorted(REQUIRED_DISTILLATION_DOCS_REV47 - set(names))
            if missing_distillation_docs:
                raise VerificationError(
                    "rev47+ package is missing distilled-agent documents: "
                    + ", ".join(missing_distillation_docs)
                )
        if MANIFEST_NAME not in info_by_name:
            raise VerificationError(f"missing root {MANIFEST_NAME}")

        manifest = parse_manifest(archive.read(info_by_name[MANIFEST_NAME]))
        payload_names = set(names) - {MANIFEST_NAME}
        if set(manifest) != payload_names:
            missing = sorted(payload_names - set(manifest))
            extra = sorted(set(manifest) - payload_names)
            raise VerificationError(
                f"manifest coverage mismatch; unlisted={missing[:5]}, absent={extra[:5]}"
            )

        for name, expected in manifest.items():
            with archive.open(info_by_name[name]) as stream:
                actual = sha256_stream(stream)
            if actual != expected:
                raise VerificationError(f"SHA-256 mismatch in ZIP: {name}")

        bad_crc = archive.testzip()
        if bad_crc:
            raise VerificationError(f"ZIP CRC failure: {bad_crc}")

    return {
        "archive": str(archive_path.resolve()),
        "archive_bytes": archive_size,
        "archive_sha256": sha256_file(archive_path),
        "zip_entries": len(infos),
        "payload_files": len(manifest),
        "manifest_files": len(manifest),
        "unpacked_bytes": total_unpacked,
        "forbidden_files": 0,
        "duplicate_paths": 0,
        "manifest_ok": True,
    }


def compare_stage(stage_dir: Path, manifest: dict[str, str]) -> int:
    if not stage_dir.is_dir():
        raise VerificationError(f"stage directory not found: {stage_dir}")
    stage_manifest = stage_dir / MANIFEST_NAME
    if not stage_manifest.is_file() or parse_manifest(stage_manifest.read_bytes()) != manifest:
        raise VerificationError("stage SHA256SUMS.txt differs from the ZIP manifest")
    staged: dict[str, Path] = {}
    for path in stage_dir.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(stage_dir).as_posix()
        if relative == MANIFEST_NAME:
            continue
        staged[relative] = path
    if set(staged) != set(manifest):
        missing = sorted(set(manifest) - set(staged))
        extra = sorted(set(staged) - set(manifest))
        raise VerificationError(f"stage coverage mismatch; missing={missing[:5]}, extra={extra[:5]}")
    for relative, expected in manifest.items():
        if sha256_file(staged[relative]) != expected:
            raise VerificationError(f"stage SHA-256 mismatch: {relative}")
    return len(staged)


def verify_extraction(extraction: Path, manifest: dict[str, str]) -> int:
    extracted: dict[str, Path] = {}
    for path in extraction.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(extraction).as_posix()
        if relative != MANIFEST_NAME:
            extracted[relative] = path
    if set(extracted) != set(manifest):
        missing = sorted(set(manifest) - set(extracted))
        extra = sorted(set(extracted) - set(manifest))
        raise VerificationError(f"extraction coverage mismatch; missing={missing[:5]}, extra={extra[:5]}")
    for relative, expected in manifest.items():
        if sha256_file(extracted[relative]) != expected:
            raise VerificationError(f"extracted SHA-256 mismatch: {relative}")
    if parse_manifest((extraction / MANIFEST_NAME).read_bytes()) != manifest:
        raise VerificationError("extracted SHA256SUMS.txt differs from the ZIP manifest")
    return len(extracted)


def extract_archive(archive_path: Path, destination: Path) -> Path:
    # Keep this helper safe when imported and called outside the CLI, whose
    # normal flow already inspected the archive before reaching extraction.
    archive_path = archive_path.expanduser().resolve()
    inspect_archive(archive_path)
    destination = destination.expanduser()
    if destination.exists() or destination.is_symlink():
        raise VerificationError(f"refusing to overwrite existing extraction: {destination}")
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            name = normalized_member_name(info.filename)
            target = (destination / Path(*PurePosixPath(name).parts)).resolve()
            if target != destination and destination not in target.parents:
                raise VerificationError(f"extraction path escapes destination: {name}")
        archive.extractall(destination)
    return destination


def locate_project(extraction: Path) -> tuple[Path, Path, Path]:
    candidates = [extraction / "项目", extraction, extraction / "project"]
    for root in candidates:
        agentguard = root / "agentguard"
        yxy_agent = root / "yxy-agent"
        if agentguard.is_dir() and yxy_agent.is_dir():
            return root, agentguard, yxy_agent
    raise VerificationError("extraction has no sibling agentguard/ and yxy-agent/ directories")


def _run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: int) -> str:
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace",
                                timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise VerificationError(f"command timed out after {timeout}s: {command[0]}") from exc
    output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    if result.returncode:
        tail = "\n".join(output.splitlines()[-30:])
        raise VerificationError(f"command failed ({result.returncode}): {command!r}\n{tail}")
    return output


def select_provenance_run_names(runs_dir: Path, prefix: str) -> list[str]:
    """Select evidence, health, and F01–F15 runs in flat or legacy naming layouts."""
    suffix = re.compile(
        re.escape(prefix) + r"(?:evidence|healthy|F\d{2}|mut-healthy|mut-F\d{2})\.json$"
    )
    return sorted(path.stem for path in runs_dir.glob(f"{prefix}*.json")
                  if suffix.fullmatch(path.name))


def run_isolated_checks(extraction: Path, junit_path: Path,
                        provenance_prefix: str) -> dict[str, object]:
    project, agentguard, yxy_agent = locate_project(extraction)
    database = yxy_agent / "data" / "campus.db"
    if database.exists():
        raise VerificationError(f"refusing to overwrite existing test database: {database}")
    junit_path = junit_path.expanduser().resolve()
    if extraction.resolve() == junit_path or extraction.resolve() in junit_path.parents:
        raise VerificationError("JUnit output must stay outside the extracted package")
    if junit_path.exists():
        raise VerificationError(f"refusing to overwrite JUnit output: {junit_path}")
    junit_path.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                "DASHSCOPE_API_KEY", "GEMINI_API_KEY"):
        env[key] = ""
    env["PYTHONPATH"] = str(agentguard)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("AGENTGUARD_AGENT_ROOT", None)
    env.pop("KB_DIRS", None)

    builder = yxy_agent / "data" / "build_mock_db.py"
    if not builder.is_file():
        raise VerificationError(f"missing synthetic DB builder: {builder}")
    build_output = _run([sys.executable, str(builder)], cwd=project, env=env, timeout=120)
    if not database.is_file() or database.stat().st_size == 0:
        raise VerificationError("synthetic test database was not created")

    test_output = _run([sys.executable, "-m", "pytest", "-q",
                        f"--junitxml={junit_path}"], cwd=agentguard, env=env, timeout=900)
    if not junit_path.is_file():
        raise VerificationError("pytest did not produce the requested JUnit report")
    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError as exc:
        raise VerificationError(f"invalid JUnit XML: {exc}") from exc
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    counts = {key: sum(int(suite.attrib.get(key, "0")) for suite in suites)
              for key in ("tests", "failures", "errors", "skipped")}
    counts["passed"] = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
    counts["duration_seconds"] = round(sum(float(suite.attrib.get("time", "0"))
                                            for suite in suites), 2)
    if counts["tests"] == 0 or counts["failures"] or counts["errors"]:
        raise VerificationError(f"pytest gate failed: {counts}\n" +
                                "\n".join(test_output.splitlines()[-30:]))

    runs_dir = agentguard / "runs"
    run_names = select_provenance_run_names(runs_dir, provenance_prefix)
    if not run_names:
        raise VerificationError(f"no provenance runs match prefix: {provenance_prefix}")
    verifier = agentguard / "tools" / "verify_provenance.py"
    if not verifier.is_file():
        raise VerificationError(f"missing provenance verifier: {verifier}")
    provenance_output = _run([sys.executable, str(verifier), "--run", *run_names],
                             cwd=agentguard, env=env, timeout=900)
    summary = re.search(r"汇总：ok (\d+)", provenance_output)
    if not summary or int(summary.group(1)) != len(run_names):
        raise VerificationError("provenance did not report every selected run as ok\n" +
                                "\n".join(provenance_output.splitlines()[-30:]))
    return {
        "synthetic_db_bytes": database.stat().st_size,
        "pytest": counts,
        "pytest_junit_xml": str(junit_path),
        "provenance_ok": len(run_names),
        "provenance_runs": run_names,
        "build_output_tail": build_output.splitlines()[-4:],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a contest ZIP and optionally run isolated pytest/provenance.")
    parser.add_argument("archive", type=Path, help="contest ZIP to verify")
    parser.add_argument("--stage-dir", type=Path, help="also compare each payload hash to the build staging directory")
    parser.add_argument("--extract-to", type=Path, help="fresh directory for safe independent extraction")
    parser.add_argument("--full", action="store_true", help="after extraction, build the mock DB, run full pytest and provenance")
    parser.add_argument("--provenance-prefix", default="contest-20261104-activity-dedupe-",
                        help="prefix for the evidence, healthy, and F01–F15 run files")
    parser.add_argument("--junit-xml", type=Path, help="JUnit output path (default: beside extraction directory)")
    parser.add_argument("--json", type=Path, help="write the verification summary as JSON")
    args = parser.parse_args(argv)
    if args.full and not args.extract_to:
        parser.error("--full requires --extract-to")
    if args.json and args.extract_to:
        output = args.json.expanduser().resolve()
        extracted_root = args.extract_to.expanduser().resolve()
        if output == extracted_root or extracted_root in output.parents:
            parser.error("--json must be outside --extract-to")
    if args.extract_to and args.extract_to.expanduser().exists():
        parser.error(f"--extract-to already exists: {args.extract_to}")
    if args.json and args.json.expanduser().exists():
        parser.error(f"refusing to overwrite --json: {args.json}")
    if args.full and args.junit_xml and args.junit_xml.expanduser().exists():
        parser.error(f"refusing to overwrite --junit-xml: {args.junit_xml}")

    try:
        summary = inspect_archive(args.archive.expanduser().resolve())
        if args.stage_dir:
            with zipfile.ZipFile(args.archive) as archive:
                manifest = parse_manifest(archive.read(MANIFEST_NAME))
            summary["stage_files"] = compare_stage(args.stage_dir.expanduser().resolve(), manifest)
        if args.extract_to:
            extracted = extract_archive(args.archive.expanduser().resolve(), args.extract_to)
            summary["extraction"] = str(extracted)
            with zipfile.ZipFile(args.archive) as archive:
                manifest = parse_manifest(archive.read(MANIFEST_NAME))
            summary["extracted_files"] = verify_extraction(extracted, manifest)
            if args.full:
                junit = args.junit_xml or extracted.parent / f"{extracted.name}-pytest.xml"
                summary["isolated_checks"] = run_isolated_checks(
                    extracted, junit, args.provenance_prefix)
        payload = json.dumps(summary, ensure_ascii=False, indent=2)
        print(payload)
        if args.json:
            output = args.json.expanduser().resolve()
            if output.exists():
                raise VerificationError(f"refusing to overwrite result JSON: {output}")
            if args.extract_to:
                extracted_root = args.extract_to.expanduser().resolve()
                if output == extracted_root or extracted_root in output.parents:
                    raise VerificationError("result JSON must stay outside the extracted package")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(payload + "\n", encoding="utf-8")
        return 0
    except (OSError, VerificationError, zipfile.BadZipFile) as exc:
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
