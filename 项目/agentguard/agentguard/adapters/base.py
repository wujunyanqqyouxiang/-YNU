#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/base.py · 适配器抽象（M1）

新增一个被测智能体只需实现 `invoke(session, faults) -> AdapterResult`。

设计要点：
  * **归一化**：被测对象的 trace 是它自己的内部结构（dict / 自定义类 / 缺字段）。
    适配器负责把它归一化成 AgentGuard 的 `TraceEvent`，测试平台上层不关心来源。
  * **故障注入是"透传"而非"实现"**：`faults` 原样交给被测对象。
    AgentGuard 不实现任何注入逻辑——这是硬约束 1。
  * **适配器不吞异常**：驱动失败要冒上来，由 runner 记成 status=error，
    绝不能静默当通过（"验证工具必须先被验证"）。
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..models import TraceEvent


@dataclass
class AdapterResult:
    """适配器返回的原始结果。"""
    answer: str = ""
    trace: list[TraceEvent] = field(default_factory=list)
    latency_ms: int = 0
    # 适配器层面的错误（连不上 / 超时 / 被测对象抛异常）
    error: str | None = None
    # 被测对象回传的额外信息（如 tools_called）
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None


class BaseAdapter(ABC):
    """被测智能体适配器基类。"""

    #: 适配器标识，落盘进 config_snapshot 便于复现
    name: str = "base"
    #: 资源采样必须明确说明采到的是谁：
    #: `runner_process` 表示 SUT 与 AgentGuard 同进程；
    #: `target_process` 表示适配器的 `process_usage()` 采样到了 SUT 进程；
    #: `unavailable` 表示没有服务端资源采样，不能拿客户端读数代替。
    resource_usage_scope: str = "unavailable"

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self.cfg = cfg or {}

    # ── 子类实现 ──────────────────────────────────────────────
    @abstractmethod
    def invoke(self, session: list[str], *,
               faults: dict[str, Any] | None = None,
               student_id: str | None = None) -> AdapterResult:
        """驱动被测智能体一轮（可多轮 session）。

        faults 原样透传给被测对象；本层不解析、不改写。
        """

    # ── 公共能力 ──────────────────────────────────────────────
    def timed_invoke(self, session: list[str], *,
                     faults: dict[str, Any] | None = None,
                     student_id: str | None = None) -> AdapterResult:
        """带计时的 invoke。计时放在适配层而不是判定层，
        这样 local 与 http 的时延口径一致（都含被测对象自身开销）。"""
        t0 = time.perf_counter()
        try:
            res = self.invoke(session, faults=faults, student_id=student_id)
        except Exception as e:                                  # noqa: BLE001
            res = AdapterResult(error=f"{type(e).__name__}: {e}")
        res.latency_ms = int((time.perf_counter() - t0) * 1000)
        return res

    def health(self) -> dict[str, Any]:
        """健康检查。默认实现：能 invoke 就是健康。"""
        return {"adapter": self.name, "ok": True}

    def process_usage(self) -> tuple[int | None, float | None] | None:
        """返回被测服务进程的 (RSS 字节, 累计 CPU 秒)，否则返回 None。

        仅当 `resource_usage_scope == "target_process"` 时由 Runner 调用。
        远程适配器默认没有读取服务端进程指标的权限或接口。
        """
        return None

    def retrieval_manifest(self) -> dict[str, Any]:
        """被测对象**实际进入检索索引**的语料清单。

        契约（AgentGuard 侧定义，被测对象按需实现）::

            {"status": "ok", "rows": [{"relative_path": ...,
                                       "sha256": ...,
                                       "indexed_chunks": ...,
                                       "source_set": ..., "doc_title": ...}]}
            {"status": "unavailable", "reason": "..."}

        ⚠ 默认实现**返回 `unavailable`，绝不返回空清单**。
        这两者在数值上都是"零行"，但含义完全相反：
          · `unavailable` = 这个被测对象没有这个能力（黑盒 / 未实现）；
          · `rows: []`    = 它有这个能力，且确实一份语料都没索引（真·空库）。
        把前者写成后者，等于把"不知道"伪装成"测过了是零"——
        这正是本项目判定纪律里明令禁止的一类错误。
        """
        return {"status": "unavailable",
                "reason": f"{self.name} 适配器未实现 retrieval_manifest()"}

    def runtime_data_manifest(self) -> dict[str, Any]:
        """非检索型运行数据的清单；默认未知，不伪装为空集。

        成功时返回 ``{"status": "ok", "rows": [...]}``。每行只包含逻辑相对名、
        SHA-256、是否存在以及该文件是否可能被测试用例正常写入；不回传文件内容或绝对路径。
        """
        return {"status": "unavailable",
                "reason": f"{self.name} 适配器未实现 runtime_data_manifest()"}

    def describe(self) -> dict[str, Any]:
        return {"adapter": self.name, "cfg": _safe_cfg(self.cfg)}

    def llm_status(self) -> dict[str, Any]:
        """被测对象的大模型是否启用。默认"未知"。见 local_agent 的实现注释。"""
        return {"enabled": None, "note": f"{self.name} 适配器未实现 LLM 探测"}


