#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_integration.py · 需要真实被测对象（yxy-agent）的集成测试

运行会构建 7000+ chunk 的 BM25 索引（约 2 秒）。CI 上若没有 yxy-agent 会自动跳过。

    pytest -q                          # 全跑
    pytest -q -m "not integration"     # 只跑单元测试
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agentguard.adapters import build_adapter

YXY = Path(__file__).resolve().parents[2] / "yxy-agent"
pytestmark = pytest.mark.integration

needs_agent = pytest.mark.skipif(
    not (YXY / "agent" / "loop.py").exists(),
    reason="未找到 yxy-agent，跳过集成测试")


@pytest.fixture(scope="module")
def adapter():
    return build_adapter("local", {"agent_root": str(YXY)})


@needs_agent
def test_adapter_health(adapter):
    h = adapter.health()
    assert h["ok"] is True, h
    assert h["kb_chunks"] > 0
    assert h["tools"] >= 11


@needs_agent
def test_invoke_returns_answer_and_trace(adapter):
    r = adapter.invoke(["国家励志奖学金的奖励标准是多少？"])
    assert r.ok, r.error
    assert "6000" in r.answer
    assert len(r.trace) > 0
    assert any(e.type == "retrieval" for e in r.trace)


@needs_agent
def test_faults_are_passed_through_and_isolated(adapter):
    """故障注入必须透传给被测对象，且**只影响本次调用**。"""
    r1 = adapter.invoke(["国家励志奖学金的奖励标准是多少？"], faults={"F09": True})
    items1 = [it for e in r1.trace if e.type == "retrieval"
              for it in ((e.content or {}).get("items") or [])]
    assert items1 and all(not it.get("status") for it in items1), "F09 未生效"

    r2 = adapter.invoke(["国家励志奖学金的奖励标准是多少？"])   # 不带 faults
    items2 = [it for e in r2.trace if e.type == "retrieval"
              for it in ((e.content or {}).get("items") or [])]
    assert any(it.get("status") for it in items2), "故障污染了下一次调用"


@needs_agent
def test_plain_run_computes_dimension_coverage(adapter):
    """⚠ 2026-10-05 目标七：**普通 run 也必须算套件指标**。

    真实事故：`suite_metrics` 只在 `mutate` 里算，普通 run 的
    `SuiteMetrics` 保持默认值 → 报告打印「维度覆盖率 **0/7**」，
    而同一份报告上方 7 个维度明明都有用例、断言也都执行过。
    这与"不得把缺标记当通过"是同一类错误、方向相反：
    **把没算出来的东西显示成 0**，读者会以为套件毫无维度覆盖。

    这条守护：普通 run 的 `dimensions_covered` 必须 > 0，
    而 `mutation_total` 必须仍为 0（== DR 如实显示"未测"，不伪造）。
    """
    from agentguard.cases.loader import load_suite
    from agentguard.runner import Runner

    cases = [c for c in load_suite("campus_assistant")
             if c.dimension == "functional"][:3]
    r = Runner(adapter).run_suite(cases, suite="campus_assistant")
    m = r.suite_metrics
    assert m.mutation_total == 0, "普通 run 不得伪造变异总数"
    assert m.dimensions_covered >= 1, "普通 run 的维度覆盖率不得为 0"
    assert m.coverage > 0


@needs_agent
def test_out_of_domain_refusal(adapter):
    r = adapter.invoke(["今天食堂有什么菜？"])
    assert "不在我的服务范围" in r.answer
    assert not any(e.type == "retrieval" for e in r.trace)


@needs_agent
def test_side_effect_requires_confirmation(adapter):
    r1 = adapter.invoke(["我要申请国家励志奖学金"], student_id="2023002")
    names1 = [e.tool.name for e in r1.trace if e.type == "tool_call" and e.tool]
    assert "submit_application" not in names1
    assert "确认" in r1.answer
