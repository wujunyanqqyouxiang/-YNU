#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Safely merge independent RAG blind-review labels into a new trace copy.

The original candidate CSV is never changed. Current reviewed YAML labels keep
precedence; legacy-only labels are not reused; unresolved or disputed human
labels stay blank unless a distinct third reviewer adjudicates them.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

try:
    from .build_rag_trace_review_queue import (
        REVIEW_COLUMNS, _candidate_key, _load_current_yaml_labels, _review_key,
    )
except ImportError:  # direct script invocation from agentguard/
    from build_rag_trace_review_queue import (
        REVIEW_COLUMNS, _candidate_key, _load_current_yaml_labels, _review_key,
    )

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"yes", "no"}
ADJUDICATION_COLUMNS = ["review_key", "adjudicated", "adjudicator_id", "note"]


class MergeInputError(ValueError):
    """Raised when annotation inputs cannot be trusted or joined safely."""


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise MergeInputError(f"CSV 缺少表头：{path}")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise MergeInputError(f"CSV 有重复列名：{path}")
        return list(reader.fieldnames), list(reader)


def _label(value: str | None, context: str) -> str:
    result = (value or "").strip().lower()
    if result and result not in LABELS:
        raise MergeInputError(f"{context} 的标签必须为 yes/no 或留空，当前为 {result!r}")
    return result


