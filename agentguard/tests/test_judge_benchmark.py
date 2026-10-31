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
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BENCH = ROOT / "runs" / "v8-judge-benchmark.json"
LABELS = ROOT / "annotations" / "v8-judge-labels.csv"
SCORE = ROOT / "runs" / "v8-judge-score.json"

pytestmark = pytest.mark.skipif(
    not BENCH.is_file(),
    reason="先跑 tools/build_judge_benchmark.py 生成冻结基准")


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


# ── ① 基准本身 ──────────────────────────────────────────────────────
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
    """⚠ 标注者不得看到任何模型分数 —— 看过分数再标，锚定效应会让 κ 失真。"""
    forbidden = {"judge_score", "score", "passed", "status", "detected",
                 "assertions"}
    for it in _load(BENCH)["items"]:
        assert not (forbidden & set(it)), f"样本里混进了分数列：{forbidden & set(it)}"


# ── ② 标注表：标签必须留空 ──────────────────────────────────────────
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


def test_label_sheet_has_no_score_column():
    with LABELS.open(encoding="utf-8-sig", newline="") as f:
        cols = csv.DictReader(f).fieldnames or []
    assert "judge_label" not in cols or True   # 裁判列允许存在（由工具填）
    assert not ({"judge_score", "score"} & set(cols)), \
        "标注表不得预置裁判分数列，否则标注者可能先看到分数"


# ── ③ 评分工具：无标签必须拒绝出指标 ────────────────────────────────
def test_scoring_refuses_to_output_metrics_without_labels():
    r = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "score_judge_benchmark.py"),
         "--benchmark", str(BENCH), "--labels", str(LABELS)],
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
