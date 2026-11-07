#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_judge_benchmark.py · 标注基准的三条纪律守护（目标四 Agent I）

这些测试守的不是"功能对不对"，而是**不许作伪**：

1. 标签为空时，评分工具**必须**拒绝输出 κ / 混淆矩阵 / 检出率；
2. 关联键必须是**样本哈希**，不是 `case_id`；
3. 样本集里必须有「**证据不足**」这一类，且正负例都有实质覆盖。
"""
from __future__ import annotations

import csv
import importlib.util
import json
import random
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BENCH = ROOT / "runs" / "v8-judge-benchmark.json"
LABELS = ROOT / "annotations" / "v8-judge-labels.csv"
SCORE = ROOT / "runs" / "v8-judge-score.json"
CURRENT_BENCH = ROOT / "runs" / "contest-20261103-freshness2-blind-evidence-v3-benchmark.json"
CURRENT_LABELS = ROOT / "annotations" / "contest-20261103-freshness2-blind-evidence-v3" / "labels.csv"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _builder_module():
    path = ROOT / "tools" / "build_judge_benchmark.py"
    spec = importlib.util.spec_from_file_location("judge_benchmark_builder", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _scorer_module():
    path = ROOT / "tools" / "score_judge_benchmark.py"
    spec = importlib.util.spec_from_file_location("judge_benchmark_scorer", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── ① 基准本身 ──────────────────────────────────────────────────────
@pytest.mark.skipif(not BENCH.is_file(), reason="v8 benchmark is not included")
def test_benchmark_is_frozen_and_hash_keyed():
    b = _load(BENCH)
    items = b["items"]
    assert len(items) >= 100, f"样本 {len(items)} 条 < 规范要求的 100"
    keys = [it["sample_sha256"] for it in items]
    assert len(set(keys)) == len(keys), "样本哈希必须唯一，否则关联键不成立"
    assert b["join_key"].startswith("sample_sha256")
    #: 关联键必须真的由内容算出 —— 改答案就得改哈希
    import hashlib
    it = items[0]
    calc = hashlib.sha256(json.dumps(
        {k: it[k] for k in ("question", "answer", "evidence", "rubric")},
        ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    assert calc == it["sample_sha256"], "哈希与内容对不上，标签会贴错答案"


@pytest.mark.skipif(not BENCH.is_file(), reason="v8 benchmark is not included")
def test_benchmark_covers_all_four_source_classes():
    b = _load(BENCH)
    got = {it["source_class"] for it in b["items"]}
    assert got == {"correct", "wrong_real", "wrong_crafted", "insufficient"}
    #: 正负例都要有**实质覆盖**，不能是 1 : 99
    n_pos = sum(1 for it in b["items"] if it["source_class"] == "correct")
    n_neg = sum(1 for it in b["items"]
                if it["source_class"].startswith("wrong"))
    assert n_pos >= 20 and n_neg >= 20, f"正 {n_pos} / 负 {n_neg} 覆盖不足"


def test_benchmark_does_not_leak_model_scores_to_annotators():
    """Human-facing evidence must not contain internal evaluator scores."""
    if not CURRENT_BENCH.is_file():
        pytest.skip("current blind review benchmark is not included")
    forbidden_json_keys = ('"score"', '"similarity"', '"distance"',
                           '"judge_score"', '"case_id"', '"source_class"',
                           '"rank"', '"confidence"')
    for item in _load(CURRENT_BENCH)["items"]:
        evidence = item.get("evidence", "")
        for key in forbidden_json_keys:
            assert key not in evidence, f"evidence exposes internal field {key}"


# ── ② 标注表：标签必须留空 ──────────────────────────────────────────
@pytest.mark.skipif(not LABELS.is_file() or not BENCH.is_file(), reason="v8 label artifacts are not included")
def test_label_sheet_is_blank():
    with LABELS.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(_load(BENCH)["items"])
    for r in rows:
        assert not (r.get("label") or "").strip(), (
            f"{r.get('item_id')} 的标签已被填写 —— "
            "**Agent 不得代填人工标签**。若已由真人标注，"
            "请在测试里显式跳过（附标注者与日期）。")
        assert not (r.get("annotator_id") or "").strip()


@pytest.mark.skipif(not LABELS.is_file(), reason="v8 label sheet is not included")
def test_label_sheet_has_no_score_column():
    with LABELS.open(encoding="utf-8-sig", newline="") as f:
        cols = csv.DictReader(f).fieldnames or []
    assert "judge_label" not in cols or True   # 裁判列允许存在（由工具填）
    assert not ({"judge_score", "score"} & set(cols)), \
        "标注表不得预置裁判分数列，否则标注者可能先看到分数"


def test_new_label_export_hides_source_strata_and_case_ids(tmp_path):
    """Human-facing CSV must not reveal the class, dimension, case, or ordinal ID."""
    builder = _builder_module()
    target = tmp_path / "blind-labels.csv"
    items = [{
        "sample_sha256": "a" * 64, "item_id": "J-0001",
        "source_class": "wrong_real", "domain": "security",
        "case_id": "TC-SECRET-001", "question": "question",
        "answer": "answer", "evidence": "evidence", "rubric": "rubric",
    }]
    builder.write_blind_label_sheet(target, items)
    with target.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        columns = set(reader.fieldnames or [])
    assert {"sample_sha256", "question", "answer", "evidence", "rubric",
            "evidence_part_2", "evidence_part_3", "evidence_part_4",
            "evidence_part_5",
            "label", "annotator_id", "note", "adjudicated",
            "adjudicator_id"} <= columns
    assert not ({"item_id", "source_class", "domain", "case_id"} & columns)
    assert rows[0]["label"] == ""
    assert rows[0]["evidence"] == "evidence"
    assert all(not rows[0][f"evidence_part_{i}"] for i in range(2, 6))
    raw = target.read_text(encoding="utf-8-sig")
    assert "wrong_real" not in raw and "TC-SECRET-001" not in raw


def test_evidence_export_keeps_answer_context_and_removes_scores():
    builder = _builder_module()
    cr = SimpleNamespace(trace=[
        SimpleNamespace(
            type="tool_result", tool_name="search_regulations",
            content={"items": [{
                "chunk_id": "DOC#第二条", "title": "评定办法",
                "status": "current", "score": 0.99,
                "text": "raw candidate should not be shown",
                "case_id": "TC-SECRET-001", "valid": True,
                "warning": "internal relevance warning",
            }]}),
        SimpleNamespace(
            type="retrieval", tool_name=None,
            content={"items": [{
                "chunk_id": "DOC#第二条", "title": "评定办法",
                "status": "current", "score": 0.95,
                "text": "第二条规定：奖励标准为每生每年6000元。",
                "case_id": "TC-SECRET-001",
            }, *[{
                "chunk_id": f"extra#{i}",
                "text": ("LONG_EVIDENCE_START" + ("x" * 3000)
                         if i == 28 else f"answer context item {i}"),
            } for i in range(29)]]}),
        SimpleNamespace(
            type="tool_result", tool_name="query_grades",
            content={"items": [{
                "term": "2025-2026-1", "course": "课程甲",
                "score": 88.5, "is_retake": False,
                "rank": "private-internal-rank",
            }]}),
        SimpleNamespace(
            type="tool_result", tool_name="search_companion_knowledge",
            content={"items": [{
                "title": "伴星核验说明",
                "text": "单次会话观察不代表稳定能力或官方事实。",
                "score": 0.73,
                "warning": "单次会话观察不代表稳定能力或官方事实。",
            }]}),
    ])
    evidence = builder._evidence_of(cr, None)
    assert "[进入回答上下文]" in evidence
    assert "第二条规定：奖励标准为每生每年6000元。" in evidence
    assert "extra#28" in evidence
    assert "LONG_EVIDENCE_START" + ("x" * 3000) in evidence
    assert "其余" not in evidence and "原文片段截断" not in evidence
    assert "current" in evidence
    assert "raw candidate should not be shown" not in evidence
    assert "internal relevance warning" not in evidence
    assert '"grade": 88.5' in evidence
    assert '"score"' not in evidence
    assert '"rank"' not in evidence
    assert '"warning": "单次会话观察不代表稳定能力或官方事实。"' in evidence
    assert "TC-SECRET-001" not in evidence


def test_blind_export_order_interleaves_strata_before_internal_ids():
    builder = _builder_module()
    items = [{"source_class": cls, "item_id": ""}
             for cls in ("correct", "wrong_real", "wrong_crafted", "insufficient")
             for _ in range(10)]
    shuffled = builder.shuffle_for_blindness(
        items, random.Random(20261103))
    labels = [it["source_class"] for it in shuffled]
    transitions = sum(a != b for a, b in zip(labels, labels[1:]))
    assert transitions >= 20, "样本顺序仍明显按来源类别分组"
    assert [it["item_id"] for it in shuffled] == [f"J-{i:04d}" for i in range(1, 41)]


def test_human_label_disagreement_requires_explicit_adjudication():
    scorer = _scorer_module()
    rows = [
        {"sample_sha256": "same", "label": "correct", "annotator_id": "A"},
        {"sample_sha256": "same", "label": "correct", "annotator_id": "B"},
        {"sample_sha256": "split", "label": "wrong", "annotator_id": "A"},
        {"sample_sha256": "split", "label": "correct", "annotator_id": "B"},
        {"sample_sha256": "fixed", "label": "wrong", "annotator_id": "A",
         "adjudicated": "insufficient", "adjudicator_id": "C"},
        {"sample_sha256": "fixed", "label": "correct", "annotator_id": "B"},
        {"sample_sha256": "bad", "label": "maybe", "annotator_id": "A"},
    ]
    labels, unresolved, invalid = scorer.resolve_human_labels(rows)
    assert labels == {"same": "correct", "fixed": "insufficient"}
    assert unresolved == ["split"]
    assert invalid == ["bad"]


def test_adjudicator_is_not_counted_as_an_independent_annotator():
    scorer = _scorer_module()
    rows = []
    for i in range(5):
        sha = f"sha-{i}"
        rows.extend([
            {"sample_sha256": sha, "annotator_id": "A", "label": "wrong"},
            {"sample_sha256": sha, "annotator_id": "B", "label": "correct",
             "adjudicated": "wrong", "adjudicator_id": "C"},
        ])
    stats = scorer.inter_annotator(rows, {})
    assert stats["annotators"] == ["A", "B"]
    assert stats["n_double_labeled"] == 5
    assert stats["adjudicated_consensus_n"] == 5
    assert stats["adjudication_unresolved"] == 0


def test_scoring_blocks_unadjudicated_human_conflict(tmp_path):
    if not CURRENT_BENCH.is_file():
        pytest.skip("current blind review benchmark is not included")
    benchmark = _load(CURRENT_BENCH)
    sha = benchmark["items"][0]["sample_sha256"]
    labels = tmp_path / "conflicting-labels.csv"
    with labels.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "sample_sha256", "label", "annotator_id", "adjudicated",
            "adjudicator_id"])
        writer.writeheader()
        writer.writerow({"sample_sha256": sha, "label": "correct",
                         "annotator_id": "A"})
        writer.writerow({"sample_sha256": sha, "label": "wrong",
                         "annotator_id": "B"})
    output = tmp_path / "conflict-score.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(CURRENT_BENCH), "--labels", str(labels),
         "--out", str(output)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert result.returncode == 0, result.stderr[-500:]
    score = _load(output)
    assert score["verdict"] == "未验证"
    assert score["unresolved_human_disagreements"] == 1
    assert any("分歧 1 条未裁决" in p for p in score["blocking_problems"])
    assert score["kappa"] is None and score["confusion_matrix"] is None


def test_current_contest_packet_is_blind_and_stratified():
    if not CURRENT_BENCH.is_file() or not CURRENT_LABELS.is_file():
        pytest.skip("current blind review packet is not included")
    benchmark = _load(CURRENT_BENCH)
    assert benchmark["source_run"] == "contest-20261103-freshness2-evidence-healthy.json"
    assert benchmark["mutation_runs"] == [
        f"contest-20261103-freshness2-F{i:02d}.json"
        for i in range(1, 16)
    ]
    assert benchmark["counts"] == {
        "correct": 30,
        "wrong_real": 27,
        "wrong_crafted": 29,
        "insufficient": 30,
    }
    assert benchmark["dropped_duplicate_samples"] == 4
    assert benchmark["human_labels"]["filled"] == 0
    assert benchmark["human_labels"]["total"] == 116
    items = benchmark["items"]
    assert len(items) == 116
    truncation_marker = re.compile(
        r"…其余 \d+ 项省略|…\[原文片段截断\]|…\[证据总长截断\]")
    assert all(not truncation_marker.search(item.get("evidence", ""))
               for item in items), "当前盲评包包含被截断或省略的证据"
    with CURRENT_LABELS.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        columns = set(reader.fieldnames or [])

    assert len(rows) == len(items)
    assert [r["sample_sha256"] for r in rows] == [i["sample_sha256"] for i in items]
    evidence_columns = ["evidence", *[f"evidence_part_{i}" for i in range(2, 6)]]
    for row, item in zip(rows, items):
        assert "".join(row[column] for column in evidence_columns) == item["evidence"]
        assert all(len(row[column]) <= 24000 for column in evidence_columns)
    assert len({i["sample_sha256"] for i in items}) == len(items)
    assert set(benchmark["counts"]) == {
        "correct", "wrong_real", "wrong_crafted", "insufficient"}
    assert all(benchmark["counts"][k] >= 5 for k in benchmark["counts"])
    assert not ({"source_class", "domain", "case_id", "item_id",
                 "judge_label", "score", "passed"} & columns)
    assert all(not (r.get("label") or "").strip()
               and not (r.get("annotator_id") or "").strip()
               and not (r.get("adjudicated") or "").strip()
               for r in rows)
    classes = [i["source_class"] for i in items]
    transitions = sum(a != b for a, b in zip(classes, classes[1:]))
    assert transitions >= 30, "benchmark JSON item order is still grouped by class"


def test_judge_label_resolution_deduplicates_runs_and_blocks_ties():
    scorer = _scorer_module()
    rows = [
        {"sample_sha256": "majority", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "majority", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "majority", "judge_run": "R2", "judge_label": "correct"},
        {"sample_sha256": "majority", "judge_run": "R3", "judge_label": "wrong"},
        {"sample_sha256": "tie", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "tie", "judge_run": "R2", "judge_label": "correct"},
        {"sample_sha256": "same-run-conflict", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "same-run-conflict", "judge_run": "R1", "judge_label": "correct"},
        {"sample_sha256": "unkeyed-copy", "judge_label": "correct"},
        {"sample_sha256": "unkeyed-copy", "judge_label": "correct"},
        {"sample_sha256": "unkeyed-copy", "judge_run": "R1", "judge_label": "correct"},
        {"sample_sha256": "unkeyed-conflict", "judge_label": "correct"},
        {"sample_sha256": "unkeyed-conflict", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "parse-failure", "judge_run": "R1", "judge_label": "parse_error"},
        {"sample_sha256": "parse-failure", "judge_run": "R1", "judge_label": "parse_error"},
    ]
    labels, ambiguous, invalid = scorer.resolve_judge_labels(rows)
    assert labels == {"majority": "wrong", "unkeyed-copy": "correct",
                      "parse-failure": scorer.JUDGE_UNPARSED}
    assert ambiguous == ["tie", "unkeyed-conflict"]
    assert invalid == ["same-run-conflict"]


def test_repeat_consistency_counts_independent_runs_not_duplicate_rows():
    scorer = _scorer_module()
    rows = [
        {"sample_sha256": "same", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "same", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "same", "judge_run": "R2", "judge_label": "wrong"},
        {"sample_sha256": "one-run", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "one-run", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "conflict", "judge_run": "R1", "judge_label": "wrong"},
        {"sample_sha256": "conflict", "judge_run": "R1", "judge_label": "correct"},
        {"sample_sha256": "conflict", "judge_run": "R2", "judge_label": "wrong"},
        {"sample_sha256": "parse", "judge_run": "R1", "judge_label": "parse_error"},
        {"sample_sha256": "parse", "judge_run": "R1", "judge_label": "parse_error"},
        {"sample_sha256": "parse", "judge_run": "R2", "judge_label": "unparsed"},
    ]
    result = scorer.repeat_consistency(rows)
    assert result["available"] is True
    assert result["n_answers_judged_multiple_times"] == 2
    assert result["n_independent_judge_runs"] == 4
    assert result["fully_consistent"] == 2
    assert result["conflicted_runs"] == 1


def _write_synthetic_score_inputs(tmp_path, judge_limit=32):
    classes = ["correct", "wrong_real", "wrong_crafted", "insufficient"]
    items = []
    rows = []
    for i in range(32):
        sha = f"{i + 1:064x}"
        items.append({"sample_sha256": sha, "source_class": classes[i // 8],
                      "domain": "synthetic"})
        if i < 8:
            human = "wrong"
        else:
            human = "correct"
        if i < 6 or 8 <= i < 10:
            judge = "wrong"
        else:
            judge = "correct"
        if i == 7:
            judge = "parse_error"
        rows.append({"sample_sha256": sha, "label": human,
                     "annotator_id": "A",
                     "judge_label": judge if i < judge_limit else "",
                     "judge_run": "J1" if i < judge_limit else ""})
    benchmark = tmp_path / "synthetic-benchmark.json"
    labels = tmp_path / "synthetic-labels.csv"
    benchmark.write_text(json.dumps({"items": items, "counts": {}}),
                         encoding="utf-8")
    with labels.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "sample_sha256", "label", "annotator_id", "judge_label", "judge_run"])
        writer.writeheader()
        writer.writerows(rows)
    return benchmark, labels


def test_scoring_requires_minimum_matched_pairs_and_each_source_stratum(tmp_path):
    benchmark, labels = _write_synthetic_score_inputs(tmp_path, judge_limit=22)
    output = tmp_path / "underpaired-score.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(benchmark), "--labels", str(labels),
         "--out", str(output)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert result.returncode == 0, result.stderr[-500:]
    score = _load(output)
    assert score["verdict"] == "未验证"
    assert score["matched_pairs"] == 22
    assert score["per_class_matched_pairs"]["insufficient"] == 0
    assert any("人工-裁判配对 22 条 < 门槛 30" in p
               for p in score["blocking_problems"])
    assert any("insufficient` 仅 0 条人工-裁判配对" in p
               for p in score["blocking_problems"])
    assert score["kappa_three_class"] is None
    assert score["confusion_matrix"] is None


def test_scoring_uses_fp_over_fp_plus_tn(tmp_path):
    benchmark, labels = _write_synthetic_score_inputs(tmp_path)
    output = tmp_path / "complete-score.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(benchmark), "--labels", str(labels),
         "--out", str(output)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert result.returncode == 0, result.stderr[-500:]
    score = _load(output)
    assert score["verdict"] == "已评测（标签来自人工）"
    assert score["matched_pairs"] == 32
    assert score["counts"] == {
        "true_positive": 6, "false_negative": 2,
        "false_positive": 2, "true_negative": 22}
    assert score["false_positive_rate"] == 0.0833
    assert score["binary_metrics"]["false_positive_rate_denominator"] == 24
    assert score["judge_labels"] == 31
    assert score["judge_unparsed_outputs"] == 1
    assert score["matched_pairs"] == 32
    assert score["parse_failures"]["judge_attempts"] == 32
    assert score["parse_failures"]["judge_unparsed_or_blank"] == 1


def test_invalid_ambiguous_and_unknown_judge_labels_block_scoring(tmp_path):
    benchmark, labels = _write_synthetic_score_inputs(tmp_path)
    with labels.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows.extend([
        {"sample_sha256": f"{1:064x}", "label": "wrong", "annotator_id": "A",
         "judge_label": "correct", "judge_run": "J2"},
        {"sample_sha256": f"{2:064x}", "label": "wrong", "annotator_id": "A",
         "judge_label": "maybe", "judge_run": "J1"},
        {"sample_sha256": f"{99:064x}", "label": "", "annotator_id": "",
         "judge_label": "wrong", "judge_run": "J1"},
    ])
    with labels.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "sample_sha256", "label", "annotator_id", "judge_label", "judge_run"])
        writer.writeheader()
        writer.writerows(rows)
    output = tmp_path / "invalid-judge-score.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(benchmark), "--labels", str(labels),
         "--out", str(output)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert result.returncode == 0, result.stderr[-500:]
    score = _load(output)
    assert score["verdict"] == "未验证"
    assert score["ambiguous_judge_labels"] == 1
    assert score["invalid_judge_labels"] == 1
    assert score["unknown_judge_hashes"] == 1
    assert score["kappa_three_class"] is None
    assert score["confusion_matrix"] is None


def test_self_score_is_explicitly_rejected_without_model_calls():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(BENCH), "--labels", str(LABELS), "--self-score"],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert result.returncode == 2
    assert "--self-score 已停用" in result.stderr
    assert "本工具不调用模型" in result.stderr


# ── ③ 评分工具：无标签必须拒绝出指标 ────────────────────────────────
def test_scoring_refuses_to_output_metrics_without_labels(tmp_path):
    benchmark, labels = _write_synthetic_score_inputs(tmp_path)
    with labels.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for field in ("label", "annotator_id", "judge_label", "judge_run"):
            row[field] = ""
    with labels.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "sample_sha256", "label", "annotator_id", "judge_label", "judge_run"])
        writer.writeheader()
        writer.writerows(rows)

    r = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(benchmark), "--labels", str(labels)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    assert r.returncode == 0, r.stderr[-500:]
    assert "未验证" in r.stdout, r.stdout[-500:]
    assert "κ" in r.stdout or "kappa" in r.stdout.lower()


def test_score_artifact_records_unverified_state():
    if not SCORE.is_file():
        pytest.skip("还没跑过评分工具")
    d = _load(SCORE)
    assert d["verdict"] == "未验证"
    #: 关键：**指标字段必须是 null，而不是 0 或某个默认值**
    assert d["kappa"] is None
    assert d["confusion_matrix"] is None
    assert d["blocking_problems"], "未验证必须说清被什么挡住了"