def _queue_map(queue_rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for row in queue_rows:
        key = (row.get("review_key") or "").strip()
        if not key or key in result:
            raise MergeInputError(f"review queue 存在空/重复 review_key：{key!r}")
        if set(row) != set(REVIEW_COLUMNS):
            raise MergeInputError(f"review queue 列不匹配：{sorted(row)}")
        result[key] = row
    if not result:
        raise MergeInputError("review queue 为空")
    return result


def _validate_reviewer(
    rows: list[dict[str, str]], expected: dict[str, dict[str, str]], name: str,
) -> tuple[str, dict[str, dict[str, str]]]:
    if not rows:
        raise MergeInputError(f"标注者 {name} 的 CSV 为空")
    actual: dict[str, dict[str, str]] = {}
    ids: set[str] = set()
    for row in rows:
        if set(row) != set(REVIEW_COLUMNS):
            raise MergeInputError(f"标注者 {name} 的列与发出的 review queue 不一致")
        key = (row.get("review_key") or "").strip()
        if not key or key in actual:
            raise MergeInputError(f"标注者 {name} 有空/重复 review_key：{key!r}")
        if key not in expected:
            raise MergeInputError(f"标注者 {name} 提交了基准外 review_key：{key}")
        for col in ("question", "document_title", "candidate_text_status", "candidate_text"):
            if row.get(col, "") != expected[key].get(col, ""):
                raise MergeInputError(f"标注者 {name} 修改了 {key} 的固定字段：{col}")
        row["relevant"] = _label(row.get("relevant"), f"{name}/{key}")
        annotator_id = (row.get("annotator_id") or "").strip()
        if not annotator_id:
            raise MergeInputError(f"标注者 {name}/{key} 缺少 annotator_id")
        ids.add(annotator_id)
        actual[key] = row
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise MergeInputError(
            f"标注者 {name} 的样本集合不完整：缺 {len(missing)}，多 {len(extra)}")
    if len(ids) != 1:
        raise MergeInputError(f"标注者 {name} 的 annotator_id 必须在整份表中保持一致")
    return next(iter(ids)), actual


def _validate_adjudications(
    rows: list[dict[str, str]], unresolved: set[str], reviewer_ids: set[str],
) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for row in rows:
        if set(row) != set(ADJUDICATION_COLUMNS):
            raise MergeInputError("第三方裁决 CSV 列必须为 review_key, adjudicated, adjudicator_id, note")
        key = (row.get("review_key") or "").strip()
        if not key or key in result:
            raise MergeInputError(f"第三方裁决有空/重复 review_key：{key!r}")
        if key not in unresolved:
            raise MergeInputError(f"第三方裁决不能覆盖已一致样本：{key}")
        row["adjudicated"] = _label(row.get("adjudicated"), f"裁决/{key}")
        adjudicator_id = (row.get("adjudicator_id") or "").strip()
        if not adjudicator_id:
            raise MergeInputError(f"第三方裁决/{key} 缺少 adjudicator_id")
        if adjudicator_id in reviewer_ids:
            raise MergeInputError(f"第三方裁决者不能与两位初审者相同：{key}")
        row["adjudicator_id"] = adjudicator_id
        result[key] = row
    return result


def merge_review_labels(
    queue_rows: list[dict[str, str]],
    reviewer_a_rows: list[dict[str, str]],
    reviewer_b_rows: list[dict[str, str]],
    adjudication_rows: list[dict[str, str]] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Validate two complete blind sheets and merge consensus/adjudications."""
    expected = _queue_map(queue_rows)
    reviewer_a_id, a = _validate_reviewer(reviewer_a_rows, expected, "A")
    reviewer_b_id, b = _validate_reviewer(reviewer_b_rows, expected, "B")
    if reviewer_a_id == reviewer_b_id:
        raise MergeInputError("两位独立标注者的 annotator_id 必须不同")

    disputed = {
        key for key in expected
        if not (a[key]["relevant"] == b[key]["relevant"]
                and a[key]["relevant"] in LABELS)
    }
    adjudications = _validate_adjudications(
        adjudication_rows or [], disputed, {reviewer_a_id, reviewer_b_id})

    merged: dict[str, dict[str, Any]] = {}
    for key in sorted(expected):
        label_a, label_b = a[key]["relevant"], b[key]["relevant"]
        decision = ""
        status = "unresolved"
        adjudicator_id = ""
        if label_a == label_b and label_a in LABELS:
            decision = label_a
            status = "consensus"
        elif key in adjudications:
            adjudicator_id = adjudications[key]["adjudicator_id"]
            decision = adjudications[key]["adjudicated"]
            if decision:
                status = "adjudicated"
            else:
                status = "adjudicator_unknown"
        elif not label_a and not label_b:
            status = "unknown"
        merged[key] = {
            "relevant": decision,
            "status": status,
            "annotator_a_id": reviewer_a_id,
            "annotator_a_label": label_a,
            "annotator_b_id": reviewer_b_id,
            "annotator_b_label": label_b,
            "adjudicator_id": adjudicator_id,
            "note_a": a[key].get("note", ""),
            "note_b": b[key].get("note", ""),
            "adjudication_note": adjudications.get(key, {}).get("note", ""),
        }
    return merged, {"A": reviewer_a_id, "B": reviewer_b_id}


def _interrater_agreement(merged_labels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Summarize agreement from paired, independent human labels only."""
    rows = list(merged_labels.values())
    paired = [
        (row.get("annotator_a_label", ""), row.get("annotator_b_label", ""))
        for row in rows
        if row.get("annotator_a_label") in LABELS
        and row.get("annotator_b_label") in LABELS
    ]
    n = len(paired)
    matrix = {
        "A_yes_B_yes": sum(a == "yes" and b == "yes" for a, b in paired),
        "A_yes_B_no": sum(a == "yes" and b == "no" for a, b in paired),
        "A_no_B_yes": sum(a == "no" and b == "yes" for a, b in paired),
        "A_no_B_no": sum(a == "no" and b == "no" for a, b in paired),
    }
    reviewer_a_counts = {
        "yes": sum(row.get("annotator_a_label", "") == "yes" for row in rows),
        "no": sum(row.get("annotator_a_label", "") == "no" for row in rows),
        "blank": sum(row.get("annotator_a_label", "") not in LABELS for row in rows),
    }
    reviewer_b_counts = {
        "yes": sum(row.get("annotator_b_label", "") == "yes" for row in rows),
        "no": sum(row.get("annotator_b_label", "") == "no" for row in rows),
        "blank": sum(row.get("annotator_b_label", "") not in LABELS for row in rows),
    }

    if n:
        observed = (matrix["A_yes_B_yes"] + matrix["A_no_B_no"]) / n
        a_yes = (matrix["A_yes_B_yes"] + matrix["A_yes_B_no"]) / n
        a_no = 1.0 - a_yes
        b_yes = (matrix["A_yes_B_yes"] + matrix["A_no_B_yes"]) / n
        b_no = 1.0 - b_yes
        expected = a_yes * b_yes + a_no * b_no
    else:
        observed = None
        expected = None

    kappa = None
    undefined_reason = None
    if n == 0:
        undefined_reason = "no_complete_pairs"
    elif expected is not None and expected >= 1.0 - 1e-12:
        undefined_reason = "expected_agreement_is_one"
    else:
        kappa = (observed - expected) / (1.0 - expected)

    return {
        "scope": "paired nonblank yes/no labels from reviewers A and B; blanks, adjudication, and current YAML labels are excluded",
        "review_rows": len(rows),
        "paired_labeled_rows": n,
        "incomplete_pairs": len(rows) - n,
        "pair_coverage": round(n / len(rows), 4) if rows else 0.0,
        "reviewer_a_counts": reviewer_a_counts,
        "reviewer_b_counts": reviewer_b_counts,
        "confusion_matrix": matrix,
        "observed_agreement": round(observed, 4) if observed is not None else None,
        "expected_agreement": round(expected, 4) if expected is not None else None,
        "cohen_kappa": round(kappa, 4) if kappa is not None else None,
        "undefined_reason": undefined_reason,
    }

def build_reviewed_candidate_copy(
    source_rows: list[dict[str, str]],
    queue_rows: list[dict[str, str]],
    manifest: dict[str, Any],
    current_yaml_labels: dict[tuple[str, str], str],
    merged_labels: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Join validated human decisions onto a new copy of the raw trace CSV."""
    source_run_ids = {r.get("source_run_id", "").strip()
                      for r in source_rows if r.get("candidate_status") == "current"}
    if source_run_ids != {manifest.get("source_run_id", "")}:
        raise MergeInputError("候选 CSV 的 source_run_id 与内部 manifest 不一致")

    candidate_by_key: dict[tuple[str, str], dict[str, str]] = {}
    for row in source_rows:
        if row.get("candidate_status") != "current":
            continue
        key = _candidate_key(row)
        if not all(key) or key in candidate_by_key:
            raise MergeInputError(f"源 trace 存在空/重复候选键：{key}")
        candidate_by_key[key] = row
    if len(candidate_by_key) != manifest.get("actual_trace_candidates"):
        raise MergeInputError("源 trace 候选数与内部 manifest 不一致")

    queue_map = _queue_map(queue_rows)
    items = {str(item.get("review_key") or ""): item
             for item in manifest.get("items", [])}
    if len(items) != len(manifest.get("items", [])) or set(items) != set(queue_map):
        raise MergeInputError("内部 manifest 与盲审队列样本集合不一致")
    if set(merged_labels) != set(queue_map):
        raise MergeInputError("合并标签与盲审队列样本集合不一致")

    queue_source_keys: set[tuple[str, str]] = set()
    for review_key, item in items.items():
        source_key = ((item.get("case_id") or "").strip(),
                      (item.get("chunk_id") or "").strip())
        if not all(source_key) or source_key not in candidate_by_key:
            raise MergeInputError(f"内部映射无法定位原始候选：{review_key}")
        if source_key in queue_source_keys:
            raise MergeInputError(f"多个 review_key 映射到相同原始候选：{source_key}")
        queue_source_keys.add(source_key)
        raw = candidate_by_key[source_key]
        text = raw.get("candidate_text") or ""
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != item.get("candidate_text_sha256"):
            raise MergeInputError(f"源 trace 正文哈希不匹配：{review_key}")
        if _review_key(raw) != review_key:
            raise MergeInputError(f"源 trace review_key 不匹配：{review_key}")
        public = queue_map[review_key]
        if (raw.get("question", "") != public.get("question", "")
                or raw.get("title", "") != public.get("document_title", "")
                or text != public.get("candidate_text", "")):
            raise MergeInputError(f"源 trace 与标注表内容不匹配：{review_key}")

    by_case: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "yes": 0, "no": 0, "blank": 0})
    output_rows = [dict(row) for row in source_rows]
    current_yaml_count = 0
    for row in output_rows:
        if row.get("candidate_status") != "current":
            row["relevant"] = ""
            continue
        key = _candidate_key(row)
        case_id = key[0]
        label = current_yaml_labels.get(key, "")
        if label:
            current_yaml_count += 1
        else:
            review_key = _review_key(row)
            label = merged_labels.get(review_key, {}).get("relevant", "")
        row["relevant"] = label
        counts = by_case[case_id]
        counts["total"] += 1
        counts[label if label in LABELS else "blank"] += 1

    review_status_counts = Counter(x["status"] for x in merged_labels.values())
    current_yes = sum(1 for key, val in current_yaml_labels.items()
                      if key in candidate_by_key and val == "yes")
    current_no = sum(1 for key, val in current_yaml_labels.items()
                     if key in candidate_by_key and val == "no")
    human_consensus = sum(1 for x in merged_labels.values()
                          if x["status"] == "consensus")
    human_adjudicated = sum(1 for x in merged_labels.values()
                            if x["status"] == "adjudicated")
    unresolved = sum(1 for x in merged_labels.values() if not x["relevant"])
    eligible_cases = sorted(
        cid for cid, c in by_case.items()
        if c["blank"] == 0 and c["yes"] > 0 and c["no"] > 0)
    summary: dict[str, Any] = {
        "source_run_id": manifest.get("source_run_id"),
        "raw_candidate_rows": len(source_rows),
        "actual_trace_candidates": len(candidate_by_key),
        "current_yaml_labels_applied": current_yaml_count,
        "current_yaml_yes": current_yes,
        "current_yaml_no": current_no,
        "human_consensus_labels": human_consensus,
        "human_adjudicated_labels": human_adjudicated,
        "unresolved_review_rows": unresolved,
        "review_status_counts": dict(review_status_counts),
        "total_labeled_candidates": sum(c["yes"] + c["no"] for c in by_case.values()),
        "all_candidates_labeled": all(c["blank"] == 0 for c in by_case.values()),
        "precision_eligible_cases_for_gold_check": eligible_cases,
        "case_coverage": dict(sorted(by_case.items())),
        "interrater_agreement": _interrater_agreement(merged_labels),
        "source_candidate_sha256": manifest.get("source_candidate_sha256"),
        "warning": ("This file is an internal annotation join, not a new metric. "
                    "Run build_gold_complete.py check and independently review before apply."),
    }
    return output_rows, summary


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewer-a", required=True, help="标注者 A 的完整回传 CSV")
    parser.add_argument("--reviewer-b", required=True, help="标注者 B 的完整回传 CSV")
    parser.add_argument("--adjudications", default="", help="可选第三人裁决 CSV")
    parser.add_argument("--queue", default="annotations/contest-20261103-ragtrace/review-queue.csv")
    parser.add_argument("--manifest", default="annotations/contest-20261103-ragtrace/review-queue-internal.json")
    parser.add_argument("--candidates", default="runs/contest-20261103-ragtrace-candidates.csv")
    parser.add_argument("--suite-dir", default="suites/campus_assistant/rag")
    parser.add_argument("--out", default="runs/contest-20261103-ragtrace-candidates-reviewed.csv")
    parser.add_argument("--summary", default="annotations/contest-20261103-ragtrace/review-merge-internal.json")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已有输出文件")
    args = parser.parse_args(argv)

    try:
        queue_path, manifest_path = _path(args.queue), _path(args.manifest)
        candidates_path = _path(args.candidates)
        reviewer_a_path, reviewer_b_path = _path(args.reviewer_a), _path(args.reviewer_b)
        out_path, summary_path = _path(args.out), _path(args.summary)
        for needed in (queue_path, manifest_path, candidates_path, reviewer_a_path, reviewer_b_path):
            if not needed.is_file():
                raise MergeInputError(f"找不到输入文件：{needed}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual_source_hash = hashlib.sha256(candidates_path.read_bytes()).hexdigest()
        if actual_source_hash != manifest.get("source_candidate_sha256"):
            raise MergeInputError("原始候选 CSV 指纹与盲审 manifest 不一致；请确认使用同一批文件")
        queue_fields, queue_rows = _read_csv(queue_path)
        if queue_fields != REVIEW_COLUMNS:
            raise MergeInputError("官方 review queue 列与当前合并器契约不一致")
        _, reviewer_a_rows = _read_csv(reviewer_a_path)
        _, reviewer_b_rows = _read_csv(reviewer_b_path)
        reviewer_a_id, a = _validate_reviewer(reviewer_a_rows, _queue_map(queue_rows), "A")
        reviewer_b_id, b = _validate_reviewer(reviewer_b_rows, _queue_map(queue_rows), "B")
        if reviewer_a_id == reviewer_b_id:
            raise MergeInputError("两位独立标注者的 annotator_id 必须不同")
        disputed = {key for key in a if not (a[key]["relevant"] == b[key]["relevant"]
                                              and a[key]["relevant"] in LABELS)}
        adj_rows: list[dict[str, str]] = []
        if args.adjudications:
            adj_fields, adj_rows = _read_csv(_path(args.adjudications))
            if adj_fields != ADJUDICATION_COLUMNS:
                raise MergeInputError("第三方裁决 CSV 列必须为 review_key, adjudicated, adjudicator_id, note")
        adjudications = _validate_adjudications(adj_rows, disputed, {reviewer_a_id, reviewer_b_id})
        merged, reviewer_ids = merge_review_labels(queue_rows, reviewer_a_rows, reviewer_b_rows, adj_rows)
        candidate_fields, candidate_rows = _read_csv(candidates_path)
        if "relevant" not in candidate_fields:
            raise MergeInputError("原始候选 CSV 缺少 relevant 列")
        current_labels = _load_current_yaml_labels(_path(args.suite_dir))
        output_rows, summary = build_reviewed_candidate_copy(
            candidate_rows, queue_rows, manifest, current_labels, merged)
        summary["reviewers"] = reviewer_ids
        summary["adjudicator_rows"] = len(adjudications)
        summary["source_candidate_file"] = str(candidates_path)
        summary["output_candidate_file"] = str(out_path)
        summary["summary_file"] = str(summary_path)
        if out_path.exists() and not args.overwrite:
            raise MergeInputError(f"输出文件已存在；核对后如需替换请加 --overwrite：{out_path}")
        if summary_path.exists() and not args.overwrite:
            raise MergeInputError(f"摘要文件已存在；核对后如需替换请加 --overwrite：{summary_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=candidate_fields)
            writer.writeheader()
            writer.writerows(output_rows)
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"合并失败：{exc}", file=sys.stderr)
        return 2

    print(json.dumps({k: v for k, v in summary.items()
                      if k not in {"case_coverage", "reviewers"}},
                     ensure_ascii=False, indent=2))
    print(f"reviewed_candidate_copy={out_path}")
    print(f"internal_summary={summary_path}")
    print("原始 trace CSV 未修改；请先用 build_gold_complete.py check 检查覆盖，不要把本输出直接当成完整 precision 结果。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
