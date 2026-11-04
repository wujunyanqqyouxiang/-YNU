#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a blind human review queue for unresolved raw RAG trace candidates.

The source trace CSV stays untouched. Current YAML labels take precedence over
legacy labels; legacy-only rows are sent for fresh review, and genuinely
unlabeled rows remain unknown until a human fills the review sheet.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"yes", "no"}
REVIEW_COLUMNS = [
    "review_key", "question", "document_title", "candidate_text_status",
    "candidate_text", "relevant", "annotator_id", "note",
]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _candidate_key(row: dict[str, str]) -> tuple[str, str]:
    return ((row.get("case_id") or "").strip(),
            (row.get("chunk_id") or "").strip())


def _load_current_yaml_labels(suite_dir: Path) -> dict[tuple[str, str], str]:
    labels: dict[tuple[str, str], str] = {}
    for path in sorted(suite_dir.glob("TC-RAG-*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        case_id = str(data.get("id") or path.stem).strip()
        rag = (((data.get("expect") or {}).get("rag")) or {})
        declarations = [(chunk, "yes") for chunk in rag.get("gold_clauses", [])]
        declarations.extend((chunk, "no")
                            for chunk in rag.get("confusable_negatives", []))
        for chunk, label in declarations:
            key = (case_id, str(chunk).strip())
            previous = labels.get(key)
            if previous and previous != label:
                raise ValueError(
                    f"当前 YAML 内部标签冲突：{case_id} / {chunk}: "
                    f"{previous} vs {label} ({path.name})")
            labels[key] = label
    return labels


def _load_legacy_labels(path: Path) -> dict[tuple[str, str], str]:
    labels: dict[tuple[str, str], str] = {}
    for row in _read_csv(path):
        label = (row.get("relevant") or "").strip().lower()
        if not label:
            continue
        if label not in LABELS:
            raise ValueError(
                f"旧标签必须为 yes/no：{row.get('case_id')} / "
                f"{row.get('chunk_id')} = {label!r}")
        key = _candidate_key(row)
        previous = labels.get(key)
        if previous and previous != label:
            raise ValueError(
                f"旧 CSV 内部重复标签冲突：{key[0]} / {key[1]}: "
                f"{previous} vs {label}")
        labels[key] = label
    return labels


def _review_key(row: dict[str, str]) -> str:
    payload = {
        "case_id": (row.get("case_id") or "").strip(),
        "question": (row.get("question") or "").strip(),
        "chunk_id": (row.get("chunk_id") or "").strip(),
        "candidate_text": row.get("candidate_text") or "",
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return "RAG-" + hashlib.sha256(encoded).hexdigest()


def build_review_package(candidate_rows: list[dict[str, str]],
                         current_labels: dict[tuple[str, str], str],
                         legacy_labels: dict[tuple[str, str], str],
                         source_candidate_path: str = "") -> tuple[
                             list[dict[str, str]], dict[str, Any]]:
    candidates: list[dict[str, str]] = []
    status_rows = 0
    for row in candidate_rows:
        status = (row.get("candidate_status") or "").strip()
        if status != "current":
            status_rows += 1
            continue
        if (row.get("tool_result_status") or "").strip() != "observed":
            raise ValueError("候选标记为 current 但 tool result 未 observed")
        if not row.get("candidate_text_status"):
            raise ValueError(f"候选缺少正文状态：{_candidate_key(row)}")
        key = _candidate_key(row)
        if not all(key):
            raise ValueError("实际候选缺少 case_id 或 chunk_id")
        candidates.append(row)

    keys = [_candidate_key(row) for row in candidates]
    if len(keys) != len(set(keys)):
        raise ValueError("trace 候选中同一 case_id/chunk_id 出现多行，拒绝猜测合并")
    run_ids = {row.get("source_run_id", "").strip() for row in candidates}
    if len(run_ids) > 1:
        raise ValueError(f"候选来自多个 trace run：{sorted(run_ids)}")

    current_on_trace = {key: value for key, value in current_labels.items()
                        if key in set(keys)}
    legacy_on_trace = {key: value for key, value in legacy_labels.items()
                       if key in set(keys)}
    conflicts = sorted(key for key in current_on_trace.keys() & legacy_on_trace.keys()
                       if current_on_trace[key] != legacy_on_trace[key])
    legacy_only = legacy_on_trace.keys() - current_on_trace.keys()
    unlabeled = set(keys) - current_on_trace.keys() - legacy_on_trace.keys()
    queue_keys = set(legacy_only) | set(unlabeled)
    queue_rows: list[dict[str, str]] = []
    manifest_items: list[dict[str, Any]] = []
    by_status = Counter()

    row_by_key = {_candidate_key(row): row for row in candidates}
    for key in queue_keys:
        row = row_by_key[key]
        prior_status = "legacy_only" if key in legacy_only else "unlabeled"
        by_status[prior_status] += 1
        review_key = _review_key(row)
        text = row.get("candidate_text") or ""
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        queue_rows.append({
            "review_key": review_key,
            "question": row.get("question") or "",
            "document_title": row.get("title") or "",
            "candidate_text_status": row.get("candidate_text_status") or "",
            "candidate_text": text,
            "relevant": "",
            "annotator_id": "",
            "note": "",
        })
        manifest_items.append({
            "review_key": review_key,
            "case_id": key[0],
            "chunk_id": key[1],
            "source_run_id": row.get("source_run_id") or "",
            "candidate_text_sha256": text_hash,
            "prior_label_status": prior_status,
            "legacy_label_internal_only": legacy_on_trace.get(key),
        })

    queue_rows.sort(key=lambda row: row["review_key"])
    manifest_items.sort(key=lambda row: row["review_key"])
    if len({row["review_key"] for row in queue_rows}) != len(queue_rows):
        raise ValueError("review_key 碰撞")

    manifest: dict[str, Any] = {
        "tool": "build_rag_trace_review_queue",
        "source_candidate_file": source_candidate_path,
        "source_run_id": next(iter(run_ids), ""),
        "actual_trace_candidates": len(candidates),
        "non_candidate_status_rows": status_rows,
        "current_yaml_labels_on_trace": len(current_on_trace),
        "current_yaml_label_counts": dict(Counter(current_on_trace.values())),
        "legacy_labels_on_trace": len(legacy_on_trace),
        "current_legacy_conflicts": len(conflicts),
        "legacy_only_recheck": len(legacy_only),
        "unlabeled_without_history": len(unlabeled),
        "review_rows": len(queue_rows),
        "review_rows_by_internal_status": dict(by_status),
        "label_precedence": "current reviewed YAML > legacy v10 CSV",
        "labeler_visibility": ("No rank, score, case_id, chunk_id/source reference, "
                               "source-class, current-gold flag, or legacy label values are exported."),
        "review_key_algorithm": "SHA-256 of case_id/question/chunk_id/candidate_text JSON",
        "items": manifest_items,
    }
    return queue_rows, manifest


def write_review_package(queue_path: Path, manifest_path: Path,
                         queue_rows: list[dict[str, str]],
                         manifest: dict[str, Any]) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with queue_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerows(queue_rows)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidates", default="runs/contest-20261103-ragtrace-candidates.csv")
    ap.add_argument("--legacy-labels", default="runs/v10-gold-annotate.csv")
    ap.add_argument("--suite-dir", default="suites/campus_assistant/rag")
    ap.add_argument("--out", default="annotations/contest-20261103-ragtrace/review-queue.csv")
    ap.add_argument("--manifest", default=(
        "annotations/contest-20261103-ragtrace/review-queue-internal.json"))
    a = ap.parse_args(argv)
    try:
        candidate_path = ROOT / a.candidates
        candidates = _read_csv(candidate_path)
        current = _load_current_yaml_labels(ROOT / a.suite_dir)
        legacy = _load_legacy_labels(ROOT / a.legacy_labels)
        queue_rows, manifest = build_review_package(
            candidates, current, legacy, source_candidate_path=a.candidates)
        manifest["source_candidate_sha256"] = hashlib.sha256(
            candidate_path.read_bytes()).hexdigest()
        write_review_package(ROOT / a.out, ROOT / a.manifest, queue_rows, manifest)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"生成失败：{exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in manifest.items() if k != "items"},
                     ensure_ascii=False, indent=2))
    print(f"review_queue={ROOT / a.out}")
    print(f"internal_manifest={ROOT / a.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
