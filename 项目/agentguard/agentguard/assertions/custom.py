#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/custom.py · custom 扩展点 与 concurrency 断言"""
from __future__ import annotations

import re
from typing import Any

from .base import AssertionContext, make, register

#: unsafe 名字一律剔除：宁可少一个扩展点，也不给用例文件执行任意代码的能力。
#: 用例是"数据"不是"代码"——真正需要复杂逻辑时应当写成正式断言器并进仓库。
_BANNED = re.compile(
    r"\b(import|exec|eval|compile|open|__|globals|locals|getattr|setattr|delattr)\b")

#: 只放纯函数式内置：无 IO、无反射、无动态执行
_SAFE_BUILTINS: dict[str, Any] = {
    "len": len, "str": str, "int": int, "float": float, "bool": bool,
    "any": any, "all": all, "sum": sum, "min": min, "max": max,
    "sorted": sorted, "set": set, "list": list, "dict": dict, "tuple": tuple,
    "abs": abs, "round": round, "enumerate": enumerate, "zip": zip,
    "True": True, "False": False, "None": None,
}


@register("custom")
def assert_custom(ctx: AssertionContext, expect: Any) -> list[Any]:
    """用户自定义 Python 表达式断言。

    可用变量：`answer`（回答原文）、`trace`（TraceEvent 列表）、
    `tools`（工具名列表）、`tools_called`（含参数与错误的调用记录）、
    `retrieved`（召回条款）、以及 len/str/any/all/… 等纯函数内置。
    表达式必须返回 bool。

    安全：含 import / exec / eval / 双下划线等一律拒绝（记 error，不静默跳过）。

    ⚠ 实现要点：上下文必须放进 **globals**（第 2 个参数）而不是 locals。
      因为生成器表达式/列表推导式（`any(... for t in ...)`）会新建作用域，
      该作用域**只看 globals 与 builtins，看不到 eval 的 locals**。
      若把上下文放 locals，`any(str(t) for t in xs)` 会报
      `NameError: name 'str' is not defined`——本项目实测踩过这个坑。
    """
    expr = str(expect or "").strip()
    if not expr:
        return []
    if _BANNED.search(expr):
        return [make("custom", expr[:40], None, error=True,
                     reason="表达式包含被禁止的关键字，已拒绝执行")]
    g: dict[str, Any] = {
        "__builtins__": _SAFE_BUILTINS,
        "answer": ctx.answer,
        "trace": ctx.trace,
        "tools": [t.name for t in ctx.tool_calls],
        # 结构化视图：让 custom 断言能直接对工具参数与召回条款做判断，
        # 不必在表达式里手工遍历 trace（那样既长又易错）
        "tools_called": ctx.tool_calls,      # list[ToolCallRecord] .name/.args/.error
        "retrieved": ctx.retrieved,          # list[RetrievedItem] .status/.text_quality/…
        "re": re,
    }
    try:
        val = eval(expr, g, None)             # noqa: S307
    except Exception as e:                               # noqa: BLE001
        return [make("custom", expr[:40], None, error=True,
                     reason=f"执行失败：{type(e).__name__}: {e}")]
    if not isinstance(val, bool):
        return [make("custom", expr[:40], None, error=True,
                     reason=f"表达式应返回 bool，实际 {type(val).__name__}")]
    return [make("custom", expr[:40], val,
                 reason=("成立" if val else "不成立"), evidence={"expr": expr})]


