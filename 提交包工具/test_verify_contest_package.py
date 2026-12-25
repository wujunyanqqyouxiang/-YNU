from __future__ import annotations

import hashlib
import importlib.util
import stat
import warnings
import zipfile
from pathlib import Path

import pytest


MODULE_PATH = Path(__file__).with_name("verify_contest_package.py")
SPEC = importlib.util.spec_from_file_location("contest_package_verifier", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def _archive(path: Path, payloads: dict[str, bytes], *, manifest: bytes | None = None) -> Path:
    rows = ["SHA-256 manifest; fixture."]
    for name, data in payloads.items():
        rows.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    manifest_bytes = manifest if manifest is not None else ("\n".join(rows) + "\n").encode()
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in payloads.items():
            archive.writestr(name, data)
        archive.writestr(verifier.MANIFEST_NAME, manifest_bytes)
    return path


def test_member_paths_reject_traversal_absolute_and_windows_separators() -> None:
    assert verifier.normalized_member_name("project/data.json") == "project/data.json"
    for name in ("../escape.txt", "/rooted.txt", "C:/escape.txt", r"project\escape.txt"):
        with pytest.raises(verifier.VerificationError):
            verifier.normalized_member_name(name)


def test_forbidden_paths_include_secrets_databases_and_caches() -> None:
    assert verifier.is_forbidden_member("project/.env")
    assert verifier.is_forbidden_member("project/data/campus.db")
    assert verifier.is_forbidden_member("project/agent/__pycache__/module.pyc")
    assert verifier.is_forbidden_member("project/annotations/review-queue-internal.json")
    assert not verifier.is_forbidden_member("project/.env.example")
    assert not verifier.is_forbidden_member("project/README.md")
    assert verifier.is_forbidden_member("项目/unipolicy/var/index-synthetic/extra.pkl")
    assert verifier.is_forbidden_directory("项目/unipolicy/var/other-cache/")
    assert not verifier.is_forbidden_member(
        "项目/yxy-agent/data/downloads/files/YNU-thesis-bachelor-云南大学本科毕业论文LaTeX模板.zip"
    )
    assert verifier.is_forbidden_member(
        "项目/yxy-agent/data/downloads/files/unexpected.zip"
    )
    assert verifier.is_forbidden_member("payload.zip")


def test_archive_accepts_only_the_packaged_synthetic_unipolicy_cache(tmp_path: Path) -> None:
    payloads = {
        "项目/unipolicy/var/index-synthetic/index.pkl": b"synthetic index",
        "项目/unipolicy/var/index-synthetic/version_graph.json": b"{}",
    }
    rows = ["SHA-256 manifest; fixture."]
    for name, data in payloads.items():
        rows.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    manifest = ("\n".join(rows) + "\n").encode()
    archive = tmp_path / "synthetic-cache.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
        output.writestr("项目/", b"")
        output.writestr("项目/unipolicy/", b"")
        output.writestr("项目/unipolicy/var/", b"")
        output.writestr("项目/unipolicy/var/index-synthetic/", b"")
        for name, data in payloads.items():
            output.writestr(name, data)
        output.writestr(verifier.MANIFEST_NAME, manifest)

    report = verifier.inspect_archive(archive)
    assert report["manifest_ok"] is True
    assert report["payload_files"] == 2


def test_manifest_parser_rejects_bad_hashes_and_duplicate_paths() -> None:
    with pytest.raises(verifier.VerificationError, match="invalid SHA256SUMS"):
        verifier.parse_manifest(b"SHA-256 manifest; fixture.\nnot-a-hash  file.txt\n")
    digest = "a" * 64
    duplicate = f"{digest}  file.txt\n{digest}  file.txt\n".encode()
    with pytest.raises(verifier.VerificationError, match="duplicate manifest path"):
        verifier.parse_manifest(duplicate)


def test_valid_archive_manifest_and_stage_match(tmp_path: Path) -> None:
    stage = tmp_path / "stage"
    stage.mkdir()
    payload = b"reproducible package fixture\n"
    (stage / "payload.txt").write_bytes(payload)
    manifest = ("SHA-256 manifest; fixture.\n"
                f"{hashlib.sha256(payload).hexdigest()}  payload.txt\n").encode()
    (stage / verifier.MANIFEST_NAME).write_bytes(manifest)
    archive = tmp_path / "valid.zip"
    _archive(archive, {"payload.txt": payload}, manifest=manifest)

    report = verifier.inspect_archive(archive)
    assert report["manifest_ok"] is True
    assert report["payload_files"] == 1
    assert verifier.compare_stage(stage, verifier.parse_manifest(manifest)) == 1

    extracted = verifier.extract_archive(archive, tmp_path / "extract")
    assert verifier.verify_extraction(extracted, verifier.parse_manifest(manifest)) == 1


def test_archive_rejects_manifest_hash_mismatch(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "bad-hash.zip", {"payload.txt": b"actual"},
                       manifest=("SHA-256 manifest; fixture.\n" + "0" * 64 + "  payload.txt\n").encode())
    with pytest.raises(verifier.VerificationError, match="SHA-256 mismatch"):
        verifier.inspect_archive(archive)


@pytest.mark.parametrize("name", ["../escape.txt", ".env", "data/campus.db", "__pycache__/module.pyc"])
def test_archive_rejects_unsafe_or_forbidden_entries(tmp_path: Path, name: str) -> None:
    archive = _archive(tmp_path / "unsafe.zip", {name: b"blocked"})
    with pytest.raises(verifier.VerificationError):
        verifier.inspect_archive(archive)


def test_archive_rejects_duplicate_paths(tmp_path: Path) -> None:
    archive = tmp_path / "duplicate.zip"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("payload.txt", b"first")
            output.writestr("payload.txt", b"second")
            output.writestr(verifier.MANIFEST_NAME, b"SHA-256 manifest; fixture.\n")
    with pytest.raises(verifier.VerificationError, match="duplicate ZIP path"):
        verifier.inspect_archive(archive)


def test_extract_helper_rejects_symlink_archive_before_creating_destination(tmp_path: Path) -> None:
    archive = tmp_path / "symlink.zip"
    link = zipfile.ZipInfo("linked.txt")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr(link, b"../outside.txt")
        output.writestr(verifier.MANIFEST_NAME, b"SHA-256 manifest; fixture.\n")

    destination = tmp_path / "extracted"
    with pytest.raises(verifier.VerificationError, match="symbolic link is not allowed"):
        verifier.extract_archive(archive, destination)
    assert not destination.exists()


def test_extract_helper_rejects_manifest_mismatch_before_creating_destination(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path / "invalid-manifest.zip",
        {"payload.txt": b"actual"},
        manifest=("SHA-256 manifest; fixture.\n" + "0" * 64 + "  payload.txt\n").encode(),
    )
    destination = tmp_path / "extracted"
    with pytest.raises(verifier.VerificationError, match="SHA-256 mismatch"):
        verifier.extract_archive(archive, destination)
    assert not destination.exists()


def test_provenance_selection_covers_flat_release_batch(tmp_path: Path) -> None:
    prefix = "contest-20261105-releaseprep-"
    for suffix in ("evidence", "healthy", "mutation-summary", "provenance"):
        (tmp_path / f"{prefix}{suffix}.json").touch()
    for i in range(1, 16):
        (tmp_path / f"{prefix}F{i:02}.json").touch()

    names = verifier.select_provenance_run_names(tmp_path, prefix)
    assert len(names) == 17
    assert f"{prefix}evidence" in names
    assert f"{prefix}healthy" in names
    assert all(f"{prefix}F{i:02}" in names for i in range(1, 16))
    assert not any("mutation-summary" in name or "provenance" in name for name in names)


def test_provenance_selection_keeps_legacy_mutation_batch_names(tmp_path: Path) -> None:
    prefix = "contest-20261104-activity-dedupe-"
    (tmp_path / f"{prefix}evidence.json").touch()
    (tmp_path / f"{prefix}mut-healthy.json").touch()
    (tmp_path / f"{prefix}mutation-summary.json").touch()
    for i in range(1, 16):
        (tmp_path / f"{prefix}mut-F{i:02}.json").touch()

    names = verifier.select_provenance_run_names(tmp_path, prefix)
    assert len(names) == 17
    assert f"{prefix}evidence" in names
    assert f"{prefix}mut-healthy" in names
    assert all(f"{prefix}mut-F{i:02}" in names for i in range(1, 16))
    assert not any("mutation-summary" in name for name in names)


def test_provenance_selection_covers_current_rev49_release_batch(tmp_path: Path) -> None:
    prefix = "contest-20261113-rev49-"
    (tmp_path / f"{prefix}evidence.json").touch()
    (tmp_path / f"{prefix}healthy.json").touch()
    (tmp_path / f"{prefix}mutation-summary.json").touch()
    (tmp_path / f"{prefix}provenance.json").touch()
    for i in range(1, 16):
        (tmp_path / f"{prefix}F{i:02}.json").touch()

    names = verifier.select_provenance_run_names(tmp_path, prefix)
    assert len(names) == 17
    assert f"{prefix}evidence" in names
    assert f"{prefix}healthy" in names
    assert all(f"{prefix}F{i:02}" in names for i in range(1, 16))
    assert not any("mutation-summary" in name or "provenance" in name
                   for name in names)
