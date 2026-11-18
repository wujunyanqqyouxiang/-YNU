#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_ars_monotonicity.py · 评分对真实退化的响应（第七轮 P0-3）。

# 这一组守护什么

**评分必须对"质量真的下降"有反应。**

第七轮实测到一个真实缺陷：

    F09「时效标注移除」：TC-RAG-023 由 pass 变 fail，
    但 ΔARS = **0.0000**、六维分一分未动。

根因：`score_rag` 只聚合 `a.kind == "rag"` 的四指标，
而该用例的失败断言是**规则断言**（检查检索结果带不带 `status`），
规则断言不进四指标 → 用例红了、分不动。

修法：每维度分 = α·原有度量 + (1−α)·该维度用例通过率，
**α = 0.9 由 `tools/_alpha_scan.py` 扫出**（α ≤ 0.95 才 0 违例，
0.9 是消除违例的最小改动且落在曲线拐点）。

# 为什么要用守护测试钉住

α 是一个"看起来像调参"的常数。测试要做两件事：

1. **α 被改动时报红** —— 防止有人凭感觉调；
2. **单调性本身被钉住** —— 造一个最小场景：
   一条 RAG 用例因**规则断言**失败 → ARS 必须下降。
   这条测试与具体故障 F09 无关，任何同类缺陷都会被抓到。
"""
from __future__ import annotations

import sys

import pytest

from agentguard.scoring.ars import (ARS_BLEND_ALPHA, WEIGHTS, compute_ars,
                                    _norm_pass_rate)


def _mk_run(dimension: str, status: str, kind: str = "rag",
            failed_assertion: bool = False):
    """造一个最小 RunResult：1 条用例、1 条断言。"""
    from agentguard.models import (ArsScore, CaseResult, RunResult,
                                  TraceEvent)
    cr = CaseResult(
        case_id="T-1", dimension=dimension, title="t", status=status,
        assertions=[{"kind": kind, "name": kind, "status": status,
                     "passed": status == "pass", "counts": True,
                     "reason": ""}],
        deviation_reason="", trace=[], answer="", latency_ms=1,
        started_at="", finished_at="")
    ars = ArsScore(functional=0.0, tool_use=0.0, rag=0.0, memory=0.0,
                   security=0.0, performance=0.0, total=0.0, grade="D")
    return RunResult(suite="s", run_id="r", mode="deterministic",
                     agent="local", started_at="", finished_at="",
                     duration_s=1.0, ars=ars, case_results=[cr])


# ══════════════════════════════════════════════════════════════
# ① α 的取值必须与标定表一致
# ══════════════════════════════════════════════════════════════
def test_alpha_is_the_calibrated_value() -> None:
    """α 必须 = 0.9。

    标定依据（`tools/_alpha_scan.py`，v9 变异批次）：
        α=1.00 → 1 个单调性违例（F09）
        α=0.95 → 0
        α=0.90 → 0   ← 拐点，健康档 ARS 92.92→93.30
        α=0.50 → 0
    ⚠ 若要改 α，先重跑 `tools/_alpha_scan.py` 并把新表写进
      `ars.py :: ARS_BLEND_ALPHA` 的注释与整改报告。
    """
    assert ARS_BLEND_ALPHA == 0.9, (
        f"α 被改为 {ARS_BLEND_ALPHA}。凭感觉调参会破坏单调性；"
        f"改之前必须重跑 tools/_alpha_scan.py 并更新标定表。")


def test_alpha_sanity() -> None:
    assert 0.0 <= ARS_BLEND_ALPHA <= 1.0
    #: 接近 1 = 几乎纯度量；必须 < 1，否则混入项不起作用
    assert ARS_BLEND_ALPHA < 1.0


# ══════════════════════════════════════════════════════════════
# ② 单调性本体：规则断言失败也必须让分数降
# ══════════════════════════════════════════════════════════════
def test_rule_assertion_failure_lowers_ars() -> None:
    """一条用例因**非 rag kind** 的断言失败 → ARS 必须下降。

    ⚠ 这正是 F09 的形态：失败断言 kind 不是 `rag`，
      所以不进四指标。第一版（α=1）时 ΔARS = 0。
    """
    good = _mk_run("rag", "pass", kind="rag")
    bad = _mk_run("rag", "fail", kind="contains")
    g, b = compute_ars(good), compute_ars(bad)
    assert b.total < g.total, (
        f"用例由 pass 变 fail，ARS 却没降（{g.total:.4f} → {b.total:.4f}）"
        f" —— 评分对真实退化无反应")


def test_every_dimension_participates() -> None:
    """六个维度**每一个**都必须对通过率变化有反应。

    第一版只把 `correctness` 混进 `rag` 维（规范原文的形式），
    实测**无效** —— 因为其它五维有同样的问题。
    扫描显示必须**六维统一**才 0 违例。
    """
    for dim in WEIGHTS:
        good = _mk_run(dim, "pass", kind="rag")
        bad = _mk_run(dim, "fail", kind="contains")
        g, b = compute_ars(good), compute_ars(bad)
        assert b.total < g.total, f"{dim} 维对退化无响应"


def test_more_failures_never_raises_ars() -> None:
    """用例越多失败，ARS 必须**单调不增**。

    构造：同一维度 4 条用例，0 / 1 / 2 / 4 条失败。
    """
    from agentguard.models import (ArsScore, CaseResult, RunResult)

    def build(n_fail: int) -> RunResult:
        crs = []
        for i in range(4):
            st = "fail" if i < n_fail else "pass"
            crs.append(CaseResult(
                case_id=f"T-{i}", dimension="functional", title="t",
                status=st,
                assertions=[{"kind": "contains", "name": "c",
                             "status": st, "passed": st == "pass",
                             "counts": True, "reason": ""}],
                deviation_reason="", trace=[], answer="", latency_ms=1,
                started_at="", finished_at=""))
        return RunResult(
            suite="s", run_id="r", mode="deterministic", agent="local",
            started_at="", finished_at="", duration_s=1.0,
            ars=ArsScore(total=0.0, grade="D"), case_results=crs)

    scores = [compute_ars(build(n)).total for n in (0, 1, 2, 4)]
    for a, b in zip(scores, scores[1:]):
        assert b <= a, f"失败数增加时 ARS 反而上升：{scores}"


# ══════════════════════════════════════════════════════════════
# ③ 混合不能把「没出题的维度」当成 0 分
# ══════════════════════════════════════════════════════════════
def test_absent_dimension_does_not_get_credit() -> None:
    """某维度**一条用例都没有**时，混合后的分仍应是 0。

    ⚠ 这是第七轮之前踩过的坑：SUT-B 套件只覆盖 3 个维度，
      缺覆盖维度按 0 计入 → ARS 36.4（D 级）。
      那是**拿测试集的缺口去扣被测对象**，已用
      `ArsScore.coverage_weight` 披露。
      本测试只保证「混合」这一步没有偷偷给它分数。
    """
    run = _mk_run("rag", "pass")
    a = compute_ars(run)
    assert a.rag > 0, "唯一有用例的维度必须有分"
    assert a.tool_use == 0, "没有用例的维度不能因为混合而拿到分"


def test_coverage_weight_still_reported() -> None:
    """覆盖度仍要被披露（混合不改变「我们出了几道题」这个事实）。"""
    run = _mk_run("rag", "pass")
    a = compute_ars(run)
    assert a.coverage_weight < 0.999, "只覆盖一个维度时覆盖度必须 < 1"
    assert "rag" in a.covered_dimensions
    assert "tool_use" not in a.covered_dimensions