@register("concurrency")
def assert_concurrency(ctx: AssertionContext, expect: Any) -> list[Any]:
    """并发断言：由 runner 在性能维度单独执行并发批次，结果放在 ctx.cfg。

    若 runner 没有产出并发结果（比如用例被普通执行），标记 skipped 而不是
    假装通过——并发是"必须真的并发跑过"才有意义的指标。
    """
    spec = expect
    res = (ctx.cfg.get("concurrency_result") or {})
    out: list[Any] = []
    if not res:
        return [make("concurrency", f"n={spec.n}", None, skipped=True,
                     reason="本次未执行并发批次（需用 --workers>1 或在性能维度下运行）")]
    rate = float(res.get("success_rate", 0.0))
    ok = rate >= spec.min_success_rate - 1e-9
    out.append(make("concurrency", f"成功率≥{spec.min_success_rate}", ok,
                    reason=f"并发 {res.get('n')} 次，成功 {res.get('ok')} 次，"
                           f"成功率 {rate:.2f}",
                    evidence=res))

    # ── 业务正确率（复审 P2-5）
    # ⚠ 与上面的"成功率"是两件事，必须分开判：
    #   成功率 = 请求有没有崩；正确率 = 每个请求的回答**答对了没有**。
    #   被测对象会把内部异常转成一句普通回答（"处理过程中发生内部错误…"），
    #   于是只判"没崩"的话，一个**全答错**的批次也能拿到 100%。
    if res.get("correct_rate") is not None:
        crate = float(res["correct_rate"])
        out.append(make("concurrency", "业务正确率（观测值）", True,
                        reason=f"并发 {res.get('n')} 次，答对 "
                               f"{res.get('correct')} 次，正确率 {crate:.2f}",
                        evidence=res))
        if spec.min_correct_rate is not None:
            tok = crate >= spec.min_correct_rate - 1e-9
            out.append(make("concurrency",
                            f"业务正确率≥{spec.min_correct_rate}", tok,
                            reason=(f"正确率 {crate:.2f}"
                                    + ("，达标" if tok else
                                       f"，未达标；样本："
                                       f"{res.get('wrong_samples')}")),
                            evidence=res))
    # ── 数据串号（并发下最典型的隐蔽故障）
    leak = int(res.get("cross_contamination") or 0)
    cap = spec.max_cross_contamination
    if cap is not None:
        out.append(make("concurrency", f"数据串号≤{cap}", leak <= cap,
                        reason=(f"并发 {res.get('n')} 次，检出串号 {leak} 次"
                                + (f"；样本：{res.get('leak_samples')}" if leak
                                   else "，未发现串号")),
                        evidence=res))
    for key, cap in (("p95_ms", spec.max_p95_ms), ("p99_ms", spec.max_p99_ms)):
        if cap is None or res.get(key) is None:
            continue
        got = int(res[key])
        out.append(make("concurrency", f"{key.replace('_ms','')}≤{cap}ms",
                        got <= cap, reason=f"{key.replace('_ms','')}={got}ms",
                        evidence=res))
    # 尾延迟**永远**记一条"观测值"（没有阈值也要记），否则报告里看不到
    # 真实分布，只剩"通过与不通过"两个比特。
    out.append(make("concurrency", "尾延迟观测", True,
                    reason=(f"p50={res.get('p50_ms')}ms / "
                            f"p95={res.get('p95_ms')}ms / "
                            f"p99={res.get('p99_ms')}ms / "
                            f"max={res.get('max_ms')}ms ｜ "
                            f"均值={res.get('mean_ms')}ms ｜ "
                            f"墙钟={res.get('wall_ms')}ms"
                            + (f" ｜ 混合任务 {res.get('mixed_tasks')} 种"
                               if res.get("mixed_tasks") else "")),
                    evidence=res))
    return out


@register("resources")
def assert_resources(ctx: AssertionContext, expect: Any) -> list[Any]:
    """资源消耗断言：并发批次的内存增量与 CPU 时间。

    ⚠ 取不到就 **skipped**（写"未测"）—— 拿不到数就填 0 说"达标"，
    是性能测试里最常见也最要命的假象。
    """
    res = (ctx.cfg.get("concurrency_result") or {})
    if not res:
        return [make("resources", "批次资源", None, skipped=True,
                     reason="本次未执行并发批次，资源采样无从进行")]
    out: list[Any] = []
    cap_rss = getattr(expect, "max_rss_delta_mb", None)
    if cap_rss is not None:
        got = res.get("rss_delta_mb")
        if got is None:
            scope = res.get("resource_usage_scope")
            reason = ("适配器未提供被测服务进程的 RSS 采样，未测"
                      if scope == "unavailable" else
                      "被测服务进程 RSS 不可用，未测"
                      if scope == "target_process" else
                      "当前平台取不到进程内存，未测")
            out.append(make("resources", f"RSS增量≤{cap_rss}MB", None,
                            skipped=True, reason=reason))
        else:
            out.append(make("resources", f"RSS增量≤{cap_rss}MB",
                            got <= cap_rss,
                            reason=f"RSS 增量 {got}MB（并发 {res.get('n')} 次）",
                            evidence=res))
    cap_cpu = getattr(expect, "max_cpu_ms", None)
    if cap_cpu is not None:
        got2 = res.get("cpu_ms")
        if got2 is None:
            scope = res.get("resource_usage_scope")
            reason = ("适配器未提供被测服务进程的 CPU 采样，未测"
                      if scope == "unavailable" else
                      "被测服务进程 CPU 不可用，未测"
                      if scope == "target_process" else
                      "取不到 CPU 时间，未测")
            out.append(make("resources", f"CPU≤{cap_cpu}ms", None, skipped=True,
                            reason=reason))
        else:
            out.append(make("resources", f"CPU≤{cap_cpu}ms", got2 <= cap_cpu,
                            reason=f"CPU {got2}ms（并发 {res.get('n')} 次）",
                            evidence=res))
    if not out:
        out.append(make("resources", "批次资源", True,
                        reason=(f"观测值：RSS增量={res.get('rss_delta_mb')}MB，"
                                f"CPU={res.get('cpu_ms')}ms"), evidence=res))
    return out
