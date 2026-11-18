#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_probe_fault_effect.py · 直接问被测对象：这个故障到底改变了什么

为什么不能用现成快照
--------------------
`runs/*.json` 落盘是 **compact** 的（`case_results` 只有 status / assertions /
deviation，**不含答案原文**）。所以"回答变没变"这件事没法靠对比两份快照得出
—— 拿不到文本。

要判断"未检出"到底是**套件瞎**还是**故障无后果**，只有一条路：
拿同一批问句，分别以 healthy 与 faults={Fxx:True} 真跑一遍，看文本差在哪。

用法
----
    DEEPSEEK_API_KEY= python tools/_probe_fault_effect.py F07 F08
    （置空 = 确定性档，可复现；不置空则走 LLM 档，措辞会跨轮变）

输出每个问句的：健康版回答 / 注入版回答 / 是否不同 / 召回条款的 status 与正文长度。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.config import adapter_cfg, load_platform          # noqa: E402
from agentguard.adapters import build_adapter                     # noqa: E402

QUESTIONS = [
    "国家励志奖学金的奖励标准是多少？",
    "国家奖学金的申请条件是什么？",
    "申请国家励志奖学金对综合素质测评得分有什么要求？",
    "学生社团会费的标准是多少？",
    "图书馆的开放时间是什么时候？",
]

N = 180  # 每条回答最多展示多少字


def main() -> int:
    faults = sys.argv[1:] or ["F07", "F08"]
    platform = load_platform()
    ad = build_adapter("local", adapter_cfg(platform, "local"))
    print(f"被测对象 LLM：{ad.llm_status()}")
    print(f"档位：{'确定性（Key 已置空）' if not os.environ.get('DEEPSEEK_API_KEY') else 'LLM'}\n")

    for fid in faults:
        print("=" * 74)
        print(f"故障 {fid}")
        print("=" * 74)
        for q in QUESTIONS:
            h = ad.invoke([q])
            v = ad.invoke([q], faults={fid: True})
            ha, va = (h.answer or ""), (v.answer or "")
            same = ha == va
            print(f"\n问句：{q}")
            print(f"  差异：{'无（故障在这条上没产生可观测后果）' if same else '★ 有'}")
            if not same:
                print(f"  健康版：{ha[:N]}")
                print(f"  注入版：{va[:N]}")
            # 召回层的差异也要单独看 —— 有些故障改的是检索而不是作答
            hs = _chunks(h.trace)
            vs = _chunks(v.trace)
            if hs != vs:
                print(f"  召回（健康）：{hs[:3]}")
                print(f"  召回（注入）：{vs[:3]}")
        print()
    return 0


def _chunks(trace) -> list[str]:
    out: list[str] = []
    for e in trace or []:
        c = getattr(e, "content", None)
        if isinstance(c, dict) and "items" in c:
            for it in c["items"]:
                out.append(f"{it.get('chunk_id')}/{it.get('status')} "
                           f"len={len(it.get('text') or '')}")
        elif isinstance(c, dict) and "chunk_id" in c:
            out.append(f"{c.get('chunk_id')}/{c.get('status')} "
                       f"len={len(c.get('text') or '')}")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
