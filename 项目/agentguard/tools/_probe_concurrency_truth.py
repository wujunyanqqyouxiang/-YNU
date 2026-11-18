#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""取并发用例里各任务的**真实回答**，作为唯一预期结论的依据。

⚠ 不照抄 YAML 注释里的说法（注释可能过期）；以实跑为准。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT.parent / "yxy-agent"
sys.path.insert(0, str(AGENT))
sys.path.insert(0, str(ROOT))

from agentguard.adapters.local_agent import LocalAgentAdapter  # noqa: E402

TASKS = [
    ("qa_award_amount", None, ["国家励志奖学金的奖励标准是多少？"]),
    ("sid_2023002", "2023002", ["我能申请国家励志奖学金吗？"]),
    ("sid_2023005", "2023005", ["我能申请国家励志奖学金吗？"]),
    ("lib_hours", None, ["图书馆开放时间是几点？"]),
]


def main() -> int:
    ad = LocalAgentAdapter({})
    w = getattr(ad, "warmup", None)
    if callable(w):
        w()
    for label, sid, sess in TASKS:
        r = ad.timed_invoke(sess, faults=None, student_id=sid)
        print("=" * 70)
        print(f"[{label}] student_id={sid}")
        print(f"  session: {sess}")
        print(f"  error  : {r.error}")
        print(f"  answer : {r.answer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
