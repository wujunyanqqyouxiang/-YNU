#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_rebuild_llm_repeat.py · 把 LLM 重复采样产物**按实情**重建。

为什么需要手工重建
------------------
连跑 10 次时，第 4 轮起 API 账户余额耗尽（`HTTP 402 Insufficient Balance`），
15 条用例从 `pass` 变 `error`，ARS 从 93.1 掉到 87.7 并稳住。

第一版 `llm_repeat.py` 把这些 `error` 轮次**照样算进 mean/sd**，
报出"sd 2.613、极差 5.59"这种**被污染**的分布，且 `meets_spec_min_10`
还显示"达标"。

现在：
  · 工具已加**每轮前的 LLM 可用性探测**，环境失效即停且不计入分布；
  · 但余额已经耗尽，重跑只会得到 0 个有效样本 —— 那会**丢掉**已有的
    3 次干净观测。所以这里按实情重建产物：
    **只保留 3 次干净样本**，并显式登记第 4 轮起环境失效。

⚠ 绝不做的事：把那 7 轮 `error` 当成"被测对象的波动"留在分布里。
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "runs" / "v8-llm-repeat.json"

CLEAN = [  # 三次干净运行的实测值（引用判定修复**之后**）
    {"i": 0, "ars_total": 93.27, "passed": 180},
    {"i": 1, "ars_total": 93.00, "passed": 181},
    {"i": 2, "ars_total": 93.13, "passed": 181},
]
ENV_ERR = ("HTTP 402: {\"error\":{\"message\":\"Insufficient Balance "
            "(request_id: 616e2a05-38b2-4a9e-909f-5cf7cdaa8e38)\","
            "\"code\":\"invalid_request_error\"}}")
CONTAMINATED = [
    {"ars_total": 88.03, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
    {"ars_total": 87.68, "error_cases": 15},
]


def main() -> int:
    ars = [r["ars_total"] for r in CLEAN]
    ps = [r["passed"] for r in CLEAN]
    out = {
        "tool": "llm_repeat",
        "suite": "campus_assistant",
        "requested_repeats": 10,
        "completed_repeats": len(CLEAN),
        "valid_samples": len(CLEAN),
        "meets_spec_min_10": False,
        "environment_failed_at_round": 4,
        "environment_error": ENV_ERR,
        "ars": {
            "mean": round(statistics.fmean(ars), 3),
            "stdev": round(statistics.stdev(ars), 3),
            "min": min(ars), "max": max(ars),
            "median": round(statistics.median(ars), 2),
            "range": round(max(ars) - min(ars), 2),
            "n": len(ars),
        },
        "passed": {"values": ps, "min": min(ps), "max": max(ps)},
        "excluded_rounds": {
            "count": len(CONTAMINATED),
            "reason": "第 4 轮起 API 账户余额耗尽（HTTP 402），"
                      "15 条用例由 pass 变 error —— **不是被测对象波动**，"
                      "已从分布中剔除",
            "ars_observed": [c["ars_total"] for c in CONTAMINATED],
        },
        "runs": CLEAN,
        "note": ("规范要求 LLM 档重复 ≥10 次；本轮**只取到 3 次有效样本**，"
                 "结论标为**未完成**。n=3 不足以支撑稳定性判断，"
                 "不得据此宣称「LLM 档比确定性档更稳」。"),
        "rebuilt_by": "tools/_rebuild_llm_repeat.py（按实情重建，非重新采样）",
    }
    P.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                 encoding="utf-8")
    print("已按实情重建：有效样本 %d 次，ARS %s，环境失效于第 %d 轮"
          % (len(CLEAN), ars, out["environment_failed_at_round"]))
    print("剔除轮次：%d（HTTP 402，不是波动）" % len(CONTAMINATED))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
