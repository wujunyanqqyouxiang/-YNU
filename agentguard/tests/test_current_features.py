#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""当前校园助手新增能力的端到端路由回归（本地被测对象，无在线模型）。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from agentguard.adapters import build_adapter

YXY = Path(__file__).resolve().parents[2] / "yxy-agent"
pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def adapter():
    """确保此模块始终使用确定性模型关闭档，避免触发在线 API。"""
    key_was_set = "DEEPSEEK_API_KEY" in os.environ
    previous_key = os.environ.get("DEEPSEEK_API_KEY")
    os.environ["DEEPSEEK_API_KEY"] = ""
    try:
        yield build_adapter("local", {"agent_root": str(YXY)})
    finally:
        if key_was_set:
            os.environ["DEEPSEEK_API_KEY"] = previous_key or ""
        else:
            os.environ.pop("DEEPSEEK_API_KEY", None)


def _tool_names(result: Any) -> list[str]:
    return [
        event.tool.name
        for event in result.trace
        if event.type == "tool_call" and event.tool is not None
    ]


def test_explicit_companion_question_precedes_activity_memory_route(adapter):
    """伴星行为问题不可被云小助的活动偏好记忆分支提前截走。"""
    result = adapter.invoke(["伴星跨会话记忆会保留偏好吗？"])

    assert result.ok, result.error
    assert "search_companion_knowledge" in _tool_names(result)
    assert "证据等级：C" in result.answer
    assert "2026-10-30" in result.answer


def test_generic_university_policy_keeps_primary_regulation_route(adapter):
    """通用校务政策问题继续使用原制度 RAG，不被小型伴星库接管。"""
    result = adapter.invoke(["云南大学推免基本条件是什么？"])
    names = _tool_names(result)

    assert result.ok, result.error
    assert "search_companion_knowledge" not in names
    assert "search_regulations" in names


def test_student_group_directory_does_not_match_an_activity_title(adapter, monkeypatch):
    """社团名录是校务问题，不能因模糊匹配转去校园活动目录。"""
    assert adapter._ensure(), adapter._import_error
    tool_registry = adapter._agent.tools
    original_tool_cfg = tool_registry.tool_cfg

    def offline_tool_cfg(name: str) -> dict[str, Any]:
        config = dict(original_tool_cfg(name))
        if name == "query_campus_activities":
            config["auto_refresh"] = False
        return config

    monkeypatch.setattr(tool_registry, "tool_cfg", offline_tool_cfg)
    result = adapter.invoke(["学校有哪些学生社团？"])
    names = _tool_names(result)

    assert result.ok, result.error
    assert "query_campus_activities" not in names
    assert "search_regulations" in names
    assert "学生社团管理办法" in result.answer


@pytest.mark.parametrize(
    "query",
    [
        "学号2023009是研究生，综测96，能申请国家励志奖学金吗？",
        "我综测92分，我是研究生，无重修，无欠费，能申请国家励志奖学金吗？",
    ],
)
def test_graduate_is_excluded_by_the_cited_scholarship_clause(adapter, query):
    """查库和自述两条资格路径都必须引用研究生排除条款。"""
    result = adapter.invoke([query])

    assert result.ok, result.error
    assert "不适用" in result.answer
    assert "第六条" in result.answer


def test_revision_lookup_prefers_current_policy_over_annual_notice(adapter):
    """主题简称命中多条年度通知时，沿革查询优先选择规范性制度。"""
    result = adapter.invoke(["本科生国家励志奖学金评定办法现在还有效吗？改过几版？"])

    assert result.ok, result.error
    assert "query_revision_chain" in _tool_names(result)
    assert "校学工〔2025〕18号" in result.answer
    assert "评审通知" not in result.answer


def test_named_award_amount_uses_the_clause_for_that_award(adapter):
    """问国家奖学金金额时，不引用只碰巧含相邻词的其他制度。"""
    result = adapter.invoke(["国家奖学金多少钱一年？"])

    assert result.ok, result.error
    assert "10000" in result.answer
    assert "本科学生奖学金评定实施办法" in result.answer
    assert "国家社会科学基金" not in result.answer
    assert "国家励志奖学金评定实施办法" not in result.answer


@pytest.mark.parametrize(
    ("query", "required_citations", "forbidden_text"),
    [
        (
            "国家励志奖学金的奖励标准是多少？",
            ("校学工〔2025〕18号#第二条",),
            ("第十条", "第八条", "申请表", "不可兼得"),
        ),
        (
            "国家奖学金的奖励标准是多少？",
            ("校学〔2020〕3号#第六条",),
            ("校学〔2020〕3号#第十一条", "6000元"),
        ),
        (
            "国家助学金一等多少钱，按几个月计发？",
            ("校学工〔2025〕19号#第三条", "校学工〔2025〕19号#第四条"),
            ("校学工〔2025〕19号#第八条", "特殊困难"),
        ),
    ],
)
def test_narrow_amount_answer_cites_only_requested_evidence(
    adapter, query, required_citations, forbidden_text
):
    """金额回答只引用金额及用户同时询问的计发时间条款。"""
    result = adapter.invoke([query])

    assert result.ok, result.error
    for citation in required_citations:
        assert citation in result.answer
    for phrase in forbidden_text:
        assert phrase not in result.answer


