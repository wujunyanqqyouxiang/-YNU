# -*- coding: utf-8 -*-
"""单跑 TOOL-005 / TOOL-042，核对幂等断言（首次 vs 重复）。"""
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
         if c.id in ("TC-TOOL-005", "TC-TOOL-042")]
plat = load_platform()
ad = build_adapter("local", adapter_cfg(plat, "local"))
r = Runner(ad, cfg={"assertions": {}})
# 连跑两遍：第一遍验证首次/重复各自正确，第二遍验证**可重复**
for rnd in (1, 2):
    print(f"########## 第 {rnd} 遍 ##########")
    for c in cases:
        res = r.run_case(c)
        print("==", c.id, res.status)
        for a in res.assertions:
            if a.kind == "no_side_effect" or a.status in ("fail", "error"):
                print("  ", a.kind, "|", a.name, "|", a.status, "|",
                      (a.reason or "")[:160])
        print("   ANS:", res.answer[:150].replace("\n", " / "))
    print()
