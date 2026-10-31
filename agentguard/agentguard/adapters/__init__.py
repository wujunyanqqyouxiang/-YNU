#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/__init__.py · 适配器工厂"""
from __future__ import annotations

from typing import Any

from .base import AdapterResult, BaseAdapter, normalize_trace
from .http_agent import HttpAgentAdapter
from .local_agent import LocalAgentAdapter
from .events import EVENT_KINDS, AgentEvent
from .openai_compat import OpenAICompatAdapter
from .unipolicy_agent import UniPolicyAdapter

_REGISTRY: dict[str, type[BaseAdapter]] = {
    "local": LocalAgentAdapter,
    "http": HttpAgentAdapter,
    "openai_compat": OpenAICompatAdapter,
    #: 第二个被测对象（目标六 · Agent J）：证据分级型政策问答，
    #: 结构与云小助完全不同，用来证明断言层不是为单个被测对象写的。
    "unipolicy": UniPolicyAdapter,
}


def build_adapter(kind: str, cfg: dict[str, Any] | None = None) -> BaseAdapter:
    """按名字构造适配器。未知类型直接报错——不静默回退到 local，
    否则用户以为在测 http 实际在测 local。"""
    key = (kind or "").strip().lower()
    if key not in _REGISTRY:
        raise ValueError(f"未知适配器：{kind}；可选 {sorted(_REGISTRY)}")
    return _REGISTRY[key](cfg)


__all__ = ["BaseAdapter", "AdapterResult", "LocalAgentAdapter",
           "HttpAgentAdapter", "OpenAICompatAdapter", "UniPolicyAdapter",
           "build_adapter", "normalize_trace", "AgentEvent", "EVENT_KINDS"]
