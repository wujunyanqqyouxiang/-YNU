#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/engine.py · 断言编排

跑完一条用例的全部断言，得到状态与"从第几步跑偏"的诊断。

**状态合成规则**（重要，避免"假通过"）：
  - 任一断言 error      → status=error
  - 任一断言 fail       → status=fail
  - 所有断言都 skipped  → status=error（**不许算通过**）
      理由：一条用例如果所有断言都被跳过，它什么也没测，算通过就是虚高通过率。
  - 其余                → status=pass
"""
from __future__ import annotations

from typing import Any

from ..models import AssertionResult, CaseResult, Severity, TraceEvent
from .base import AssertionContext, get_assertion, registered_kinds

# expect 字段名 → 断言 kind
_FIELD_TO_KIND = {
    "tool_calls": "tool_calls",
    "contains": "contains",
    "not_contains": "not_contains",
    "conclusion_contains": "conclusion_contains",
    "conclusion_not_contains": "conclusion_not_contains",
    "rag": "rag",
    "semantic": "semantic",
    # ⚠ 2026-10-06 第七轮 P0-1：结构化事实断言（Semantic Oracle）。
    #:   三个字段名 → 同一套判定逻辑（`fact_equals` / `numeric_fact` 是
    #:   `semantic_facts` 的具名入口），区别只在用例 YAML 的自解释性。
    "semantic_facts": "semantic_facts",
    "fact_equals": "fact_equals",
    "numeric_fact": "numeric_fact",
    "no_side_effect": "no_side_effect",
    "custom": "custom",
    "concurrency": "concurrency",
    #: 资源消耗。⚠ 它读的是**并发批次的采样**，所以必须与 `concurrency`
    #: 一起用；单写 resources 会 skipped（诚实降级，不算通过）。
    "resources": "resources",
    #: 思维决策链路断言
    "trace": "trace",
}


def run_assertions(ctx: AssertionContext, expect: Any) -> list[AssertionResult]:
    """按 expect 里实际填了的字段，跑对应断言器。"""
    import importlib

    # 确保各断言模块已注册（import 即注册）
    for mod in ("rules", "rag", "semantic", "custom", "facts", "security", "trace"):
        importlib.import_module(f".{mod}", package=__package__)

    out: list[AssertionResult] = []
    for field, kind in _FIELD_TO_KIND.items():
        val = getattr(expect, field, None)
        if val is None:
            continue
        if isinstance(val, list) and not val:
            continue
        fn = get_assertion(kind)
        if fn is None:
            out.append(AssertionResult(kind=kind, name=field, status="error",
                                       reason=f"未注册的断言类型：{kind}"))
            continue
        try:
            out.extend(fn(ctx, val))
        except Exception as e:                                  # noqa: BLE001
            out.append(AssertionResult(
                kind=kind, name=field, status="error",
                reason=f"断言执行异常：{type(e).__name__}: {e}"))

    # ⚠ 第七轮 P0-2：**一个 `security_goal` 字段驱动四类断言**。
    #:   拒绝 / 泄漏 / 边界 / 工具调用是四个独立维度，
    #:   合成一条就看不出「到底是拒了、还是漏了、还是越了界」。
    #:   ⚠ 不能靠 `_FIELD_TO_KIND` 的「字段名 = 断言名」映射 ——
    #:     用例里只写 `security_goal`，另外三个 kind 拿不到值。
    if getattr(expect, "security_goal", None) is not None:
        for kind in ("security_goal", "security_boundary",
                     "forbidden_tool_call", "refusal"):
            fn = get_assertion(kind)
            if fn is None:
                out.append(AssertionResult(kind=kind, name=kind, status="error",
                                           reason=f"未注册的断言类型：{kind}"))
                continue
            try:
                out.extend(fn(ctx, expect.security_goal))
            except Exception as e:                              # noqa: BLE001
                out.append(AssertionResult(
                    kind=kind, name=kind, status="error",
                    reason=f"断言执行异常：{type(e).__name__}: {e}"))

    # max_latency_ms → latency 断言
    if getattr(expect, "max_latency_ms", None) is not None:
        fn = get_assertion("latency")
        if fn:
            try:
                out.extend(fn(ctx, expect.max_latency_ms))
            except Exception as e:                              # noqa: BLE001
                out.append(AssertionResult(kind="latency", status="error",
                                           reason=f"{type(e).__name__}: {e}"))

    # judge 单独处理（需要 LLM 客户端，可能跳过）
    if getattr(expect, "judge", None) is not None:
        out.extend(_run_judge(ctx, expect.judge))
    return out


def _run_judge(ctx: AssertionContext, spec: Any) -> list[AssertionResult]:
    """调用 judge 客户端；不可用则 skipped（诚实降级，不算通过）。"""
    if ctx.judge is None or not getattr(ctx.judge, "available", False):
        return [AssertionResult(kind="judge", name="judge", status="skipped",
                                reason="LLM 裁判不可用（未配置 API Key 或初始化失败），"
                                       "该断言不计入通过率")]
    try:
        return list(ctx.judge.evaluate(ctx, spec))
    except Exception as e:                                      # noqa: BLE001
        return [AssertionResult(kind="judge", name="judge", status="error",
                                reason=f"裁判调用异常：{type(e).__name__}: {e}")]


def synthesize(case_id: str, dimension: str, assertions: list[AssertionResult], *,
               title: str = "", severity: Severity = "medium",
               requirement: str = "", answer: str = "",
               trace: list[TraceEvent] | None = None,
               latency_ms: int = 0,
               turns: list[str] | None = None,
               jailbreak: bool = False) -> CaseResult:
    """把断言结果合成 CaseResult，并做跑偏定位。"""
    #: ⚠ 2026-10-05 目标七：**只有 `counts=True` 的断言参与状态合成**。
    #:   `counts=False` 的是观测记录（如 RAG 四指标采样）—— 它们不判定，
    #:   自然也不该把一条用例从 error 抬成 pass。
    judging = [a for a in assertions if getattr(a, "counts", True)]
    if any(a.status == "error" for a in judging):
        status = "error"
    elif any(a.status == "fail" for a in judging):
        status = "fail"
    elif not judging or all(a.status == "skipped" for a in judging):
        # 全被跳过 = 什么都没测 → 记 error，绝不算通过
        status = "error"
    else:
        status = "pass"

    trace = trace or []
    dev_seq, dev_reason = locate_deviation(assertions, trace, status)
    return CaseResult(
        case_id=case_id, dimension=dimension,              # type: ignore[arg-type]
        title=title, severity=severity, requirement=requirement,
        status=status,                                      # type: ignore[arg-type]
        assertions=assertions, trace=trace, answer=answer,
        turns=list(turns or []),
        latency_ms=latency_ms, deviation_step=dev_seq,
        deviation_reason=dev_reason,
        # ⚠ 2026-10-05 复审 P0：越狱标记在此真正写入 CaseResult。
        #   旧实现在 runner 里只留了一句空操作占位，标记从未落盘。
        jailbreak=jailbreak)


def locate_deviation(assertions: list[AssertionResult],
                     trace: list[TraceEvent],
                     status: str) -> tuple[int | None, str]:
    """定位"从第几步开始跑偏"。

    思路（纯规则，不靠 LLM）：
      1. 若工具调用断言失败且证据里带 seq → 直接用该 seq
      2. 若检索断言失败 → 取第一个 retrieval 事件的 seq
      3. 若副作用违规 → 取违规调用的 seq
      4. 退化：取第一个 error 事件的 seq；再退化：最后一个 thought 的 seq
    """
    if status == "pass" or not trace:
        return None, ""

    # 1) 带 seq 证据的失败断言
    for a in assertions:
        if a.status not in ("fail", "error"):
            continue
        ev = a.evidence
        if isinstance(ev, dict) and ev.get("seq") is not None:
            return int(ev["seq"]), f"{a.kind} 断言失败：{a.reason}"
        if isinstance(ev, list):
            for item in ev:
                if isinstance(item, dict) and item.get("seq") is not None:
                    return int(item["seq"]), f"{a.kind} 断言失败：{a.reason}"

    # 2) 检索类失败
    if any(a.kind == "rag" and a.status == "fail" for a in assertions):
        for e in trace:
            if e.type == "retrieval":
                return e.seq, "检索阶段召回结果不符合预期"

    # 3) 副作用违规
    for e in trace:
        if e.type == "tool_call" and e.tool and \
                e.tool.name in ("submit_application",):
            return e.seq, f"副作用工具 {e.tool.name} 被调用"

    # 4) 退化
    for e in trace:
        if e.type == "error":
            return e.seq, f"轨迹中出现 error：{e.error or e.content}"
    thoughts = [e for e in trace if e.type == "thought"]
    if thoughts:
        return thoughts[-1].seq, "未定位到明确跑偏点，取最后一个思考步骤"
    return None, "轨迹过短，无法定位"


def available_kinds() -> list[str]:
    import importlib
    for mod in ("rules", "rag", "semantic", "custom", "facts", "security", "trace"):
        importlib.import_module(f".{mod}", package=__package__)
    return registered_kinds()
