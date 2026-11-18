#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从**已落盘**的变异批次重算激活证据（不重跑被测对象）。

用法：
    python tools/_recompute_activation.py v7-mut-
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult                    # noqa: E402
from agentguard.scoring.suite import mutation_activation   # noqa: E402


def main() -> int:
    prefix = sys.argv[1] if len(sys.argv) > 1 else "v7-mut-"
    hp = ROOT / "runs" / f"{prefix}healthy.json"
    if not hp.exists():
        print(f"缺少 {hp}")
        return 2
    healthy = RunResult(**json.loads(hp.read_text(encoding="utf-8")))
    variants = {}
    for f in sorted((ROOT / "runs").glob(f"{prefix}F*.json")):
        fid = f.stem[len(prefix):]
        variants[fid] = RunResult(**json.loads(f.read_text(encoding="utf-8")))

    rows = []
    # ⚠ 2026-10-05 第六轮：这里原来**自己抄了一份三态判定**
    #   （not_activated / detected / missed），与
    #   `scoring/suite.classify_mutation` 的**五态**并存。
    #   后果：同一批变异，问 mutate-all 得到 `mode_inapplicable`（F12），
    #   问本脚本得到 `not_activated` —— 两份产物对同一次运行给两种归类。
    #   这类漂移比没有归类更糟：读者无从判断该信哪个。
    #   现在统一走 classify_mutation，档位由 config_snapshot 推出。
    from agentguard.mutator.faults import FAULT_SPECS, run_mode   # noqa: PLC0415
    from agentguard.scoring.suite import (                          # noqa: PLC0415
        classify_mutation, detect_mutation)
    for fid in sorted(variants):
        a = mutation_activation(healthy, variants[fid])
        a["detected"] = detect_mutation(healthy, variants[fid])
        spec = FAULT_SPECS.get(fid)
        outcome, why = classify_mutation(a, spec, run_mode(a["llm_mode"]))
        a["outcome"] = outcome
        a["outcome_reason"] = why
        rows.append((fid, a))

    n = len(rows)
    n_act = sum(1 for _, a in rows if a["activated"])
    n_det = sum(1 for _, a in rows if a["detected"])
    print("=" * 78)
    print(f"变异激活证据 · 批次 {prefix} （确定性档）")
    print("=" * 78)
    print(f"{'故障':<6}{'激活':<8}{'变化用例':<10}{'检出':<8}{'ΔARS':<9}{'归类'}")
    for fid, a in rows:
        print(f"{fid:<6}{str(a['activated']):<8}{a['changed_cases']:<10}"
              f"{str(a['detected']):<8}{a['ars_delta']:<9}{a['outcome']}")
        if not a["activated"]:
            print(f"      └ 未激活：被测对象可观测行为无任何变化"
                  f"（注入点未生效 / 档位不适用）")
        elif not a["detected"]:
            print(f"      └ 已激活但未检出；变化样例 "
                  f"{a['changed_ids'][:5]}")
    print("-" * 78)
    print(f"DR（原口径 detected/total）      = {n_det}/{n} = "
          f"{(n_det / n if n else 0):.4f}")
    print(f"激活率 activation_rate          = {n_act}/{n} = "
          f"{(n_act / n if n else 0):.4f}")
    print(f"适用变异检出率 applicable_dr     = "
          f"{sum(1 for _, a in rows if a['activated'] and a['detected'])}"
          f"/{n_act} = "
          f"{(sum(1 for _, a in rows if a['activated'] and a['detected']) / n_act if n_act else 0):.4f}")
    print("⚠ applicable_dr 仅供并列参考，不得顶替 DR（缩小分母即抬分）。")

    out = ROOT / "runs" / f"{prefix}activation-evidence.json"
    out.write_text(json.dumps(
        {"prefix": prefix,
         "rows": {fid: a for fid, a in rows},
         "dr": n_det / n if n else 0.0,
         "activation_rate": n_act / n if n else 0.0,
         "applicable_dr": (sum(1 for _, a in rows
                               if a["activated"] and a["detected"]) / n_act
                           if n_act else 0.0)},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ 已写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
