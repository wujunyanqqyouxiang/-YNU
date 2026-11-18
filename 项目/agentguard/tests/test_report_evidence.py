#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_report_evidence.py · 证据留存（复审 P2-6）

背景
----
v3 的 HTML 报告里 209 个「回答原文」块**全是空的**。原因链：

    `render_json(compact=True)` **无条件**剥掉每条用例的
    `answer` / `trace` / `turns`
        → `runs/*.json` 里没有证据
            → `regen_reports.py` 从这份 JSON 重建 HTML
                → 报告里的回答原文 / 轨迹时间线全空

于是失败用例（TC-RAG-002 / TC-FUNC-036 / TC-TOOL-005）的归因
**根本无法核对** —— 报告说了结论，却把支撑结论的东西丢在了半路上。

修法：默认策略 `failed` —— **通过的**用例照旧剥掉控体积，
**失败 / error** 的用例保留完整输入 + 逐轮回答 + 轨迹。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentguard.models import CaseResult, RunResult, TraceEvent          # noqa: E402
from agentguard.report.render import render_json                          # noqa: E402


def _run() -> RunResult:
    def cr(cid: str, status: str) -> CaseResult:
        return CaseResult(
            case_id=cid, dimension="functional", status=status,
            answer=f"{cid} 的回答原文" if status != "pass" else "通过的回答",
            turns=[f"{cid} 的第一轮输入"],
            trace=[TraceEvent(seq=0, type="thought", content="思考过程")],
            assertions=[])
    return RunResult(case_results=[cr("TC-OK", "pass"), cr("TC-BAD", "fail"),
                                   cr("TC-ERR", "error")])


def _cases(policy: str) -> dict[str, dict]:
    data = json.loads(render_json(_run(), evidence_policy=policy))
    return {c["case_id"]: c for c in data["case_results"]}


def test_failed_cases_keep_full_evidence_by_default():
    """默认策略 `failed`：失败 / error 用例保留输入 + 回答 + 轨迹。"""
    got = _cases("failed")
    for cid in ("TC-BAD", "TC-ERR"):
        c = got[cid]
        assert c["turns"] == [f"{cid} 的第一轮输入"], f"{cid} 缺完整输入"
        assert c["answer"] == f"{cid} 的回答原文", f"{cid} 缺回答原文"
        assert c["trace"], f"{cid} 缺工具轨迹"
    assert got["TC-OK"]["answer"] == "", "通过的用例照旧剥掉，控制体积"


def test_policy_none_strips_everything():
    """`none` 是旧行为 —— 明确可选，但报告会失去证据（模板里会如实提示）。"""
    got = _cases("none")
    for cid in ("TC-OK", "TC-BAD", "TC-ERR"):
        assert got[cid]["answer"] == ""
        assert got[cid]["trace"] == []


def test_policy_all_keeps_everything():
    got = _cases("all")
    for cid in ("TC-OK", "TC-BAD", "TC-ERR"):
        assert got[cid]["answer"], f"{cid} 应当保留回答"
        assert got[cid]["trace"], f"{cid} 应当保留轨迹"


def test_evidence_policy_is_recorded_in_the_snapshot():
    """证据策略必须**写进**快照 —— 否则读到一份没有回答原文的 JSON，
    分不清是"策略如此"还是"证据丢了"。"""
    data = json.loads(render_json(_run(), evidence_policy="failed"))
    assert data.get("evidence_policy") == "failed"


def test_compact_false_keeps_everything_regardless_of_policy():
    data = json.loads(render_json(_run(), compact=False, evidence_policy="none"))
    assert all(c["answer"] for c in data["case_results"])
