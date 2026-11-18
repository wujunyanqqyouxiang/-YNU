from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from verify_contest_folder import inspect_folder  # noqa: E402
from verify_contest_package import VerificationError  # noqa: E402


def _write_manifest(root: Path, *, entries: list[tuple[str, bytes]] | None = None) -> None:
    payload = entries or [("README.md", b"ready"), ("docs/intro.txt", b"hello")]
    lines = ["SHA-256 manifest; test fixture"]
    for relative, content in payload:
        target = root.joinpath(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        lines.append(f"{hashlib.sha256(content).hexdigest()}  {relative}")
    (root / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_valid_unpacked_folder_passes_without_creating_an_archive(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    _write_manifest(root)

    result = inspect_folder(root)

    assert result["payload_files"] == 2
    assert result["payload_bytes"] == len(b"ready") + len(b"hello")
    assert result["hash_mismatches"] == 0
    assert not list(root.glob("*.zip"))


@pytest.mark.parametrize("damage", ["modified", "missing", "unlisted"])
def test_manifest_detects_modified_missing_and_unlisted_files(tmp_path, damage):
    root = tmp_path / "package"
    root.mkdir()
    _write_manifest(root)
    if damage == "modified":
        (root / "README.md").write_bytes(b"changed")
        expected = "SHA-256 mismatch"
    elif damage == "missing":
        (root / "README.md").unlink()
        expected = "manifest files are missing"
    else:
        (root / "extra.txt").write_text("extra", encoding="utf-8")
        expected = "unlisted files are present"

    with pytest.raises(VerificationError, match=expected):
        inspect_folder(root)


@pytest.mark.parametrize("relative", [".env", "data/campus.db", "payload.zip"])
def test_forbidden_payload_files_are_rejected(tmp_path, relative):
    root = tmp_path / "package"
    root.mkdir()
    _write_manifest(root)
    target = root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"not allowed")

    with pytest.raises(VerificationError, match="forbidden file"):
        inspect_folder(root)


def test_forbidden_generated_directories_are_rejected(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    _write_manifest(root)
    cache = root / "__pycache__"
    cache.mkdir()

    with pytest.raises(VerificationError, match="forbidden directory"):
        inspect_folder(root)


def test_manifest_rejects_path_traversal(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    digest = hashlib.sha256(b"escape").hexdigest()
    (root / "SHA256SUMS.txt").write_text(
        f"SHA-256 manifest; test fixture\n{digest}  ../escape.txt\n",
        encoding="utf-8",
    )

    with pytest.raises(VerificationError, match="unsafe ZIP path"):
        inspect_folder(root)


def test_manifest_rejects_case_insensitive_duplicate_paths(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    digest = hashlib.sha256(b"x").hexdigest()
    (root / "SHA256SUMS.txt").write_text(
        "SHA-256 manifest; test fixture\n"
        f"{digest}  Readme.md\n{digest}  README.md\n",
        encoding="utf-8",
    )

    with pytest.raises(VerificationError, match="duplicate manifest path"):
        inspect_folder(root)


def test_symbolic_links_are_rejected_when_platform_allows_creation(tmp_path):
    root = tmp_path / "package"
    root.mkdir()
    _write_manifest(root)
    target = root / "linked.txt"
    try:
        target.symlink_to(root / "README.md")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symbolic links are unavailable: {exc}")

    with pytest.raises(VerificationError, match="symbolic link"):
        inspect_folder(root)
