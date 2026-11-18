#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_check_v3_failures.py · 把一条失败拆成三种互斥的可能

⚠ 2026-09-28 复审 P1-2：旧版这个脚本的结论**不成立**，已重写。

旧版做了什么：
    `_make_runner("local", with_judge=False)` 关掉裁判后连跑 3 次，
    看到 TC-FUNC-030 / TC-MEM-002 / TC-RAG-002 稳定 pass，
    就下了结论"问题在裁判侧，不是被测对象"。

为什么这个结论无效：
  · 关掉裁判后，这些用例**只剩副作用/结构类断言**，judge 断言变成
    skipped。TC-MEM-002 问的是"第二轮解释要与第一轮结论一致" ——
    关掉裁判**根本没人去比这两轮**，连续 pass 什么都证明不了。
  · 而且裁判当时只收到"评分标准 + 最后一轮回答"
    （`judge.py :: _user_prompt`），**没有前一轮回答、没有完整会话**。
    原始失败理由写得很清楚：
    「未给出第一轮结论，无法判断第二轮解释是否与第一轮结论一致」。
    那是**我们没把材料给全**，不是被测对象答错了。
  → 因此那 5 条失败的结论一律改回「**待核实**」，由本工具重新判定。

现在怎么判：三路分离，一路一路排除
----------------------------------
  A. **被测对象波动**：开着被测对象的 LLM 跑 N 次，比回答哈希。
     回答每次都变 → 措辞抖动（RC-ENV-001 类）。
  B. **裁判波动**：把 A 中某一次的**回答冻结**，对同一份材料重复评审 N 次
     （**绕过缓存**，否则命中缓存什么都测不出）。
     同一份输入打出不同分 → 裁判自身不稳（RC-ENV-005 类）。
  C. **代码回归**：摘掉被测对象的 LLM（确定性档）再跑 N 次。

  只有 A 稳、B 稳、C 也稳 pass 时，结论才是「**待核实**」——
  被测对象与裁判各自都稳定，但组合起来才失败。此时**既不能记为产品
  缺陷，也不能记为误报**，必须补齐裁判上下文后重新评审。

用法（**不要**置空 Key，A/B 要的就是 LLM 档）：
    python tools/_check_v3_failures.py TC-FUNC-036 TC-MEM-002
"""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.assertions import build_context               # noqa: E402
from agentguard.cases import render_template                  # noqa: E402
from agentguard.cli import _load_cases, _make_runner          # noqa: E402
from agentguard.judge import Judge                            # noqa: E402

N = 3
TARGETS = ["TC-FUNC-036", "TC-MEM-002", "TC-RAG-002", "TC-FUNC-030",
           "TC-TOOL-005"]


def _sha(s: str) -> str:
    return hashlib.sha1((s or "").encode("utf-8")).hexdigest()[:10]


def _judge_no_cache(cfg: dict) -> Judge:
    """裁判实例，**关掉缓存** —— 否则重复评审直接命中缓存，测不出波动。"""
    c = dict(cfg or {})
    c["cache"] = {"enabled": False}
    return Judge(c)


def main() -> int:
    argv = [a for a in sys.argv[1:] if not a.startswith("-")]
    targets = argv or TARGETS
    cases, _ = _load_cases("campus_assistant")
    by_id = {c.id: c for c in cases}

    # ⚠ 构造顺序不能反：被测对象的 LLM 在 **CampusAgent 构造时** 读
    #   DEEPSEEK_API_KEY（见 yxy-agent/agent/llm.py:31），而适配器是懒加载的。
    #   所以先摘 Key 建确定性档 runner 并 warmup（逼它构造），
    #   再把 Key 放回去建 LLM 档 runner。
    saved = os.environ.get("DEEPSEEK_API_KEY", "")
    os.environ["DEEPSEEK_API_KEY"] = ""
    det_runner = _make_runner("local", with_judge=False)
    det_runner.warmup()
    os.environ["DEEPSEEK_API_KEY"] = saved
    llm_runner = _make_runner("local", with_judge=True)
    llm_runner.warmup()

    print(f"确定性档（摘 Key）被测对象 LLM：{det_runner.adapter.llm_status()}")
    print(f"LLM 档          被测对象 LLM：{llm_runner.adapter.llm_status()}")
    print(f"裁判可用：{getattr(llm_runner.judge, 'available', False)}\n")

    verdicts: dict[str, str] = {}
    for cid in targets:
        case = by_id.get(cid)
        if case is None:
            print(f"✗ 无此用例 {cid}\n")
            continue
        session = [render_template(t, llm_runner.template_ctx)
                   for t in case.session]
        print(f"──────── {cid}（{case.dimension}）────────")

        # ── C. 确定性档：代码层面有没有回归
        det = [det_runner.run_case(case).status for _ in range(N)]
        det_note = "⚠ 不稳定" if len(set(det)) > 1 else ""
        print(f"  C 确定性档（摘 Key）   : {det} {det_note}")

        # ── A. 被测对象波动（LLM 档连跑 N 次，比回答哈希）
        answers: list[str] = []
        traces: list[list] = []
        for _ in range(N):
            r = llm_runner.adapter.timed_invoke(list(session),
                                                student_id=case.student_id)
            answers.append(r.answer or "")
            traces.append(r.trace or [])
        hashes = [_sha(a) for a in answers]
        stable_agent = len(set(hashes)) == 1
        print(f"  A 被测对象回答哈希     : {hashes}"
              f"  {'→ 稳定' if stable_agent else '⚠ 措辞波动'}")

        # ── B. 裁判波动：冻结第一次的回答，重复评审
        spec = getattr(case.expect, "judge", None)
        if spec is None:
            print("  B 裁判                 : 本用例无 judge 断言，不适用")
            verdicts[cid] = "本轮无 judge 断言"
            print()
            continue
        j = _judge_no_cache(getattr(llm_runner.judge, "cfg", {}) or {})
        if not j.available:
            print("  B 裁判                 : 不可用（无 Key），跳过")
            verdicts[cid] = "裁判不可用"
            print()
            continue
        ctx = build_context(
            case_id=cid, answer=answers[0], trace=traces[0], latency_ms=0,
            template_ctx=llm_runner.template_ctx,
            cfg=llm_runner.cfg.get("assertions", {}),
            judge=j, session=list(session))
        scores: list[int] = []
        for _ in range(N):
            out = j.evaluate(ctx, spec)
            ev = (out[0].evidence or {}) if out else {}
            if ev.get("mode") is not None:
                scores.append(int(ev["mode"]))
        stable_judge = len(set(scores)) <= 1
        print(f"  B 冻结回答重复评审     : {scores}"
              f"  {'→ 稳定' if stable_judge else '⚠ 裁判波动'}")

        if not stable_agent:
            v = "被测对象措辞波动（RC-ENV-001 类）"
        elif not stable_judge:
            v = "裁判波动（RC-ENV-005 类）：同一份冻结回答打出不同分"
        elif set(det) == {"pass"}:
            v = ("待核实：被测对象与裁判各自都稳定，但两者组合才失败；"
                 "确定性档稳定 pass 说明不是代码回归。"
                 "补齐裁判上下文后需重新评审 —— "
                 "不得直接记为产品缺陷，也不得记为误报。")
        else:
            v = f"疑似代码回归（确定性档 {det}）"
        verdicts[cid] = v
        print(f"  ⇒ 归因：{v}\n")

    print("════════ 汇总 ════════")
    for cid, v in verdicts.items():
        print(f"  {cid}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
