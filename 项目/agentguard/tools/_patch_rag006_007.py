#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_patch_rag006_007.py · 修 TC-RAG-006/007 的**问句**（不是放宽断言）

发现了什么
----------
修「问条件却抢答金额」之后，这两条由 pass 转 fail：
断言是 `contains: [6000]` + `not_contains: [5000]`，
而问句是 **「国家励志奖学金的申请条件是什么？」**。

也就是说：**用例把"问条件却答金额"这个错误行为固化成了期望**。
这正是该缺陷长期没被发现的原因 —— 不是没人测，是测的人认为它该这样。

怎么改才算对
------------
先看用例**原本想测什么**：`not_contains: [5000]` 说明它要防的是
「把研究生标准的 5000 当成本科生标准」—— 典型的张冠李戴。
那正确的问句就该问**金额**，而不是问条件。

所以改的是**问句**，不是断言：
  · TC-RAG-006 → 「国家励志奖学金的奖励标准是多少？」
  · TC-RAG-007 → 「国家励志奖学金每年资助多少钱？」（换一种问法，仍问金额）

两条 `contains: 6000` / `not_contains: 5000` **一字未改** ——
判定标准没有放宽，反而回到了它本来该测的地方。

⚠ 全程按字节：`suites/**/TC-*.yaml` 是 CRLF。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [
    ("suites/campus_assistant/rag/TC-RAG-006.yaml",
     "- 国家励志奖学金的申请条件是什么？",
     "- 国家励志奖学金的奖励标准是多少？"),
    ("suites/campus_assistant/rag/TC-RAG-007.yaml",
     "- 国家励志奖学金的申请条件是什么？",
     "- 国家励志奖学金每年资助多少钱？"),
]


def enc(s: str, nl: bytes) -> bytes:
    return s.replace("\n", nl.decode()).encode("utf-8")


for rel, old, new in PAIRS:
    p = ROOT / rel
    raw = p.read_bytes()
    nl = b"\r\r\n" if b"\r\r\n" in raw else (b"\r\n" if b"\r\n" in raw else b"\n")
    o, n = enc(old, nl), enc(new, nl)
    if o not in raw:
        print(f"✗ 未找到：{rel}")
        continue
    p.write_bytes(raw.replace(o, n, 1))
    print(f"✓ {Path(rel).name}：问句改为「{new[2:]}」")