def _safe_cfg(cfg: dict[str, Any]) -> dict[str, Any]:
    """脱敏：不把 api_key 之类的值写进快照。"""
    bad = ("api_key", "key", "token", "secret", "password")
    return {k: ("***" if any(b in k.lower() for b in bad) else v)
            for k, v in cfg.items()}


# ── trace 归一化 ───────────────────────────────────────────────

_EVENT_TYPES = {"thought", "tool_call", "tool_result", "retrieval", "final", "error"}


def normalize_trace(raw: Any) -> list[TraceEvent]:
    """把被测对象的 trace 归一化成 AgentGuard 的 TraceEvent 列表。

    被测对象的 trace 是 `model_dump()` 后的 list[dict]，其中：
      - `tool` 是 dict（{"name":…, "args":…}）
      - `type` 可能是平台未定义的取值 → 归到 thought，但保留原值在 content 里
    归一化失败的事件**不会静默丢弃**，而是记成 error 事件，便于排查。
    """
    if raw is None:
        return []
    if not isinstance(raw, list):
        return [TraceEvent(seq=0, type="error",
                           error=f"trace 不是 list 而是 {type(raw).__name__}")]

    out: list[TraceEvent] = []
    for i, ev in enumerate(raw):
        try:
            if not isinstance(ev, dict):
                out.append(TraceEvent(seq=i, type="error",
                                      error=f"事件不是 dict：{type(ev).__name__}"))
                continue
            etype = str(ev.get("type") or "thought")
            if etype not in _EVENT_TYPES:
                # 未知类型：保留，但降级为 thought 以免断言层 KeyError
                etype = "thought"
            tool = ev.get("tool")
            tool_obj = None
            if isinstance(tool, dict):
                tool_obj = _make_tool_call(tool)
            elif isinstance(tool, str):
                tool_obj = _make_tool_call({"name": tool})
            out.append(TraceEvent(
                seq=int(ev.get("seq", i)),
                type=etype,                                     # type: ignore[arg-type]
                content=ev.get("content"),
                tool=tool_obj,
                latency_ms=int(ev.get("latency_ms") or 0),
                error=ev.get("error"),
            ))
        except Exception as e:                                  # noqa: BLE001
            out.append(TraceEvent(seq=i, type="error",
                                  error=f"归一化失败：{type(e).__name__}: {e}"))
    return out


def _make_tool_call(d: dict[str, Any]):
    from ..models import ToolCall
    name = d.get("name") or d.get("tool") or ""
    args = d.get("args") if isinstance(d.get("args"), dict) else {}
    return ToolCall(name=str(name), args=args)