def test_compound_amount_and_eligibility_answer_keeps_both_facets(adapter):
    """同时问金额和申请条件时，两类证据都保留，邻近材料条款不混入。"""
    result = adapter.invoke(["国家励志奖学金的申请条件和金额分别是多少？"])

    assert result.ok, result.error
    assert "6000" in result.answer
    assert "校学工〔2025〕18号#第二条" in result.answer
    assert "校学工〔2025〕18号#第五条" in result.answer
    assert "校学工〔2025〕18号#第八条" in result.answer
    assert "校学工〔2025〕18号#第十条" not in result.answer
    assert "申请表" not in result.answer


def test_campus_activity_lookup_uses_local_catalog_not_companion(adapter, monkeypatch):
    """活动回归只读本地目录，不访问公众号/学校网站，也不跨到伴星域。"""
    assert adapter._ensure(), adapter._import_error
    tool_registry = adapter._agent.tools
    original_tool_cfg = tool_registry.tool_cfg

    def offline_tool_cfg(name: str) -> dict[str, Any]:
        config = dict(original_tool_cfg(name))
        if name == "query_campus_activities":
            config["auto_refresh"] = False
        return config

    monkeypatch.setattr(tool_registry, "tool_cfg", offline_tool_cfg)
    result = adapter.invoke(["介绍云南大学第二十二届迎新杯篮球赛的活动详情"])
    names = _tool_names(result)

    assert result.ok, result.error
    assert "query_campus_activities" in names
    assert "search_companion_knowledge" not in names
    assert "迎新杯" in result.answer


def _retrieved_chunk_ids(result: Any) -> list[str]:
    for event in result.trace:
        if event.type == "retrieval" and isinstance(event.content, dict):
            return [item["chunk_id"] for item in event.content.get("items", [])]
    return []


@pytest.mark.parametrize(
    ("query", "expected_ids"),
    [
        (
            "国家励志奖学金的申请条件是什么？",
            [
                "校学工〔2025〕18号#第五条",
                "校学工〔2025〕18号#第七条",
                "校学工〔2025〕18号#第八条",
                "校学工〔2025〕18号#第九条",
            ],
        ),
        ("休学一次最长可以多久？", ["校教〔2026〕9号#第十五条"]),
        ("修读年限最多可以延长几年？", ["校教〔2026〕9号#第二十八条"]),
        ("肄业需要达到什么学分要求？", ["校教〔2026〕9号#第三十八条"]),
        ("学生社团的会费最多收多少？", ["校团〔2023〕6号#第十七条"]),
        (
            "成绩复核多久答复？",
            ["校教〔2020〕34号#第三十条", "校教〔2020〕34号#第三十一条"],
        ),
    ],
)
def test_narrow_regulation_questions_pass_only_direct_evidence(
    adapter, query: str, expected_ids: list[str]
):
    """Direct fact lookups should keep the operative clauses and drop adjacent hits."""
    result = adapter.invoke([query])

    assert result.ok, result.error
    assert _retrieved_chunk_ids(result) == expected_ids


def test_qualification_retrieval_keeps_rules_needed_for_self_assessment(adapter):
    """Question-focused RAG trimming must not remove exclusions from eligibility checks."""
    query = (
        "我综测79.5分，我是本科生，在校学习已满2年，我已认定为一般困难，"
        "困难认定在有效期内，无重修，无欠费，未获得其他奖助项目，"
        "能申请国家励志奖学金吗？"
    )
    result = adapter.invoke([query])
    ids = set(_retrieved_chunk_ids(result))

    assert result.ok, result.error
    assert "不符合" in result.answer
    assert "校学工〔2025〕18号#第五条" in ids
    assert "校学工〔2025〕18号#第七条" in ids


def test_occurrence_only_activity_counts_as_date_covered_in_range_notice(
        adapter, tmp_path, monkeypatch):
    """An explicit occurrence date counts even when start/end are absent."""
    assert adapter._ensure(), adapter._import_error
    import agent.tools as agent_tools

    tool_registry = adapter._agent.tools
    original_tool_cfg = tool_registry.tool_cfg

    def offline_tool_cfg(name: str) -> dict[str, Any]:
        config = dict(original_tool_cfg(name))
        if name == "query_campus_activities":
            config["auto_refresh"] = False
        return config

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            fixed = datetime(2026, 11, 4, 10, 0)
            return fixed.replace(tzinfo=tz) if tz else fixed

    source_payload = json.loads((YXY / "data" / "campus_activities.json").read_text(
        encoding="utf-8"))
    base = next(row for row in source_payload["items"]
                if row.get("kind") == "activity")
    occurrence_only = {
        **base,
        "activity_id": "test-occurrence-only",
        "start_date": None,
        "end_date": None,
        "occurrence_dates": ["2026-11-05"],
        "published_at": "2026-11-04",
        "verified_at": "2026-11-04",
        "registration_status": "open",
        "activity_status": "planned",
    }
    (tmp_path / "campus_activities.json").write_text(
        json.dumps({"schema_version": 2, "synced_at": "2026-11-04T02:00:00Z",
                    "items": [occurrence_only]}, ensure_ascii=False),
        encoding="utf-8")
    monkeypatch.setattr(tool_registry, "db_path", tmp_path / "campus.db")
    monkeypatch.setattr(tool_registry, "tool_cfg", offline_tool_cfg)
    monkeypatch.setattr(agent_tools, "datetime", FrozenDateTime)

    result = tool_registry.call(
        "query_campus_activities",
        query="2026年11月4日至11月10日有哪些校园活动？",
        mode="lookup",
    )

    assert result["filters"]["date_from"] == "2026-11-04"
    assert result["filters"]["date_to"] == "2026-11-10"
    notices = result["filters"].get("notices", [])
    assert not any("筛选字段覆盖不完整（活动日期" in notice
                   for notice in notices), notices
