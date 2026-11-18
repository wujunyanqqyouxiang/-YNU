#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_diagnose_undetected.py · 给"未检出"的故障做归因：是套件瞎，还是档位瞎

为什么要分这一层
----------------
「DR = 12/15」里那 3 个未检出，含义**完全不同**，混在一起报告就会误导：

  · **档位瞎**：故障在确定性模板路径上不显现，但 LLM 路径上显现
    （如 F12 —— 实测 LLM 档 Δ −1.98、翻转 4 条）。这不是套件的缺陷，
    换档就能检出，报告要写"该故障仅 LLM 档可观测"。
  · **套件瞎**：两档都测不出来 —— 故障**确实改变了回答**，但断言没抓到。
    这才是测试资产的真缺陷，必须补断言/补用例。

区分办法只有一条：**去看回答到底变没变**。
  · 回答没变 → 故障在这条用例上无后果，不怪套件；
  · 回答变了却仍 PASS → **断言漏了**，这就是要补的地方。

本脚本输出第二类证据：healthy 与 variant 答案不同、但两条状态都是 pass 的用例，
并给出差异片段，供人工判断该补什么断言。
"""
from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"

HEALTHY_NAME = sys.argv[1] if len(sys.argv) > 1 else "v2-healthy-nojudge"
PREFIX = sys.argv[2] if len(sys.argv) > 2 else "v2-"
FAULTS = sys.argv[3:] or ["F07", "F08"]


def _load(name: str) -> dict:
    p = RUNS / f"{name}.json"
    if not p.exists():
        raise SystemExit(f"✗ 缺少 {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _ans(d: dict) -> dict[str, str]:
    """case_id → 答案文本（快照里的字段名可能随版本变，两种都试）。"""
    out: dict[str, str] = {}
    for c in d.get("case_results") or []:
        cid = c.get("case_id")
        a = c.get("answer") or c.get("final_answer") or ""
        out[cid] = a
    return out


def _status(d: dict) -> dict[str, str]:
    return {c.get("case_id"): c.get("status")
            for c in d.get("case_results") or []}


def main() -> int:
    h = _load(HEALTHY_NAME)
    ha, hs = _ans(h), _status(h)
    print(f"健康档：{HEALTHY_NAME} ｜ 通过 {h.get('passed')}/{h.get('total')} ｜ "
          f"ARS {h['ars']['total']:.2f}\n")

    for fid in FAULTS:
        v = _load(f"{PREFIX}{fid}")
        va, vs = _ans(v), _status(v)
        print("=" * 70)
        print(f"{fid} ｜ 变体 通过 {v.get('passed')}/{v.get('total')} ｜ "
              f"ARS {v['ars']['total']:.2f}（Δ {v['ars']['total']-h['ars']['total']:+.2f}）")

        changed_but_pass: list[str] = []
        for cid in sorted(set(ha) & set(va)):
            if ha[cid] == va[cid]:
                continue
            if hs.get(cid) == "pass" and vs.get(cid) == "pass":
                changed_but_pass.append(cid)

        # 也看看"变了且新失败"的（这些是已被抓到的，说明断言起作用了）
        changed_and_fail = [cid for cid in sorted(set(ha) & set(va))
                            if ha[cid] != va[cid] and vs.get(cid) != "pass"
                            and hs.get(cid) == "pass"]

        print(f"  回答发生变化：{sum(1 for c in set(ha)&set(va) if ha[c]!=va[c])} 条")
        print(f"  ├ 变了但**仍 PASS**（断言漏了）：{len(changed_but_pass)} 条")
        print(f"  └ 变了且已判失败（断言抓到）：{len(changed_and_fail)} 条")
        if changed_and_fail:
            print(f"       {changed_and_fail[:10]}")

        for cid in changed_but_pass[:6]:
            print(f"\n  ── {cid} ──")
            a, b = ha[cid], va[cid]
            for line in difflib.unified_diff(
                    a.splitlines(), b.splitlines(),
                    fromfile="healthy", tofile=fid, lineterm="", n=1):
                if line.startswith(("---", "+++", "@@")):
                    continue
                print(f"      {line[:150]}")
        if len(changed_but_pass) > 6:
            print(f"\n  … 另有 {len(changed_but_pass)-6} 条同类（完整清单见上方计数）")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
