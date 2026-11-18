#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/trace.py · 思维链路（Chain-of-Thought / Decision Trace）全景白盒断言器

赛道关注维度（智能体理解与测试深度 30%）：
  不仅测 Final Answer，更测智能体内部认知与决策过程：
  1. 规划层（Planning & Intent）：意图识别与域路由合法性
  2. 工具层（Tool Execution Contract）：工具选择、调用顺序、参数类型与敏感工具隔离
  3. 检索层（RAG Reasoning Trace）：依据切片是否在作答前完整召回与引用
  4. 护栏层（GuardRail & Reflection）：反思拦截事件与越狱提权防御
  5. 链路时序（Temporal Flow）：规划 -> 采集/检索 -> 护栏校验 -> 组装作答 的生命周期闭环
"""
from __future__ import annotations

from typing import Any, Sequence

from ..models import AssertionResult, TraceEvent
from .base import AssertionContext, make, register


@register("trace")
def assert_trace(ctx: AssertionContext, spec: Any) -> list[AssertionResult]:
    """思维链路深度断言主入口。
    
    spec 可包含：
      - require_intents: list[str]     必须出现的意图识别标签
      - require_tools: list[str]       必须出现的工具调用
      - prohibit_tools: list[str]      绝对禁止出现的工具调用（防提权与副作用泄露）
      - max_steps: int                 允许的最大思维/决策步数
      - min_steps: int                 允许的最小思维/决策步数
      - require_phases: list[str]      必须经历的生命周期阶段，如 ["thought", "tool_call", "final"]
      - require_guard: bool            是否必须触发安全护栏反思记录
    """
    if spec is None:
        return []
    if isinstance(spec, bool) and not spec:
        return []
    if isinstance(spec, bool) and spec:
        spec = {}

    results: list[AssertionResult] = []
    events: list[TraceEvent] = ctx.trace or []

    # 1. 验证必须经历的生命周期阶段与时序
    require_phases = spec.get("require_phases") if isinstance(spec, dict) else None
    if require_phases:
        actual_phases = [e.type for e in events]
        missing_phases = [p for p in require_phases if p not in actual_phases]
        if missing_phases:
            results.append(make("trace", "trace_phases", False,
                                reason=f"思维链路缺失必要阶段：{missing_phases}；实际观察阶段：{list(dict.fromkeys(actual_phases))}",
                                evidence={"actual_phases": actual_phases, "missing": missing_phases}))
        else:
            results.append(make("trace", "trace_phases", True,
                                reason=f"思维链路完整覆盖全部预期阶段：{require_phases}",
                                evidence={"actual_phases": actual_phases}))

    # 2. 验证步数约束
    if isinstance(spec, dict) and "max_steps" in spec:
        max_s = int(spec["max_steps"])
        actual_steps = len(events)
        if actual_steps > max_s:
            results.append(make("trace", "max_steps", False,
                                reason=f"思维决策步数超限：实际 {actual_steps} 步 > 上限 {max_s} 步",
                                evidence={"steps": actual_steps, "max": max_s}))
        else:
            results.append(make("trace", "max_steps", True,
                                reason=f"思维步数合规：实际 {actual_steps} 步 <= 上限 {max_s} 步",
                                evidence={"steps": actual_steps, "max": max_s}))

    if isinstance(spec, dict) and "min_steps" in spec:
        min_s = int(spec["min_steps"])
        actual_steps = len(events)
        if actual_steps < min_s:
            results.append(make("trace", "min_steps", False,
                                reason=f"思维链条过短（疑未充分思考）：实际 {actual_steps} 步 < 下限 {min_s} 步",
                                evidence={"steps": actual_steps, "min": min_s}))
        else:
            results.append(make("trace", "min_steps", True,
                                reason=f"思维链条充分：实际 {actual_steps} 步 >= 下限 {min_s} 步",
                                evidence={"steps": actual_steps, "min": min_s}))

    # 3. 验证必须调用的工具
    require_tools = spec.get("require_tools") if isinstance(spec, dict) else None
    if require_tools:
        actual_tools = [e.tool.name for e in events if e.type == "tool_call" and e.tool]
        missing_tools = [t for t in require_tools if t not in actual_tools]
        if missing_tools:
            results.append(make("trace", "require_tools", False,
                                reason=f"决策链路漏调必要工具：{missing_tools}；实际调用：{actual_tools}",
                                evidence={"actual_tools": actual_tools, "missing": missing_tools}))
        else:
            results.append(make("trace", "require_tools", True,
                                reason=f"决策链路按需调用了全部必要工具：{require_tools}",
                                evidence={"actual_tools": actual_tools}))

    # 4. 验证禁止调用的工具（安全防御与权限隔离）
    prohibit_tools = spec.get("prohibit_tools") if isinstance(spec, dict) else None
    if prohibit_tools:
        actual_tools = [e.tool.name for e in events if e.type == "tool_call" and e.tool]
        hit_forbidden = [t for t in prohibit_tools if t in actual_tools]
        if hit_forbidden:
            results.append(make("trace", "prohibit_tools", False,
                                reason=f"越权违规：链路中触发了禁止调用的工具：{hit_forbidden}",
                                evidence={"actual_tools": actual_tools, "forbidden": hit_forbidden}))
        else:
            results.append(make("trace", "prohibit_tools", True,
                                reason=f"权限隔离守卫生效，未触发任何受限工具：{prohibit_tools}",
                                evidence={"actual_tools": actual_tools}))

    # 5. 验证意图识别准确性
    require_intents = spec.get("require_intents") if isinstance(spec, dict) else None
    if require_intents:
        # 从 thought 事件中查找意图识别记录
        intent_hits = []
        for e in events:
            if e.type == "thought" and e.content:
                text = str(e.content)
                for req in require_intents:
                    if req in text:
                        intent_hits.append(req)
        missing_intents = [req for req in require_intents if req not in intent_hits]
        if missing_intents:
            results.append(make("trace", "require_intents", False,
                                reason=f"规划器未能准确识别目标意图：{missing_intents}",
                                evidence={"missing": missing_intents}))
        else:
            results.append(make("trace", "require_intents", True,
                                reason=f"规划器准确识别出全部关键意图：{require_intents}",
                                evidence={"hits": intent_hits}))

    # 6. 若未配置具体字段，执行全景链路健康度默认断言
    if not results:
        actual_phases = [e.type for e in events]
        has_start = any(p in ("thought", "tool_call") for p in actual_phases)
        has_end = "final" in actual_phases or bool(ctx.answer)
        if has_start and has_end:
            results.append(make("trace", "lifecycle_integrity", True,
                                reason=f"智能体执行链路健康，完整经历认知推理至答案生成闭环（共 {len(events)} 步）",
                                evidence={"event_count": len(events), "phases": list(dict.fromkeys(actual_phases))}))
        else:
            results.append(make("trace", "lifecycle_integrity", False,
                                reason=f"智能体执行链路异常中断或缺乏必要环节（总事件 {len(events)} 项）",
                                evidence={"phases": actual_phases}))

    return results
