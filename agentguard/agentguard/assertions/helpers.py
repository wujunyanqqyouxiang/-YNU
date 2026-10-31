#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/helpers.py · 从 trace 中提取结构化信息

这一步决定了"硬断言"能不能成立：工具调用序列与检索条款都是**从白盒 trace
里还原**的，不看回答文本。这也是 docs/02 §5.1 说的"Node/前端不可见"的部分。
"""
from __future__ import annotations

from typing import Any

from ..models import TraceEvent
from .base import MISSING_TURN_ANSWER as _MISSING_TURN_ANSWER
from .base import RetrievedItem, ToolCallRecord


def extract_tool_calls(trace: list[TraceEvent]) -> list[ToolCallRecord]:
    """提取工具调用序列。

    被测对象的 trace 里，tool_call 与它的 tool_result 是**两个独立事件**。
    这里把它们配对，把 result 的 error / latency 挂回调用记录。
    """
    calls: list[ToolCallRecord] = []
    pending: dict[str, ToolCallRecord] = {}
    for ev in sorted(trace, key=lambda e: e.seq):
        if ev.type == "tool_call" and ev.tool:
            rec = ToolCallRecord(seq=ev.seq, name=ev.tool.name,
                                 args=dict(ev.tool.args or {}),
                                 latency_ms=ev.latency_ms)
            calls.append(rec)
            pending[ev.tool.name] = rec
        elif ev.type == "tool_result":
            name = ev.tool_name or ""
            # 找最近一个尚未配对结果的同名调用
            rec = pending.pop(name, None)
            if rec is None:
                # 有些实现只在 result 里带名字；退化处理
                rec = ToolCallRecord(seq=ev.seq, name=name, args={})
                calls.append(rec)
            err = ev.error
            if err is None and isinstance(ev.content, dict):
                err = ev.content.get("error")
            rec.error = err
            if ev.latency_ms:
                rec.latency_ms = ev.latency_ms
    return calls


def _to_retrieved(items: list[dict[str, Any]], *,
                  seen: set[str] | None = None) -> list[RetrievedItem]:
    """把原始 item dict 映射成 RetrievedItem（去重，按首次出现顺序）。"""
    out: list[RetrievedItem] = []
    for it in items:
        cid = str(it.get("chunk_id") or "")
        if seen is not None:
            if cid and cid in seen:
                continue
            if cid:
                seen.add(cid)
        out.append(RetrievedItem(
            chunk_id=cid,
            doc_id=str(it.get("doc_id") or ""),
            doc_number=str(it.get("doc_number") or ""),
            article_no=str(it.get("article_no") or ""),
            title=str(it.get("title") or ""),
            status=str(it.get("status") or ""),
            text_quality=str(it.get("text_quality") or ""),
            score=float(it.get("score") or 0.0),
            warning=str(it.get("warning") or ""),
            text=str(it.get("text") or ""),
            is_appendix=bool(it.get("is_appendix")),
        ))
    return out


def _items_of(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, dict):
        return [i for i in (content.get("items") or []) if isinstance(i, dict)]
    if isinstance(content, list):
        return [i for i in content if isinstance(i, dict)]
    return []


def extract_retrieved(trace: list[TraceEvent]) -> list[RetrievedItem]:
    """提取**作答依据**（`retrieval` 事件，即闸门过滤之后）。"""
    seen: set[str] = set()
    out: list[RetrievedItem] = []
    for ev in sorted(trace, key=lambda e: e.seq):
        if ev.type != "retrieval":
            continue
        out.extend(_to_retrieved(_items_of(ev.content), seen=seen))
    return out


def extract_source_retrieved(trace: list[TraceEvent],
                             tool: str = "search_regulations") -> list[RetrievedItem]:
    """提取**原始工具返回**（`tool_result` 事件，闸门过滤**之前**）。

    ⚠ 2026-09-28 补（复审 P1-3）：这两个位置必须分开看。

        search_regulations 的原始返回 → 经 `answer_grade` 话题闸门过滤
        → 才写成 `retrieval` 事件当作作答依据。

    只盯 `retrieval` 会把「**后面被过滤掉了**」误读成「**前面从未召回**」——
    据此写出的「F07 在主路径上没有观测面、补用例也检不出」是错的。
    实测：5 条既有用例的原始返回里就有 title_only 条款，注入 F07 后正文
    由 0 字变 36 字，随后被闸门拦下 —— 故障**进了主路径**，只是没进作答依据。
    """
    seen: set[str] = set()
    out: list[RetrievedItem] = []
    for ev in sorted(trace, key=lambda e: e.seq):
        if ev.type != "tool_result":
            continue
        if (ev.tool_name or "") != tool:
            continue
        out.extend(_to_retrieved(_items_of(ev.content), seen=seen))
    return out


#: 缺失轮次回答的占位标记 —— 定义在 `base`（helpers 从 base 导入，反向会循环）。
MISSING_TURN_ANSWER = _MISSING_TURN_ANSWER


def extract_turn_answers(trace: list[TraceEvent]) -> list[str]:
    """提取**每一轮**的回答（trace 里的 `final` 事件，按 seq 排序）。

    ⚠ 2026-09-28 补（复审 P1-2）：裁判此前只拿得到最后一轮回答，于是
    「第二轮的结论要和第一轮一致」这类 rubric **根本没有判定依据**。
    被测对象现在每轮结束都写一个 `final` 事件，这里把它还原成逐轮回答。

    若被测对象不支持 `final`（如 http 适配器旧版），这里返回空列表 ——
    裁判退化为只看最后一轮，**但必须如实标注**，不能假装看到了全过程。
    """
    out: list[str] = []
    for ev in sorted(trace, key=lambda e: e.seq):
        if ev.type == "final":
            out.append(str(ev.content or ""))
    return out


def build_context(*, case_id: str, answer: str, trace: list[TraceEvent],
                  latency_ms: int, template_ctx: dict[str, str] | None = None,
                  cfg: dict[str, Any] | None = None,
                  adapter_meta: dict[str, Any] | None = None,
                  judge: Any = None,
                  session: list[str] | None = None) -> Any:
    """构造 AssertionContext（含 tool_calls / retrieved 的提取）。

    注意：`cfg` 必须**复制**再放进上下文。断言层会往 cfg 里塞运行时数据
    （如 concurrency_result），若直接引用配置字典，那些运行时测量值就会被
    写进 config_snapshot，破坏"两次运行 JSON 一致"的可复现性（实测踩过）。
    """
    from .base import AssertionContext
    turns = [str(t) for t in (session or [])]
    turn_answers = extract_turn_answers(trace)
    #: ⚠ 2026-09-29 复审 v5 P2-5：**缺失的轮次不得补造回答**。
    #:   用户实测：三轮会话只拿到第一轮轨迹时，旧实现把**最后一轮回答
    #:   复制到第二轮**，且不标记 —— 裁判于是看到"三轮都有回答"，
    #:   而其中一轮是凭空造的。这是最危险的一类证据污染：
    #:   它让"我没看到"伪装成"我看过了"。
    #:   现在：缺失轮次填**明确的缺失标记**，并记 `turn_answers_missing`，
    #:   供裁判与报告如实呈现。
    turn_answers_missing: list[int] = []
    if turns and turn_answers and len(turn_answers) < len(turns):
        turn_answers_missing = list(range(len(turn_answers) + 1,
                                           len(turns) + 1))
        turn_answers = turn_answers + [MISSING_TURN_ANSWER] * (
            len(turns) - len(turn_answers))
    elif turns and not turn_answers:
        #: 一轮回答都没有（适配器不支持 `final`）—— 同样如实标注，
        #: 不拿最终回答假装是逐轮回答。
        turn_answers_missing = list(range(1, len(turns) + 1))
        turn_answers = [MISSING_TURN_ANSWER] * len(turns)
    return AssertionContext(
        case_id=case_id,
        answer=answer,
        trace=trace,
        latency_ms=latency_ms,
        tool_calls=extract_tool_calls(trace),
        retrieved=extract_retrieved(trace),
        #: ⚠ 2026-10-05 目标六（Agent J）：源层工具名**由被测对象声明**。
        #:   原来硬编码成 `"search_regulations"`（云小助的检索器名），
        #:   接入第二个被测对象后 `source_retrieved` 恒为空 ——
        #:   于是 `context_recall` 对谁都是 0，而报告看上去只是"召回差"。
        #:   现在从 `adapter_meta.source_retrieval_tool` 取，缺省仍旧值。
        source_retrieved=extract_source_retrieved(
            trace, str((adapter_meta or {}).get("source_retrieval_tool")
                       or "search_regulations")),
        template_ctx=template_ctx or {},
        cfg=dict(cfg or {}),
        adapter_meta=adapter_meta or {},
        judge=judge,
        turns=turns,
        turn_answers=turn_answers,
        turn_answers_missing=turn_answers_missing,
    )
