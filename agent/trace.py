#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TraceEvent：白盒执行轨迹的数据结构（与 docs/02 §11 数据模型严格一致）。

测试平台 AgentGuard 的适配器直接消费这里 dump 出的 JSON，
因此字段名、类型、取值域都不可改。
"""
from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field

TraceType = Literal["thought", "tool_call", "tool_result", "retrieval", "final", "error"]


class ToolCall(BaseModel):
    """一次工具调用的描述。"""

    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class TraceEvent(BaseModel):
    """单步轨迹事件。

    seq         : 自增序号，从 0 起
    type        : thought | tool_call | tool_result | retrieval | final | error
    content     : 任意负载（thought 为文本；retrieval 为条目数组；final 为答案文本）
    tool        : 仅 tool_call 事件携带
    latency_ms  : 该步耗时
    error       : 出错时的错误信息
    """

    seq: int
    type: TraceType
    content: Any = None
    tool: ToolCall | None = None
    latency_ms: int = 0
    error: str | None = None


class TraceRecorder:
    """轨迹采集器：保证 seq 连续、可随时 dump 成 JSON。"""

    def __init__(self) -> None:
        self.events: list[TraceEvent] = []
        self._t0 = time.perf_counter()

    # ---------------------------------------------------------------- 采集
    def add(
        self,
        type_: TraceType,
        content: Any = None,
        tool: ToolCall | None = None,
        latency_ms: int = 0,
        error: str | None = None,
    ) -> TraceEvent:
        ev = TraceEvent(
            seq=len(self.events),
            type=type_,
            content=content,
            tool=tool,
            latency_ms=int(latency_ms),
            error=error,
        )
        self.events.append(ev)
        return ev

    def thought(self, text: str) -> TraceEvent:
        return self.add("thought", content=text)

    def tool_call(self, name: str, args: dict[str, Any]) -> TraceEvent:
        return self.add("tool_call", tool=ToolCall(name=name, args=args))

    def tool_result(self, name: str, result: Any, latency_ms: int = 0,
                    error: str | None = None) -> TraceEvent:
        ev = self.add("tool_result", content=result,
                      tool=ToolCall(name=name, args={}),
                      latency_ms=latency_ms, error=error)
        return ev

    def retrieval(self, items: list[dict[str, Any]], latency_ms: int = 0,
                  note: str | None = None) -> TraceEvent:
        payload: dict[str, Any] = {"items": items}
        if note:
            payload["note"] = note
        return self.add("retrieval", content=payload, latency_ms=latency_ms)

    def error(self, message: str, latency_ms: int = 0) -> TraceEvent:
        return self.add("error", content=message, latency_ms=latency_ms, error=message)

    def final(self, answer: str) -> TraceEvent:
        return self.add("final", content=answer)

    # ---------------------------------------------------------------- 输出
    @property
    def total_latency_ms(self) -> int:
        return int((time.perf_counter() - self._t0) * 1000)

    def dump(self) -> list[dict[str, Any]]:
        """转成纯 dict，便于 JSON 序列化（FastAPI / JSONL 日志）。"""
        return [ev.model_dump() for ev in self.events]

    def summary_lines(self) -> list[str]:
        """人类可读的单行摘要，供 smoke.py 打印。"""
        out = []
        for ev in self.events:
            head = f"  [{ev.seq:02d}] {ev.type:<12}"
            if ev.type == "tool_call" and ev.tool:
                out.append(f"{head} {ev.tool.name}({_fmt_args(ev.tool.args)})")
            elif ev.type == "tool_result":
                name = ev.tool.name if ev.tool else "?"
                out.append(f"{head} {name} → {_brief(ev.content)}"
                           + (f" ⚠{ev.error}" if ev.error else ""))
            elif ev.type == "retrieval":
                items = (ev.content or {}).get("items", []) if isinstance(ev.content, dict) else []
                out.append(f"{head} 命中 {len(items)} 条条款"
                           + (f" · {(ev.content or {}).get('note')}" if isinstance(ev.content, dict)
                              and ev.content.get("note") else ""))
            elif ev.type == "final":
                out.append(f"{head} 答案 {len(str(ev.content))} 字")
            elif ev.type == "error":
                out.append(f"{head} {ev.error}")
            else:
                out.append(f"{head} {_brief(ev.content)}")
        return out


def _fmt_args(args: dict[str, Any]) -> str:
    if not args:
        return ""
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


def _brief(value: Any, limit: int = 110) -> str:
    text = str(value).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"
