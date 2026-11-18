#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_second_sut.py · 第二个被测对象（目标六 Agent J）的守护

核心命题：**AgentGuard 是平台，不是只适配了云小助的脚本。**

要证明它，至少得满足四条：
  ① 第二个智能体能**无头**跑起来（health ok、有回答、有轨迹）；
  ② **同一套**断言层 / 评分 / 报告能直接用，代码里不许加 SUT-B 分支；
  ③ **不支持的能力必须显式拒绝**，不能静默忽略；
  ④ 统一事件映射**不丢信息**，不认识的事件要被计数而不是悄悄归类。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UNIPOLICY = ROOT.parent / "unipolicy"
needs_b = pytest.mark.skipif(
    not (UNIPOLICY / "src" / "unipolicy" / "pipeline.py").is_file(),
    reason="未找到 unipolicy（第二个被测对象），跳过")


def _adapter():
    from agentguard.adapters import build_adapter
    return build_adapter("unipolicy", {"agent_root": str(UNIPOLICY)})


# ── ① 能跑 ──────────────────────────────────────────────────────────
@needs_b
def test_second_sut_loads_and_answers():
    ad = _adapter()
    h = ad.health()
    assert h["ok"] is True, h
    assert int(h.get("kb_chunks") or 0) > 0, "空语料等于什么都没测"
    r = ad.invoke(["研究生国家奖学金的评审办法是什么"])
    assert r.ok, r.error
    assert r.answer.strip(), "回答为空"
    assert r.trace, "没有轨迹 —— 源层/依据层断言会全部落空"
    assert r.meta["evidence_level"], "证据等级没透出来"


@needs_b
def test_corpus_manifest_is_row_per_file_not_a_count():
    """⚠ 第一版读 `stats()["docs"]`（那是个**计数** 10），
    于是 `rows` 变成整数列表，provenance 直接崩。必须真的一行一份。"""
    man = _adapter().retrieval_manifest()
    assert man["status"] == "ok", man
    assert man["rows"], "返回空清单会被读成『真·空库』"
    for row in man["rows"]:
        assert isinstance(row, dict), f"清单行不是字典：{row!r}"
        assert row.get("relative_path"), row
    assert "glob" not in man.get("source", "") or "被测对象" in man["source"], \
        "语料清单必须来自被测对象自报，不是平台 glob"


# ── ② 同一套断言层 ──────────────────────────────────────────────────
def test_second_sut_suite_loads_with_shared_schema():
    """套件用的是**同一个** `Case` 模型 —— 不为 SUT-B 另立一套。"""
    if not (ROOT / "suites" / "unipolicy").is_dir() and (ROOT.parent / ".git").exists():
        pytest.skip("source checkout omits the release-only UniPolicy case suite")
    from agentguard.cases import load_suite
    cases = load_suite("unipolicy")
    assert len(cases) >= 6
    ids = [c.id for c in cases]
    assert len(set(ids)) == len(ids), "SUT-B 套件里有重复用例"
    for c in cases:
        assert c.expect is not None
        assert c.requirement, f"{c.id} 没有需求归属"


@needs_b
def test_rag_metrics_are_actually_computed_on_second_sut():
    """⚠ 真实缺陷：适配器第一版把 `{step:...}` 原样透传，
    `retrieved`/`source_retrieved` 恒空 → `context_recall` 恒 0，
    而报告看上去只是"这个被测对象召回差"。

    **是适配器的形状错了，不是被测对象的检索差** —— 必须钉住。
    """
    ad = _adapter()
    r = ad.invoke(["研究生国家奖学金的评审办法是什么"])
    assert r.meta["source_retrieval_tool"], "适配器必须声明源层工具名"
    from agentguard.assertions.helpers import extract_retrieved, \
        extract_source_retrieved
    got_gate = extract_retrieved(r.trace)
    got_src = extract_source_retrieved(
        r.trace, r.meta["source_retrieval_tool"])
    assert got_gate, "作答依据层为空 —— 条款字典的键名与断言层不对齐"
    assert got_src, "源层为空 —— source_retrieval_tool 没生效"
    assert got_gate[0].doc_id, "条款缺 doc_id"


# ── ③ 不支持的能力必须显式拒绝 ──────────────────────────────────────
@needs_b
def test_fault_injection_is_rejected_not_ignored():
    """⚠ 静默忽略 `faults` 会让"注入后没变化"被误读成"故障没生效" ——
    那正是 F07/F08 当年被判成 `not_activated` 的机制性原因。"""
    r = _adapter().invoke(["测试"], faults={"F01": True})
    assert r.ok is False, "SUT-B 不支持注入，却报成功"
    assert "不支持故障注入" in (r.error or ""), r.error


@needs_b
def test_capability_gaps_are_declared_not_guessed():
    d = _adapter().describe()
    caps = d["capabilities"]
    for k in ("tool_calls", "multi_turn_memory", "side_effect",
              "concurrency", "student_identity", "fault_injection"):
        assert caps.get(k) is False, f"{k} 应声明为不支持，实际 {caps.get(k)!r}"
    assert d["capability_gaps"], "能力缺口清单为空，读者会以为全能"


# ── ④ 统一事件映射 ──────────────────────────────────────────────────
def test_unified_event_mapping_preserves_raw_and_counts_unmapped():
    from agentguard.adapters.events import from_unipolicy, from_yxy
    raw = [{"step": "plan", "temporal": "current"},
           {"step": " Totally未收录的一步", "x": 1},
           {"step": "evidence", "level": "A"}]
    evs, info = from_unipolicy(raw)
    assert len(evs) == 3
    assert evs[0].kind == "plan"
    assert evs[2].kind == "guard", "UniPolicy 的 evidence/judge 属防护动作"
    #: 不认识的一步必须**保留原文并计数**，不能悄悄归成 thought
    unknown = [e for e in evs if e.kind == "unknown"]
    assert len(unknown) == 1
    assert unknown[0].raw == raw[1]
    assert unknown[0].data.get("x") == 1, "未识别事件的字段也要留下"
    assert info["unmapped"], "未识别事件必须计数"

    @pytest.mark.skipif(
        not (ROOT.parent / "yxy-agent" / "agent" / "loop.py").is_file(),
        reason="未找到云小助")
    def _cz():
        pass


def test_event_kinds_are_a_small_shared_vocabulary():
    """事件类别刻意做得很小 —— 大了就不是"统一"，是两个私有词表。"""
    from agentguard.adapters.events import EVENT_KINDS
    assert set(EVENT_KINDS) == {
        "plan", "thought", "tool_call", "tool_result", "evidence",
        "final", "guard", "error", "unknown"}


# ── ⑤ 度量：缺覆盖维度不得让读者误读分数 ────────────────────────────
def test_dimension_coverage_is_reported():
    """SUT-B 当前批次仅覆盖 functional/rag（权重 0.45）。
    当前样例分数为 36.99，覆盖权重只有 0.45；报告必须展示覆盖度——
    不能让读者把未覆盖的维度误读成被测对象不合格。"""
    from agentguard.models import RunResult
    for name in ("runs/sutb-run.json", "runs/contest-20261104-ragfix-healthy.json"):
        p = ROOT / name
        if not p.is_file():
            pytest.skip(f"{name} 还没跑")
        ars = RunResult.model_validate(
            json.loads(p.read_text(encoding="utf-8"))).ars
        assert 0.0 < ars.coverage_weight <= 1.0
        if ars.coverage_weight < 0.999:
            assert ars.covered_dimensions, "覆盖度不足时必须列出覆盖了哪些维度"
            assert ars.coverage_weight < 1.0
