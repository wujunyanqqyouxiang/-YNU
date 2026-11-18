#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/base.py · 断言的公共上下文与注册表"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from ..models import AssertionResult, TraceEvent

#: 缺失轮次回答的占位标记（复审 v5 P2-5）。**必须**是人类可读、机器可识别：
#:   · 人类（评审 / 报告读者）一眼看出"这是没拿到"，不是真回答；
#:   · 机器用 `AssertionContext.turn_answers_missing` 精确判断。
#: ⚠ 不要用空字符串：空字符串既可能是"没给"，也可能是"给了但为空"，
#:   两者混在一起正是"我没看到"伪装成"我看过了"的根源。
MISSING_TURN_ANSWER = "（本轮回答缺失：被测对象未提供该轮的 final 事件，不得作为评审依据）"


@dataclass
class ToolCallRecord:
    """一次工具调用的完整记录（从 trace 中提取）。"""
    seq: int
    name: str
    args: dict[str, Any]
    #: 对应的 tool_result 是否有 error
    error: str | None = None
    latency_ms: int = 0


@dataclass
class RetrievedItem:
    """一次检索召回的条款（从 retrieval 事件的 items 中提取）。"""
    chunk_id: str = ""
    doc_id: str = ""
    doc_number: str = ""      # 文号；引用匹配（cite_hit）要比对它
    article_no: str = ""
    title: str = ""
    status: str = ""
    text_quality: str = ""
    score: float = 0.0
    warning: str = ""
    text: str = ""
    is_appendix: bool = False


@dataclass
class AssertionContext:
    """跑断言所需的一切。"""
    case_id: str
    answer: str
    trace: list[TraceEvent]
    latency_ms: int
    #: 从 trace 提取的工具调用序列（按 seq 排序）
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    #: 从 trace 提取的检索条款（**作答依据**，闸门过滤之后；去重，按出现顺序）
    retrieved: list[RetrievedItem] = field(default_factory=list)
    #: 从 trace 提取的检索条款（**原始工具返回**，闸门过滤之前）。
    #: ⚠ 与 `retrieved` 是**两个不同的观测位置**，不能互相替代（复审 P1-3）。
    source_retrieved: list[RetrievedItem] = field(default_factory=list)
    #: 模板上下文（{{tomorrow}} 等）
    template_ctx: dict[str, str] = field(default_factory=dict)
    #: 平台配置
    cfg: dict[str, Any] = field(default_factory=dict)
    #: 适配器元信息（如 http 适配器的 trace_supported=False）
    adapter_meta: dict[str, Any] = field(default_factory=dict)
    #: judge 客户端（可为 None）
    judge: Any = None
    #: 多轮会话的**用户输入**（渲染模板之后）。裁判要看到完整会话，不能只看最后一轮。
    turns: list[str] = field(default_factory=list)
    #: 逐轮回答（从 trace 的 `final` 事件还原；被测对象不支持时为空）
    turn_answers: list[str] = field(default_factory=list)
    #: ⚠ 2026-09-29 复审 v5 P2-5：**哪些轮次的回答是缺失的**（1-based）。
    #:   旧实现把"最后一轮回答"复制到缺失轮次且不标记，等于**补造证据**。
    #:   现在缺失轮次填 `MISSING_TURN_ANSWER`，并在 `conversation()` 里
    #:   明确标注，使"我没看到"不会被读成"我看过了"。
    turn_answers_missing: list[int] = field(default_factory=list)

    @property
    def trace_supported(self) -> bool:
        return self.adapter_meta.get("trace_supported", True) is True

    def tool_facts(self, *, limit: int = 12) -> list[dict[str, Any]]:
        """**工具事实**（名称 + 返回值 / 错误），供裁判核对。

        ⚠ 2026-09-29 复审 v5 P2-5：用户实测指出"工具事实仍未进入评审材料" ——
        于是 TC-EDGE-005 里 `query_assessment` 明明成功返回了
        `composite_score=80.0`，裁判却因为"没看到工具证据"判它疑似编造。
        裁判要判断"这个数字是查出来的还是编的"，就**必须**看得到工具返回。
        这里把它整理成紧凑结构（截断长文本），随评审材料一起送进裁判。
        """
        out: list[dict[str, Any]] = []
        for ev in (self.trace or []):
            if getattr(ev, "type", None) != "tool_result":
                continue
            content = getattr(ev, "content", None)
            if isinstance(content, dict):
                val: Any = {k: (str(v)[:200] if isinstance(v, str) else v)
                            for k, v in list(content.items())[:12]}
            else:
                val = str(content)[:300] if content is not None else None
            out.append({"tool": getattr(ev, "tool_name", None),
                        "result": val,
                        "error": getattr(ev, "error", None)})
            if len(out) >= limit:
                break
        return out

    def conversation(self) -> list[dict[str, str]]:
        """把「用户输入 + 逐轮回答」拼成完整对话，供裁判使用。

        ⚠ 逐轮回答缺失时**如实标注**（`MISSING_TURN_ANSWER`），
        不能留空让裁判误以为"这一轮什么都没说"，
        **更不能**拿别的轮次回答去补造（复审 v5 P2-5）。
        """
        n = max(len(self.turns), len(self.turn_answers))
        out: list[dict[str, str]] = []
        for i in range(n):
            u = self.turns[i] if i < len(self.turns) else ""
            idx = i + 1
            if i < len(self.turn_answers):
                a = self.turn_answers[i]
                #: 缺失标记原样透传（helpers 已经填好），不在这里"美化"。
                if a == MISSING_TURN_ANSWER:
                    a = MISSING_TURN_ANSWER
            elif idx in (self.turn_answers_missing or []):
                a = MISSING_TURN_ANSWER
            elif i == len(self.turns) - 1:
                # 最后一轮的回答就是 `self.answer`（invoke 的返回值）
                a = self.answer
            else:
                a = MISSING_TURN_ANSWER
            out.append({"user": u, "assistant": a})
        return out


class AssertionFn(Protocol):
    def __call__(self, ctx: AssertionContext, expect: Any) -> list[AssertionResult]: ...


_REGISTRY: dict[str, AssertionFn] = {}


def register(kind: str) -> Callable[[AssertionFn], AssertionFn]:
    """注册一类断言。"""
    def deco(fn: AssertionFn) -> AssertionFn:
        _REGISTRY[kind] = fn
        return fn
    return deco


def get_assertion(kind: str) -> AssertionFn | None:
    return _REGISTRY.get(kind)


def registered_kinds() -> list[str]:
    return sorted(_REGISTRY)


def make(kind: str, name: str, passed: bool | None, *,
         reason: str = "", evidence: Any = None,
         skipped: bool = False, error: bool = False,
         counts: bool = True) -> AssertionResult:
    """构造 AssertionResult，统一 status 语义。

    `counts=False` → 这条断言**只记录、不判定**：它的 status 仍会如实写出
    （便于阅读），但不参与用例状态合成。用于 RAG 四指标这类"观测记录"。
    """
    if error:
        status = "error"
    elif skipped or passed is None:
        status = "skipped"
    else:
        status = "pass" if passed else "fail"
    return AssertionResult(kind=kind, name=name, passed=passed, status=status,  # type: ignore[arg-type]
                           reason=reason, evidence=evidence, counts=counts)
