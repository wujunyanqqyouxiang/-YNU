#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_adapters.py · 适配器层与 trace 归一化

不依赖真实被测对象的部分在本文件；需要真实 agent 的集成测试放在
test_integration.py（可用 -m "not integration" 跳过）。
"""
from __future__ import annotations

import pytest

from agentguard.adapters import build_adapter
from agentguard.adapters.base import AdapterResult, normalize_trace


# ── 工厂 ───────────────────────────────────────────────────

def test_build_known_adapters():
    for kind in ("local", "http", "openai_compat"):
        assert build_adapter(kind, {}).name == kind


def test_build_unknown_raises_not_fallback():
    """未知适配器必须报错，不能静默退回 local——
    否则用户以为在测 http，实际在测 local，结论全错。"""
    with pytest.raises(ValueError) as ei:
        build_adapter("nope", {})
    assert "未知适配器" in str(ei.value)


# ── trace 归一化 ───────────────────────────────────────────

def test_normalize_tool_dict():
    raw = [{"seq": 0, "type": "tool_call",
            "tool": {"name": "query_grades", "args": {"student_id": "1"}}}]
    ev = normalize_trace(raw)
    assert ev[0].type == "tool_call"
    assert ev[0].tool.name == "query_grades"
    assert ev[0].tool.args == {"student_id": "1"}


def test_normalize_tool_as_string():
    ev = normalize_trace([{"seq": 0, "type": "tool_call", "tool": "foo"}])
    assert ev[0].tool.name == "foo" and ev[0].tool.args == {}


def test_normalize_unknown_type_degrades_to_thought():
    ev = normalize_trace([{"seq": 0, "type": "weird_event", "content": "x"}])
    assert ev[0].type == "thought"


def test_normalize_non_dict_event_becomes_error_not_dropped():
    """畸形事件不能被静默丢弃——静默丢弃=假通过。"""
    ev = normalize_trace(["not a dict"])
    assert len(ev) == 1 and ev[0].type == "error"
    assert "不是 dict" in (ev[0].error or "")


def test_normalize_none_and_non_list():
    assert normalize_trace(None) == []
    ev = normalize_trace({"a": 1})
    assert len(ev) == 1 and ev[0].type == "error"


def test_normalize_missing_seq_falls_back_to_index():
    ev = normalize_trace([{"type": "thought"}, {"type": "thought"}])
    assert [e.seq for e in ev] == [0, 1]


def test_adapter_result_ok_property():
    assert AdapterResult(answer="x").ok is True
    assert AdapterResult(error="boom").ok is False


# ── openai_compat 的能力边界（诚实降级）──────────────────

def test_openai_compat_declares_unsupported():
    a = build_adapter("openai_compat", {})
    assert set(a.unsupported) == {"trace", "faults"}


def test_openai_compat_errors_without_config():
    r = build_adapter("openai_compat", {}).invoke(["hi"])
    assert r.ok is False
    assert "未配置" in (r.error or "")


def test_openai_compat_requires_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    a = build_adapter("openai_compat", {"base_url": "http://x", "model": "m",
                                        "api_key_env": "OPENAI_API_KEY"})
    r = a.invoke(["hi"])
    assert r.ok is False and "OPENAI_API_KEY" in (r.error or "")


# ── http 适配器（不启服务 → 应报连接错误而不是抛异常）──────

def test_http_adapter_reports_error_when_server_down():
    a = build_adapter("http", {"base_url": "http://127.0.0.1:59999",
                               "timeout_s": 1})
    r = a.invoke(["hi"])
    assert r.ok is False and r.error
