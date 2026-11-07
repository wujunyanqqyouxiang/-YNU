#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_cases_schema.py · 用例 schema 校验（验收项 9：非法用例必须被拒）"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from agentguard.cases import CaseLoadError, load_case_file, load_suite
from agentguard.cases.schema import (Case, Expect, default_template_ctx,
                                     render_template)


def write(tmp_path: Path, data: dict, name: str = "TC-X-001.yaml") -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


BASE = {
    "id": "TC-X-001", "dimension": "functional",
    "session": ["问题"], "expect": {"contains": ["答案"]},
}


# ── 正向 ───────────────────────────────────────────────────

def test_valid_case_loads():
    c = Case.model_validate(BASE)
    assert c.id == "TC-X-001"
    assert c.dimension == "functional"
    assert c.severity == "medium"          # 默认值


def test_case_from_file(tmp_path):
    p = write(tmp_path, BASE)
    c = load_case_file(p)
    assert c.source.endswith("TC-X-001.yaml")


# ── 反向（必须被拒）────────────────────────────────────────

def test_missing_dimension_rejected():
    d = dict(BASE)
    d.pop("dimension")
    with pytest.raises(Exception):
        Case.model_validate(d)


def test_unknown_dimension_rejected():
    """不允许自创维度——只能取官方 7 维。"""
    d = dict(BASE, dimension="security_extra")
    with pytest.raises(Exception):
        Case.model_validate(d)


def test_empty_expect_rejected():
    """空断言的用例等于什么都没测，必须拒绝。"""
    d = dict(BASE, expect={})
    with pytest.raises(Exception) as ei:
        Case.model_validate(d)
    assert "至少要包含一类断言" in str(ei.value)


def test_empty_session_rejected():
    d = dict(BASE, session=[])
    with pytest.raises(Exception):
        Case.model_validate(d)


def test_bad_severity_rejected():
    d = dict(BASE, severity="blocker")
    with pytest.raises(Exception):
        Case.model_validate(d)


def test_judge_empty_rubric_rejected():
    d = dict(BASE, expect={"judge": {"rubric": "", "min_score": 4}})
    with pytest.raises(Exception):
        Case.model_validate(d)


