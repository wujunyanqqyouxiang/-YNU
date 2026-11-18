#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_patch_readme_ars.py · 把 README 里过期的 ARS 权威值同步到 v3

要改的两处
----------
① §1.2 的"两个 ARS"对照表：原值 `93.68 / 93.51` 是 **W1.5 批次**（200 条）。
   本轮 v3（209 条）：LLM+Judge 档 **96.75**、确定性档 **100.00**。
② §修复验证 的"修复前 → 修复后"：原 `68.86 → 93.68（+24.82）`。
   现修复后权威值 **96.75**；⚠ 但**对照档是 200 条、本轮 209 条**，
   Δ 不是同口径，必须写明（否则又是一个会被引用的假对比）。

⚠ 全程按字节：`README.md` 行尾是 `\r\r\n`，文本模式读会整份变 LF。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

P = Path(__file__).resolve().parents[1] / "README.md"
raw = P.read_bytes()
NL = b"\r\r\n" if b"\r\r\n" in raw else (b"\r\n" if b"\r\n" in raw else b"\n")


def enc(s: str) -> bytes:
    return s.replace("\n", NL.decode()).encode("utf-8")


PAIRS = [
    # ① 两档对照表
    ("| **ARS 总分** | **93.68（A 级）** ← **权威值** | 93.51（A 级）← **不是**权威值 |",
     "| **ARS 总分** | **96.75（A 级）** ← **权威值（v3）** | 100.00（A 级）← **不是**权威值 |"),
    ("**哪一档是权威值**：★ **全 LLM 模式的 `runs/healthy.json`（93.68 / A 级）**。\n"
     "`runs/healthy-nojudge.json`（93.51）只是**CI 回归基线（可复现档）**，",
     "**哪一档是权威值**：★ **全 LLM 模式的 `runs/v3-healthy.json`（96.75 / A 级）**。\n"
     "`runs/v3-healthy-nojudge.json`（100.00）只是**CI 回归基线（可复现档）**,"),
    # ② 修复验证
    ("| **ARS 总分** | **68.86（D 级）** | **93.68（A 级）** | **+24.82** |",
     "| **ARS 总分** | **68.86（D 级）** | **96.75（A 级）** | **+27.89**（⚠ 非同口径，见下） |"),
]

text = raw
for old, new in PAIRS:
    o, n = enc(old), enc(new)
    if o not in text:
        print(f"✗ 未找到：{old[:50]}…")
        continue
    text = text.replace(o, n, 1)
    print(f"✓ 替换：{old[:50]}…")

# 在修复验证表后补一条口径警告
ANCHOR = "| 性能表现 | 100.0 | 100.0 | 0 |"
WARN = ("\n\n> ⚠ **上表的 Δ 不是同口径对比**：修复前对照档 `healthy-before` 是\n"
        "> **200 条**用例，本轮是 **209 条**（新增 9 条在旧版上无从通过）。\n"
        "> Δ 只能说明趋势方向；要严格同口径，需用当前用例集重跑一次 before 档\n"
        "> （`tools/rerun_three_modes.py`）。**不要**把 +27.89 当成"
        "「同一套用例修前修后的差」。")
o_a, n_a = enc(ANCHOR), enc(ANCHOR + WARN)
if o_a in text and "上表的 Δ 不是同口径对比" not in text.decode("utf-8"):
    text = text.replace(o_a, n_a, 1)
    print("✓ 追加：Δ 非同口径警告")

if text != raw:
    P.write_bytes(text)
    n_nl = text.count(NL)
    n_bare = text.count(b"\n") - n_nl
    print(f"\n已写回：行尾 {NL!r} {n_nl} 处，其它换行 {n_bare} 处")
else:
    print("无改动")
