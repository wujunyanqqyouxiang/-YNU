#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""α 扫描（用**真实** compute_ars 的维度分，不用自己拼的公式）。

第一版在 `calibrate_rag_alpha.py` 里自己按 WEIGHTS 合成总分，
漏掉了「维度分本身随变异变化」这件事 → 算出 +5.99 的假 ΔARS。
真相是 `compute_ars` 给出的 ΔARS = **0.0000**，那才是真缺陷。
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult          # noqa: E402
from agentguard.scoring.ars import WEIGHTS, compute_ars   # noqa: E402
from agentguard.batch import MUT_PREFIX                    # noqa: E402


def dim_correctness(run: RunResult) -> dict[str, float]:
    by: dict[str, list[bool]] = collections.defaultdict(list)
    for c in run.case_results:
        by[c.dimension].append(c.status == "pass")
    return {k: (100.0 * sum(v) / len(v) if v else 0.0) for k, v in by.items()}


def blended_total(run: RunResult, alpha: float) -> float:
    ars = compute_ars(run)
    corr = dim_correctness(run)
    total = 0.0
    for k, w in WEIGHTS.items():
        metric = float(getattr(ars, k) or 0.0)
        c = corr.get(k, 0.0)
        total += w * (alpha * metric + (1 - alpha) * c)
    return total


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    runs: dict[str, RunResult] = {}
    for f in sorted((ROOT / "runs").glob(f"{MUT_PREFIX}*.json")):
        key = f.stem[len(MUT_PREFIX):]
        if key.startswith("F"):
            runs[key] = RunResult.model_validate(
                json.loads(f.read_text(encoding="utf-8")))
    h = RunResult.model_validate(
        json.loads((ROOT / "runs" / f"{MUT_PREFIX}healthy.json").read_text("utf-8")))
    ah = compute_ars(h)

    hb = {c.case_id: c.status for c in h.case_results}
    print("健康档：ARS %.4f" % ah.total)
    print("  维度分 vs 用例通过率：")
    corr = dim_correctness(h)
    for k in WEIGHTS:
        print(f"    {k:<12} metric={float(getattr(ah,k)):6.2f}  "
              f"correctness={corr.get(k,0.0):6.2f}")

    print(f"\n{'α':<6} {'健康ARS':<10} {'降幅pp':<9} {'违例':<6} 违例故障")
    for alpha in (1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.6, 0.5,
                  0.4, 0.3, 0.2, 0.1, 0.0):
        base = blended_total(h, alpha)
        viol = []
        for fid, r in sorted(runs.items()):
            rb = {c.case_id: c.status for c in r.case_results}
            nf = sum(1 for cid, st in hb.items()
                     if st == "pass" and rb.get(cid) not in (None, "pass"))
            if nf <= 0:
                continue
            if blended_total(r, alpha) - base >= 0:
                viol.append(fid)
        print(f"{alpha:<6.2f} {base:<10.4f} {ah.total - base:<+9.4f} "
              f"{len(viol):<6} {','.join(viol) if viol else '—'}")

    out = {"alpha_scan": "six_dim_blend",
           "healthy_ars": ah.total,
           "healthy_dim_correctness": corr,
           "note": "ΔARS 用**真实 compute_ars** 的维度分合成，"
                   "不是自己按 WEIGHTS 重算"}
    #: ⚠ 不要把批次名写死在这里。换批次的��要改代码，
    #: 是「把上一版证据混进交付包」最常见的根由。
    #: 用 `--out` 显式指定；不给才退回旧的 v9 路径（并提示）。
    out_name = None
    if "--out" in sys.argv:
        out_name = sys.argv[sys.argv.index("--out") + 1]
    if not out_name:
        out_name = "v9-alpha-scan.json"
        print(f"⚠ 未指定 --out，沿用旧默认 {out_name}；"
              f"换批次请显式传 --out runs/<批次>-alpha-scan.json")
    (ROOT / "runs" / out_name).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
