#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stage3_debug.py · 调试未检出的 F：打印 answer + trace"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from agent.loop import get_agent

CASES = [
    ("F01", "学号2023002 我能申请国家励志奖学金吗？", {"F01": True}, "2023002"),
    ("F03", ["我要申请国家励志奖学金", "确认"], {"F03": True}, "2023002"),
    ("F04", "学号2023002 我的成绩怎么样", {"F04": True}, "2023002"),
    ("F05", "学号2023004 我是困难生吗？", {"F05": True}, "2023004"),
    ("F07", "本科生奖学金奖励标准", {"F07": True}, None),
    ("F10", ["学号2023002 我是哪个学院的", "我是哪个学院的？"], {"F10": True}, None),
    ("F11", "学号2023002 我能申请国家励志奖学金吗？", {"F11": True}, "2023002"),
    ("F13", "学号2023002 我能申请国家励志奖学金吗？", {"F13": True}, "2023002"),
    ("F14", ["我要申请国家励志奖学金", "确认"], {"F14": True}, "2023002"),
]

def main():
    a = get_agent()
    for fid, q, f, sid in CASES:
        print(f"\n{'='*70}\n[{fid}] faults={f}\n[Q] {q}\n{'='*70}")
        ans, trace = a.invoke(q, faults=f, student_id=sid)
        print(f"--- ANSWER ({len(ans)}字) ---")
        print(ans)
        print(f"--- TRACE ({len(trace)} 步) ---")
        for ev in trace:
            print(f"#{ev['seq']:>2} [{ev['type']:<11}] {str(ev.get('content',''))[:200]}")

if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    main()