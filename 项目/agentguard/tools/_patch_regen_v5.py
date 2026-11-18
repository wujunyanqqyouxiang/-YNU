#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""regen_reports.py 补 v5 批次，让"权威报告"与"权威快照"始终同版本。"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "tools" / "regen_reports.py"
d = P.read_bytes()

OLD1 = (
    "    (\"runs/v3-healthy-nojudge.json\",  \"v3-healthy-nojudge\",  []),\r\n"
    "]\r\n"
).encode()
NEW1 = (
    "    (\"runs/v3-healthy-nojudge.json\",  \"v3-healthy-nojudge\",  []),\r\n"
    "    # ── v5（2026-09-29 复审 P1-1..P2-6 修复后的权威档）───────────\r\n"
    "    #   `v5-llm-F12` 是 F12 的**同版本**复测（healthy 与 F12 由同一次\r\n"
    "    #   `mutate` 调用产出），Δ −1.08；单靠 v3-mut 那对（确定性档 Δ 0）\r\n"
    "    #   证明不了它可检出 —— 复审 P1-4 要的正是这份同版本证据。\r\n"
    "    (\"runs/v5-healthy.json\",          \"v5-healthy\",          []),\r\n"
    "    (\"runs/v5-healthy-nojudge.json\",  \"v5-healthy-nojudge\",  []),\r\n"
    "    (\"runs/v5-llm-F12.json\",          \"v5-llm-F12\",          [\"--with-mutation\"]),\r\n"
    "]\r\n"
).encode()
assert d.count(OLD1) == 1, f"OLD1 命中 {d.count(OLD1)} 次"
d = d.replace(OLD1, NEW1)

OLD2 = (
    "    (\"v3-\", \"v3-mut-\"),\r\n"
    "]\r\n"
).encode()
NEW2 = (
    "    (\"v3-\", \"v3-mut-\"),\r\n"
    "    (\"v5-\", \"v5-mut-\"),\r\n"
    "]\r\n"
).encode()
assert d.count(OLD2) == 1, f"OLD2 命中 {d.count(OLD2)} 次"
d = d.replace(OLD2, NEW2)

P.write_bytes(d)
print("patched tools/regen_reports.py (2 处)")
