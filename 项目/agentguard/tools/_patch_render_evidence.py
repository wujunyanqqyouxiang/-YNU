#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 render_json 的证据剥离从「删键」改成「留空值」。

理由：下游（HTML 模板、regen_reports、第三方读 runs/*.json）用 `c.answer`
取值，删键会让它们 KeyError；留空值语义一致且体积几乎不变。
全程 read_bytes/write_bytes，避免吃掉 CRLF。
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "agentguard" / "report" / "render.py"
d = P.read_bytes()

OLD = (
    "            if not keep:\r\n"
    "                c.pop(\"trace\", None)\r\n"
    "                c.pop(\"answer\", None)\r\n"
    "                c.pop(\"turns\", None)\r\n"
).encode()
NEW = (
    "            if not keep:\r\n"
    "                # 留空值而非删键：下游（HTML 模板 / regen / 读 JSON 的人）\r\n"
    "                # 一律按 `c.answer` 取值，删键会让他们 KeyError。\r\n"
    "                c[\"trace\"] = []\r\n"
    "                c[\"answer\"] = \"\"\r\n"
    "                c[\"turns\"] = []\r\n"
).encode()

assert d.count(OLD) == 1, f"old 命中 {d.count(OLD)} 次"
P.write_bytes(d.replace(OLD, NEW))
print("patched render.py")
