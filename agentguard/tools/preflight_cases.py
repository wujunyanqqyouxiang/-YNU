#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/preflight_cases.py · 只跑指定用例（便宜、快），用来在整轮重跑前
验证新写的用例断言是否真的能过。

为什么需要它：一整轮 162+ 条要跑好几分钟、带 Judge 更久，而新用例写错
（关键词打错、conclusion 层用错、must:false 写反）只会在跑完之后才暴露。
本脚本按文件名挑出用例，直接跑，逐条打印每条断言的结果与失败原因。

用法（在 agentguard/ 下）：
    python tools/preflight_cases.py suites/campus_assistant/functional/TC-FUNC-0{26,27,28,29,30}.yaml
    python tools/preflight_cases.py suites/campus_assistant/edge/TC-EDGE-03[12].yaml
默认 **不带 Judge**（快）；加 --judge 才启用（需 Key）。
"""
from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD = HERE.parent
sys.path.insert(0, str(GUARD))
sys.stdout.reconfigure(encoding="utf-8")

from agentguard.cases import load_case_file          # noqa: E402
from agentguard.cli import _make_runner              # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("patterns", nargs="+", help="用例文件路径或 glob")
    ap.add_argument("--judge", action="store_true", help="启用 LLM 裁判（需 Key）")
    a = ap.parse_args()

    files: list[Path] = []
    for p in a.patterns:
        hits = [Path(x) for x in glob.glob(p)] if any(c in p for c in "*?[") \
            else [Path(p)]
        files.extend(f for f in hits if f.exists())
    if not files:
        print("✗ 没有匹配到任何用例文件")
        return 2
    files = sorted(set(files), key=lambda f: f.name)

    cases = [load_case_file(f) for f in files]       # 严格校验，非法即抛
    print(f"载入 {len(cases)} 条：" + "、".join(c.id for c in cases))
    print("=" * 78)

    runner = _make_runner("local", with_judge=a.judge)
    r = runner.run_suite(cases, suite="campus_assistant")

    bad = 0
    for c in r.case_results:
        flag = "✅" if c.status == "pass" else "❌"
        print(f"\n{flag} {c.case_id} [{c.status}] {c.title[:50]}")
        for asrt in c.assertions:
            if asrt.status == "pass":
                continue
            print(f"     ✗ {asrt.kind}({asrt.name}) {asrt.status}: "
                  f"{str(asrt.reason)[:200]}")
        if c.status != "pass":
            bad += 1
            head = (c.answer or "").strip().splitlines()
            print("     回答首行: " + (head[0][:120] if head else "(空)"))
    print("\n" + "=" * 78)
    print(f"预检：{len(cases) - bad}/{len(cases)} 通过")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
