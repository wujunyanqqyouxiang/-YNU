#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_verify_f07_case.py · 验证 TC-RAG-028 能否把 F07 从"未检出"翻成"可检出"

一条新用例必须证明两件事，缺一不可：
  ① 健康版**通过**（否则它只是在制造假失败，FPR 会涨）；
  ② 注入该故障后**失败**（否则它检不出任何东西，等于白写）。

只跑这一条用例，不跑全量 —— 全量 209 条要 6 分钟、mutate 要 12 分钟，
而这条判断只需要两次调用。

用法（确定性档）：
    DEEPSEEK_API_KEY= python tools/_verify_f07_case.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.cli import _load_cases, _make_runner  # noqa: E402

CASE_ID = sys.argv[1] if len(sys.argv) > 1 else "TC-RAG-028"
FAULT = sys.argv[2] if len(sys.argv) > 2 else "F07"


def main() -> int:
    cases, _ = _load_cases("campus_assistant")
    one = [c for c in cases if c.id == CASE_ID]
    if not one:
        print(f"✗ 找不到用例 {CASE_ID}")
        return 2
    runner = _make_runner("local", with_judge=False)
    print(f"档位：{'确定性' if not os.environ.get('DEEPSEEK_API_KEY') else 'LLM'}"
          f" ｜ 被测对象 LLM：{runner.adapter.llm_status()}\n")

    h = runner.run_case(one[0])
    print(f"【健康版】status={h.status}")
    for a in h.assertions:
        print(f"    - {a.name}: {a.status}  {a.reason or ''}")

    v = runner.run_case(one[0], faults={FAULT: True})
    print(f"\n【注入 {FAULT}】status={v.status}")
    for a in v.assertions:
        print(f"    - {a.name}: {a.status}  {a.reason or ''}")

    ok = h.status == "pass" and v.status != "pass"
    print("\n" + "=" * 62)
    print(f"① 健康版通过：{'✅' if h.status == 'pass' else '❌ ' + h.status}")
    print(f"② 注入后失败：{'✅' if v.status != 'pass' else '❌ 仍然 ' + v.status}")
    print(f"⇒ 该用例{'能' if ok else '不能'}检出 {FAULT}")
    if h.status != "pass":
        print("   ⚠ 健康版就没过 —— 这条用例只会制造假阳性，先修断言再谈 DR。")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
