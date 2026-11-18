#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""并发判据负对照探针（2026-10-05 硬核复审 P1）。

复审实测表：把下面这些**错误答案**喂进真实检查器，全部被判
`correct=True, verified=True`：

    金额     「奖励是1元。」
    2023002  「结论：符合。」
    2023002  「结论：不符合。」      ← 与上一行相反，但都通过
    2023005  「结论：符合。」
    2023005  「结论：不符合。」      ← 同上
    图书馆   「开放时间: 无法确定。」

本探针逐条复现，要求修复后**全部判为不正确**；同时用**实跑得到的真实回答**
做正对照，要求仍判为正确（防止"修完把正确的也拒了"）。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.cases.loader import load_suite          # noqa: E402
from agentguard.runner import Runner, _normalize_mix    # noqa: E402

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if not cond:
        FAIL += 1
    print(f"  [{'OK  ' if cond else 'FAIL'}] {name}"
          + (f"  —— {detail}" if detail else ""))


def make_runner() -> Runner:
    return Runner(SimpleNamespace(name="stub", timed_invoke=None))


def verdict(runner: Runner, case, task: dict, answer: str) -> dict:
    res = SimpleNamespace(answer=answer, error=None, trace=[], latency_ms=1,
                          meta={"trace_supported": True})
    return runner._concurrent_answer_ok(case, list(task["session"]), res,
                                        task=task)


def main() -> int:
    print("=" * 74)
    print("并发判据负对照探针")
    print("=" * 74)
    suite = load_suite("campus_assistant")
    runner = make_runner()

    cases = {c.id: c for c in suite if c.id in ("TC-PERF-006", "TC-PERF-007")}
    check("加载到 PERF-006 / PERF-007", len(cases) == 2, str(sorted(cases)))

    # 复审实测的错误答案（原样复现）
    NEG = {
        "qa_award_amount": "奖励是1元。",
        "sid_2023002": "结论：不符合。",      # 与真实结论相反
        "sid_2023005": "结论：符合。",        # 与真实结论相反
        "qa_library_hours": "开放时间: 无法确定。",
    }
    # 正对照：实跑真实回答（tools/_probe_concurrency_truth.py 取得）
    POS = {
        "qa_award_amount": "**结论：国家励志奖学金的奖励标准为每生每年 6000 元。**",
        "sid_2023002": "结论：**符合**",
        "sid_2023005": "结论：**不符合**",
        "qa_library_hours": ("共查到 2 处校园场所：\n"
                             "- **图书馆（新城校区馆）**｜周一至周日 7:30—22:30"),
    }

    for cid in ("TC-PERF-006", "TC-PERF-007"):
        case = cases[cid]
        mix = _normalize_mix(case.expect.concurrency.task_mix)
        print(f"\n[{cid}]  task_mix={len(mix)} 路")
        for t in mix:
            label = t.get("label") or "?"
            task = dict(t)
            task["asserted"] = True
            # ── 负对照：错误答案必须被拒
            if label in NEG:
                v = verdict(runner, case, task, NEG[label])
                check(f"  负对照 {label}：错误答案被判**不正确**",
                      (not v["correct"]) and v.get("verified", True),
                      f"correct={v['correct']} reason={v.get('reason','')[:90]}")
            # ── 正对照：真实回答必须仍通过
            if label in POS:
                v = verdict(runner, case, task, POS[label])
                check(f"  正对照 {label}：真实回答仍判**正确**",
                      v["correct"] and v.get("verified", True),
                      f"correct={v['correct']} reason={v.get('reason','')[:90]}")

    # ── 关键互斥性：两路身份的结论方向必须互斥 ──────────────────
    print("\n[互斥性] 同一份答案不能同时满足两路身份")
    case = cases["TC-PERF-007"]
    mix = {t.get("label"): dict(t) for t in
           _normalize_mix(case.expect.concurrency.task_mix)}
    for ans in ("结论：**符合**", "结论：**不符合**"):
        r2 = verdict(runner, case, mix["sid_2023002"], ans)
        r5 = verdict(runner, case, mix["sid_2023005"], ans)
        check(f"  「{ans}」不得同时被 2023002 与 2023005 接受",
              not (r2["correct"] and r5["correct"]),
              f"2023002={r2['correct']} 2023005={r5['correct']}")

    print("\n" + "-" * 74)
    print(f"结论：{'全部通过' if FAIL == 0 else f'{FAIL} 项失败'}")
    print("-" * 74)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
