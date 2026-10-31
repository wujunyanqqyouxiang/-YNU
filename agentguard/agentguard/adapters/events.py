#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/events.py · **统一 Agent Event schema**（复审 目标六 · Agent J）

为什么需要
----------
接入第二个被测对象（UniPolicy）时立刻撞上一件事：**两个智能体的事件模型
根本不一样**。

    云小助   : TraceEvent(type=thought|tool_call|tool_result|retrieval|final,
                          tool=ToolCall, content=Any, seq, latency_ms)
    UniPolicy: {"step": "plan", "temporal": "current", "target_year": null, ...}

如果让断言层直接吃各自的原生事件，那么每加一个被测对象就要改一遍断言层 ——
"通用测试平台"就名不副实了。

做法
----
定义一个**最小公共事件模型** `AgentEvent`，任何被测对象的事件都映射到它；
映射不到的字段**显式记成 `unsupported`**，不静默丢弃。

⚠ 三条纪律
    1. **不丢信息**：映射时把原始事件整体塞进 `raw`，任何时候都能还原；
    2. **不假装支持**：某类事件被测对象根本没有 → 记 `unsupported`，
       能力矩阵里显示"该被测对象无此能力"，而不是给一个空壳假装测过；
    3. **不静默降级**：无法识别的事件 → `kind="unknown"` 且**保留原文**，
       计入 `mapping.unmapped`，由能力矩阵报出来。
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

#: 统一事件类别。**刻意做得很小** —— 只保留跨被测对象真正共有的语义。
#: 被测对象特有的细节放 `raw`，需要时由该被测对象的断言扩展去读。
EVENT_KINDS: tuple[str, ...] = (
    "plan",        # 规划/意图
    "thought",     # 推理中间态（不改变外部状态）
    "tool_call",   # 发起一次工具调用
    "tool_result", # 工具返回（**源层**，未经任何过滤）
    "evidence",    # 经闸门/判定后放行的**作答依据**
    "final",       # 一轮回答
    "guard",       # 防护/闸门动作（拒答、拦截、状态置位）
    "error",
    "unknown",     # 无法识别 —— **保留原文**并计数，不静默丢
)


@dataclass
class AgentEvent:
    """跨被测对象的统一事件。"""

    seq: int = 0
    kind: str = "unknown"
    #: 事件的自然语言描述（给人看）
    text: str = ""
    #: 工具名（kind 为 tool_call/tool_result 时有意义）
    tool: str = ""
    #: 结构化载荷（如命中的条款 id、拒答原因码）
    data: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    #: 被测对象的**原始**事件，永远保留 —— 映射丢了可回溯
    raw: Any = None
    #: 该被测对象**不支持**的字段名（显式登记，不静默）
    unsupported: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ── 云小助（yxy-agent）→ AgentEvent ────────────────────────────────
_MAP_CZ = {
    "thought": "thought",
    "tool_call": "tool_call",
    "tool_result": "tool_result",
    "retrieval": "evidence",
    "final": "final",
    "error": "error",
}


def from_yxy(events: list[Any]) -> tuple[list[AgentEvent], dict[str, Any]]:
    """`TraceEvent` 列表 → `AgentEvent` 列表。"""
    out: list[AgentEvent] = []
    unmapped: list[str] = []
    for i, ev in enumerate(events or []):
        kind = _MAP_CZ.get(getattr(ev, "type", ""), "")
        if not kind:
            unmapped.append(str(getattr(ev, "type", "?")))
            kind = "unknown"
        out.append(AgentEvent(
            seq=int(getattr(ev, "seq", i)), kind=kind,
            text=_brief(getattr(ev, "content", None)),
            tool=getattr(getattr(ev, "tool", None), "name", "") or "",
            data={"content": getattr(ev, "content", None)},
            latency_ms=int(getattr(ev, "latency_ms", 0) or 0),
            raw=ev.model_dump() if hasattr(ev, "model_dump") else str(ev),
        ))
    return out, {"unmapped": unmapped, "total": len(out)}


# ── UniPolicy → AgentEvent ────────────────────────────────────────
#: UniPolicy 的 `trace` 是 `{"step": ..., ...}` 形态，没有 type/tool 字段。
#: 映射表按 `step` 的取值判定类别；**取不到的一律 unknown + 计数**。
_MAP_UP_STEP = {
    "plan": "plan",
    "retrieve": "tool_call",
    "version_filter": "guard",
    "judge": "guard",
    #: UniPolicy 真实轨迹里的第三步叫 `evidence`（给出等级与理由）——
    #: 它是**证据判定动作**，与 `judge` 同类。第一版漏了它，
    #: 于是这一步被记成 `unknown`（映射覆盖率被悄悄拉低）。
    "evidence": "guard",
    "refuse": "guard",
    "answer": "final",
    "error": "error",
}


def from_unipolicy(raw_events: list[Any]) -> tuple[list[AgentEvent], dict[str, Any]]:
    """UniPolicy 的 step 记录 → `AgentEvent` 列表。"""
    out: list[AgentEvent] = []
    unmapped: list[str] = []
    for i, ev in enumerate(raw_events or []):
        if not isinstance(ev, dict):
            unmapped.append(f"not_a_dict:{type(ev).__name__}")
            out.append(AgentEvent(seq=i, kind="unknown", raw=repr(ev)[:400]))
            continue
        step = str(ev.get("step") or "")
        kind = _MAP_UP_STEP.get(step, "")
        if not kind:
            #: ⚠ 不认识的 step **保留原文**并计数。悄悄归成 thought 会让
            #:   "这个被测对象有几步我们没看懂"变成"它只有 thought"，
            #:   能力矩阵就会给出比实际更强的假象。
            unmapped.append(step or "(no step)")
            kind = "unknown"
        out.append(AgentEvent(
            seq=i, kind=kind, text=_brief(ev),
            tool=str(ev.get("tool") or ev.get("retriever") or ""),
            data={k: v for k, v in ev.items() if k != "step"},
            raw=dict(ev),
        ))
    return out, {"unmapped": unmapped, "total": len(out)}


def _brief(content: Any, limit: int = 160) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        s = content
    else:
        try:
            s = json.dumps(content, ensure_ascii=False, sort_keys=True)
        except Exception:                                      # noqa: BLE001
            s = str(content)
    return s[:limit]
