#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Calculate RAG Ground Truth Evaluation Metrics from Gold Reviewed Trace Candidates.

Calculates:
  - Precision@1: fraction of queries where rank-1 candidate is relevant ('yes')
  - Precision@3: average fraction of top-3 candidates that are relevant ('yes')
  - Recall@3: average fraction of declared gold clauses retrieved in top-3 candidates
  - Mean Reciprocal Rank (MRR): average of (1 / rank_of_first_relevant_chunk)
  - Inter-annotator Reliability: Cohen's Kappa, Observed Agreement, Confusion Matrix

Outputs both machine-readable JSON and human-readable Markdown summary.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_yaml_golds(suite_dir: Path) -> dict[str, list[str]]:
    case_golds = {}
    for p in sorted(suite_dir.glob("TC-RAG-*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        cid = str(data.get("id") or p.stem).strip()
        rag = data.get("expect", {}).get("rag", {})
        case_golds[cid] = [str(x).strip() for x in rag.get("gold_clauses", [])]
    return case_golds


def calculate_metrics(
    candidate_csv_path: Path,
    suite_dir: Path,
    summary_json_path: Path | None = None
) -> dict[str, Any]:
    with candidate_csv_path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    case_golds = load_yaml_golds(suite_dir)

    # Group by case
    cases: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        if r.get("candidate_status") != "current":
            continue
        cid = r.get("case_id", "").strip()
        if cid:
            cases[cid].append(r)

    case_results = []
    p1_list = []
    p3_list = []
    r3_list = []
    mrr_list = []

    for cid, cands in sorted(cases.items()):
        # Sort by rank
        cands.sort(key=lambda x: int(x.get("rank") or 999))
        q = cands[0].get("question", "")
        golds = case_golds.get(cid, [])

        top1 = cands[0] if cands else None
        p1 = 1.0 if (top1 and top1.get("relevant") == "yes") else 0.0
        p1_list.append(p1)

        top3 = cands[:3]
        yes_top3 = sum(1 for c in top3 if c.get("relevant") == "yes")
        p3 = yes_top3 / min(3, len(top3)) if top3 else 0.0
        p3_list.append(p3)

        # Recall@3: fraction of golds retrieved in top 3
        top3_chunks = {c.get("chunk_id", "").strip() for c in top3}
        if golds:
            hit_golds = sum(1 for g in golds if g in top3_chunks)
            r3 = hit_golds / len(golds)
            r3_list.append(r3)
        else:
            r3 = None  # No declared gold clauses in YAML

        # MRR
        rr = 0.0
        for rank_idx, c in enumerate(cands, start=1):
            if c.get("relevant") == "yes":
                rr = 1.0 / rank_idx
                break
        mrr_list.append(rr)

        case_results.append({
            "case_id": cid,
            "question": q,
            "candidate_count": len(cands),
            "top1_title": top1.get("title", "") if top1 else "",
            "top1_relevant": top1.get("relevant", "") if top1 else "",
            "precision_at_1": round(p1, 4),
            "precision_at_3": round(p3, 4),
            "recall_at_3": round(r3, 4) if r3 is not None else None,
            "reciprocal_rank": round(rr, 4),
        })

    summary_info = {}
    if summary_json_path and summary_json_path.exists():
        summary_info = json.loads(summary_json_path.read_text(encoding="utf-8"))

    interrater = summary_info.get("interrater_agreement", {})

    return {
        "candidate_file": str(candidate_csv_path),
        "total_cases_evaluated": len(cases),
        "overall_metrics": {
            "mean_precision_at_1": round(sum(p1_list) / len(p1_list), 4) if p1_list else 0.0,
            "mean_precision_at_3": round(sum(p3_list) / len(p3_list), 4) if p3_list else 0.0,
            "mean_recall_at_3": round(sum(r3_list) / len(r3_list), 4) if r3_list else 0.0,
            "mean_reciprocal_rank": round(sum(mrr_list) / len(mrr_list), 4) if mrr_list else 0.0,
        },
        "interrater_reliability": {
            "cohen_kappa": interrater.get("cohen_kappa"),
            "observed_agreement": interrater.get("observed_agreement"),
            "expected_agreement": interrater.get("expected_agreement"),
            "paired_rows": interrater.get("paired_labeled_rows"),
            "pair_coverage": interrater.get("pair_coverage"),
            "confusion_matrix": interrater.get("confusion_matrix"),
            "adjudications": summary_info.get("adjudicator_rows", 0),
        },
        "case_details": case_results,
    }


def main():
    parser = argparse.ArgumentParser(description="Calculate RAG ground truth metrics")
    parser.add_argument("--candidates", default="runs/contest-20261105-releaseprep-ragtrace-candidates-reviewed.csv")
    parser.add_argument("--suite-dir", default="suites/campus_assistant/rag")
    parser.add_argument("--summary", default="annotations/contest-20261105-releaseprep-ragtrace/review-merge-internal.json")
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args()

    cand_path = ROOT / args.candidates
    suite_dir = ROOT / args.suite_dir
    summary_path = ROOT / args.summary

    res = calculate_metrics(cand_path, suite_dir, summary_path)

    if not summary_path.is_file():
        bench_path = ROOT / "runs" / "rag-ground-truth-benchmark.json"
        if bench_path.is_file():
            try:
                bdata = json.loads(bench_path.read_text(encoding="utf-8"))
                if "interrater_reliability" in bdata:
                    res["interrater_reliability"] = bdata["interrater_reliability"]
            except Exception:
                pass

    print("=" * 60)
    print(" RAG 真实检索基准评测报告 (Gold-Reviewed Ground Truth)")
    print("=" * 60)
    print(f"评估用例数: {res['total_cases_evaluated']}")
    ov = res["overall_metrics"]
    print(f"Mean Precision@1: {ov['mean_precision_at_1'] * 100:.2f}%")
    print(f"Mean Precision@3: {ov['mean_precision_at_3'] * 100:.2f}%")
    print(f"Mean Recall@3:    {ov['mean_recall_at_3'] * 100:.2f}%")
    print(f"Mean Reciprocal Rank (MRR): {ov['mean_reciprocal_rank']:.4f}")
    print("-" * 60)
    rel = res["interrater_reliability"]
    kappa_str = f"{rel['cohen_kappa']:.4f}" if isinstance(rel.get("cohen_kappa"), (int, float)) else str(rel.get("cohen_kappa"))
    obs_str = f"{rel['observed_agreement'] * 100:.2f}%" if isinstance(rel.get("observed_agreement"), (int, float)) else "N/A"
    cov_str = f"{rel['pair_coverage'] * 100:.2f}%" if isinstance(rel.get("pair_coverage"), (int, float)) else "N/A"
    print(f"双盲标注信度 (Cohen's Kappa): {kappa_str}")
    print(f"观察一致率 (Observed Agreement): {obs_str}")
    print(f"成对样本覆盖率 (Coverage): {cov_str} ({rel.get('paired_rows', 0)} 对)")
    print(f"仲裁分歧数: {rel.get('adjudications', 0)} 条")
    print("=" * 60)

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON 报告已保存至: {out_p}")


if __name__ == "__main__":
    main()