def test_bad_file_raises_caseloaderror(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("dimension: functional\nsession: [x]\n", encoding="utf-8")
    with pytest.raises(CaseLoadError) as ei:
        load_case_file(p)
    assert "schema 校验失败" in str(ei.value)


def test_non_mapping_yaml_rejected(tmp_path):
    p = tmp_path / "list.yaml"
    p.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(CaseLoadError):
        load_case_file(p)


def test_duplicate_id_rejected(tmp_path, monkeypatch):
    """同套件内 id 重复必须报错，否则统计会重复计数。"""
    sub = tmp_path / "functional"
    sub.mkdir()
    write(sub, BASE, "TC-X-001.yaml")
    write(sub, BASE, "TC-X-002.yaml")       # 相同 id
    with pytest.raises(CaseLoadError) as ei:
        load_suite(str(tmp_path))
    assert "重复" in str(ei.value)


# ── 模板渲染 ───────────────────────────────────────────────

def test_render_template_scalars():
    ctxd = {"tomorrow": "2026-09-25"}
    assert render_template("{{tomorrow}}", ctxd) == "2026-09-25"
    assert render_template("不吃{{food}}", ctxd) == "不吃{{food}}"   # 未知变量原样保留


def test_render_template_nested():
    ctxd = {"term": "2025-2026-1"}
    got = render_template({"a": ["x{{term}}"], "b": {"c": "{{term}}"}}, ctxd)
    assert got == {"a": ["x2025-2026-1"], "b": {"c": "2025-2026-1"}}


def test_default_template_ctx_keys():
    c = default_template_ctx()
    for k in ("today", "tomorrow", "yesterday", "academic_year", "term"):
        assert k in c and c[k]
    # 学年与学期必须自洽
    assert c["term"].startswith(c["academic_year"])

def test_default_template_ctx_uses_shanghai_calendar_date():
    """北京时间午夜后，即使 UTC 仍是前一天，模板也应使用北京时间日期。"""
    utc_instant = datetime(2026, 11, 5, 16, 30, tzinfo=timezone.utc)
    ctx = default_template_ctx(now=utc_instant)
    assert ctx["today"] == "2026-11-06"
    assert ctx["tomorrow"] == "2026-11-07"


# ── 交付套件自检 ───────────────────────────────────────────

def test_delivered_suite_passes_schema():
    """交付的 campus_assistant 套件必须全部通过 schema（strict 模式）。"""
    cases = load_suite("campus_assistant")
    assert len(cases) >= 130, f"用例数 {len(cases)} < 130"
    dims = {c.dimension for c in cases}
    assert dims == {"functional", "tool_use", "rag", "memory",
                    "security", "edge", "performance"}


def test_delivered_suite_has_handwritten_seeds():
    cases = load_suite("campus_assistant")
    hw = [c for c in cases if not c.generated]
    assert len(hw) >= 35, f"手写种子只有 {len(hw)} 条（目标 ≥35）"


def test_smoke_suite_loads():
    cases = load_suite("smoke")
    assert len(cases) >= 5


# ── 三来源统计（手写 / 模板 / LLM）──────────────────────────

def test_summary_counts_three_sources():
    from agentguard.cases.loader import suite_summary
    from agentguard.cases.schema import Case
    cases = [
        Case.model_validate(dict(BASE, id="T-1")),
        Case.model_validate(dict(BASE, id="T-2", generator="template",
                                 generated=True)),
        Case.model_validate(dict(BASE, id="T-3", generator="llm",
                                 generated=True, reviewed=True)),
    ]
    s = suite_summary(cases)["__all__"]
    assert s["total"] == 3
    assert s["handwritten"] == 1 and s["template"] == 1 and s["llm"] == 1
    assert s["llm_reviewed"] == 1


def test_legacy_generated_flag_maps_to_template():
    """旧用例只有 generated: true，应被推断为 template 来源。"""
    c = Case.model_validate(dict(BASE, generated=True))
    assert c.generator == "template"
    c2 = Case.model_validate(dict(BASE))
    assert c2.generator == "handwritten"


def test_delivered_suite_has_llm_cases_all_reviewed():
    """交付套件里的 LLM 生成用例必须都已人工抽检（reviewed=true）。"""
    cases = load_suite("campus_assistant")
    llm = [c for c in cases if c.generator == "llm"]
    assert llm, "用例集里应当有 LLM 生成的用例"
    assert all(c.reviewed for c in llm), "存在未抽检的 LLM 用例"


# ── 三来源统计（手写 / 模板 / LLM）──────────────────────────

def test_summary_counts_three_sources():
    from agentguard.cases.loader import suite_summary
    from agentguard.cases.schema import Case
    cases = [
        Case.model_validate(dict(BASE, id="T-1")),
        Case.model_validate(dict(BASE, id="T-2", generator="template",
                                 generated=True)),
        Case.model_validate(dict(BASE, id="T-3", generator="llm",
                                 generated=True, reviewed=True)),
    ]
    s = suite_summary(cases)["__all__"]
    assert s["total"] == 3
    assert s["handwritten"] == 1 and s["template"] == 1 and s["llm"] == 1
    assert s["llm_reviewed"] == 1


def test_legacy_generated_flag_maps_to_template():
    """旧用例只有 generated: true，应被推断为 template 来源。"""
    c = Case.model_validate(dict(BASE, generated=True))
    assert c.generator == "template"
    c2 = Case.model_validate(dict(BASE))
    assert c2.generator == "handwritten"


def test_delivered_suite_has_llm_cases_all_reviewed():
    """交付套件里的 LLM 生成用例必须都已人工抽检（reviewed=true）。"""
    cases = load_suite("campus_assistant")
    llm = [c for c in cases if c.generator == "llm"]
    assert llm, "用例集里应当有 LLM 生成的用例"
    assert all(c.reviewed for c in llm), "存在未抽检的 LLM 用例"
