#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_diag_case.py · 打印某条用例的完整现场（输入 / 回答 / 逐条断言）。

用法：
    python tools/_diag_case.py v7-llm TC-EDGE-026
    python tools/_diag_case.py v7-llm            # 打印该 run 全部非通过用例

存在的理由：断言为什么会挂，只有把「输入、被测对象的回答、每条断言的判定
与理由」摆在一起才判得清。「数据字段对 ≠ 答案对」——错误可以出在数据层 /
路由层 / 结论层，只看 status 永远分不出来。

只读，不写任何文件。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]


def dump(c: dict, *, answer_chars: int = 1500) -> None:
    print("=" * 76)
    print(f"{c.get('case_id')}  [{c.get('status')}]  "
          f"{c.get('dimension')} / {c.get('severity')}")
    print(f"标题：{c.get('title')}")
    if c.get("deviation_step") is not None:
        print(f"跑偏定位：step {c.get('deviation_step')} "
              f"｜ {c.get('deviation_reason')}")
    print(f"\n-- 输入（{len(c.get('turns') or [])} 轮）")
    for i, t in enumerate(c.get("turns") or [], 1):
        print(f"  [{i}] {t}")
    ans = c.get("answer") or ""
    print(f"\n-- 回答（{len(ans)} 字，截前 {answer_chars}）")
    print(ans[:answer_chars])
    print("\n-- 断言")
    for a in c.get("assertions") or []:
        st = a.get("status")
        head = {k: a.get(k) for k in
                ("kind", "type", "name", "target", "expect", "reason", "detail")
                if a.get(k) is not None}
        print(f"  [{st}] {json.dumps(head, ensure_ascii=False)[:600]}")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    run = sys.argv[1]
    want = sys.argv[2] if len(sys.argv) > 2 else ""
    p = ROOT / "runs" / f"{run}.json"
    if not p.is_file():
        print(f"✗ 找不到 {p}")
        return 2
    doc = json.loads(p.read_text(encoding="utf-8"))
    n = 0
    for c in doc.get("case_results") or []:
        if want:
            if c.get("case_id") != want:
                continue
        elif c.get("status") == "pass":
            continue
        dump(c)
        n += 1
    print(f"\n共打印 {n} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
