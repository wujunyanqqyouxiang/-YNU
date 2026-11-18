# -*- coding: utf-8 -*-
"""单跑 TC-PERF-006 / 007，核对逐任务判定。"""
import io
import json
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, ".")

from agentguard.adapters import build_adapter  # noqa: E402
from agentguard.cases import load_suite  # noqa: E402
from agentguard.config import adapter_cfg, load_platform  # noqa: E402
from agentguard.runner import Runner  # noqa: E402

cases = [c for c in load_suite("campus_assistant")
         if c.id in ("TC-PERF-006", "TC-PERF-007")]
plat = load_platform()
ad = build_adapter("local", adapter_cfg(plat, "local"))
r = Runner(ad, cfg={"assertions": {}})
for c in cases:
    res = r.run_case(c)
    print("==", c.id, res.status)
    for a in res.assertions:
        if a.kind == "concurrency":
            print("  ", a.name, a.status)
            print("   evidence:", json.dumps(a.evidence, ensure_ascii=False)[:1200])
        elif a.status in ("fail", "error"):
            print("  !", a.kind, a.name, a.status, (a.reason or "")[:200])
    if res.deviation_reason:
        print("deviation", res.deviation_reason[:200])
    print()
