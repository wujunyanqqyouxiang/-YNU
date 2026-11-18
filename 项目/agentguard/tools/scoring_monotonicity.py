#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/scoring_monotonicity.py · 评分对真实退化的响应（ARS 单调性）。

# 问题（规范 P0-3 点名的现象）

「有害 mutant 导致更多用例 FAIL，但 ARS 几乎不变化」：

    健康：ARS 93.03
    F09：新增若干 FAIL，ARS 仍约 93.03
    F06：增加多个 FAIL，ARS 只降约 0.04

这是评分层的真实缺陷：**分数对"质量真的下降了"没有反应**。
而 DR（缺陷检出率）只回答"抓没抓到"，不回答"抓到了之后分数动没动"。

# 本工具做什么

对每个 mutant 输出：

| 字段 | 含义 |
|---|---|
| `activated` | 该变异是否真的作用到被测对象 |
| `changed_cases` | 用例状态发生变化的条数 |
| `new_failures` | 健康时 pass、变异后不 pass 的条数 |
| `recovered_failures` | 健康时不 pass、变异后 pass 的条数（**反常**） |
| `dimension_deltas` | 六个维度各自的分差 |
| `ars_delta` | 总分差 |
| `monotonic` | 是否满足 `new_failures > 0 → ars_delta < 0` |

# 判定纪律

⚠ **只报告，不自动改权重。** 因为：
  · `ars_delta >= 0` 不一定是评分错了 —— 有时新增失败集中在
    **权重很低**的维度（比如只挂了 1 条安全用例的维度），
    分母没变、总分下降幅度本来就小；
  · 真实缺陷往往是"用例**状态**变了但**分数**没变"，因为该用例
    所在维度的分数是**通过率**而非**逐条加权**。

所以本工具先给出**证据**（哪个维度、哪些用例、分数怎么算的），
修法由数据决定，不在这里预设。

# `recovered_failures > 0` 是必须单独报的信号

「健康时失败、注入后通过」= **变异让答案变好了**，这在语义上几乎总是
另一个缺陷（变异改变了控制流、绕过了某个缺陷分支）。
它会**虚抬**变异批次的分数，让 DR 看起来正常。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult                     # noqa: E402
from agentguard.batch import MUT_PREFIX, mut_healthy_run    # noqa: E402
from agentguard.mutator.faults import FAULT_SPECS, run_mode   # noqa: E402
from agentguard.scoring.suite import (                          # noqa: E402
    classify_mutation, detect_mutation, mutation_activation)

DIMS = ("functional", "tool_use", "rag", "memory", "security", "performance")


def _by_case(run: dict[str, Any]) -> dict[str, str]:
    return {c["case_id"]: c["status"] for c in run.get("case_results") or []}


def _scores(run: dict[str, Any]) -> dict[str, float]:
    ars = run.get("ars") or {}
    out = {d: float(ars.get(d) or 0.0) for d in DIMS}
    out["total"] = float(ars.get("total") or 0.0)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--healthy", default=mut_healthy_run())
    ap.add_argument("--prefix", default=MUT_PREFIX)
    ap.add_argument("--out", default="")
    ap.add_argument("--evidence", default="")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    hp = ROOT / a.healthy if not Path(a.healthy).is_absolute() else Path(a.healthy)
    #: ⚠ `mutation_activation` / `detect_mutation` 收的是 **RunResult 对象**，
    #:   不是 dict。第一版直接传 `json.loads(...)` 的结果 →
    #:   `AttributeError: 'dict' object has no attribute 'case_results'`。
    healthy_obj = RunResult.model_validate(
        json.loads(hp.read_text(encoding="utf-8")))
    healthy = healthy_obj.model_dump()
    hs, hb = _scores(healthy), _by_case(healthy)

    rows: list[dict[str, Any]] = []
    for f in sorted((ROOT / "runs").glob(f"{a.prefix}F*.json")):
        fid = f.stem[len(a.prefix):]
        mut_obj = RunResult.model_validate(
            json.loads(f.read_text(encoding="utf-8")))
        mut = mut_obj.model_dump()
        ms, mb = _scores(mut), _by_case(mut)

        changed = [cid for cid in hb if cid in mb and hb[cid] != mb[cid]]
        new_fail = [cid for cid in changed
                    if hb[cid] == "pass" and mb[cid] != "pass"]
        recovered = [cid for cid in changed
                     if hb[cid] != "pass" and mb[cid] == "pass"]
        dim_delta = {d: round(ms[d] - hs[d], 4) for d in DIMS}
        total_delta = round(ms["total"] - hs["total"], 4)

        act = mutation_activation(healthy_obj, mut_obj)
        det = detect_mutation(healthy_obj, mut_obj)
        spec = FAULT_SPECS.get(fid)
        outcome, why = classify_mutation(act, spec, run_mode(act["llm_mode"]))

        rows.append({
            "fault": fid,
            "label": (spec.label if spec else ""),
            "activated": act.get("activated"),
            "outcome": outcome,
            "outcome_reason": why,
            "detected_by_suite": det,
            "changed_cases": len(changed),
            "new_failures": len(new_fail),
            "new_failure_ids": sorted(new_fail)[:12],
            "recovered_failures": len(recovered),
            "recovered_failure_ids": sorted(recovered)[:12],
            "dimension_deltas": dim_delta,
            "ars_delta": total_delta,
            #: 单调性：新增失败却分数不降（或上升）
            "monotonic_violation": bool(new_fail) and total_delta >= 0,
            #: 反常：变异让用例**从红变绿**
            "recovery_anomaly": bool(recovered),
        })

    viol = [r for r in rows if r["monotonic_violation"]]
    anom = [r for r in rows if r["recovery_anomaly"]]

    out = {
        "tool": "scoring_monotonicity",
        "healthy_run": hp.name,
        "healthy_scores": hs,
        "summary": {
            "n_faults": len(rows),
            "activated": sum(1 for r in rows if r["activated"]),
            "detected": sum(1 for r in rows if r["detected_by_suite"]),
            "monotonic_violations": len(viol),
            "recovery_anomalies": len(anom),
            "verdict": ("monotonic" if not viol else "non_monotonic"),
            "note": "本工具**只报告不修**。`monotonic_violation` 的成因"
                    "可能是「该失败落在低权重维度」或「维度分数按通过率"
                    "而非逐条加权」，需看 dimension_deltas 才能定修法。",
        },
        "rows": rows,
    }
    outp = ROOT / (a.out or "runs/v9-scoring-monotonicity.json")
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")

    print(f"\nARS 单调性分析（对照 {hp.name}）")
    print(f"  健康档 ARS {hs['total']:.2f}")
    print(f"\n  {'故障':<5} {'激活':<5} {'检出':<5} {'变化':<5} "
          f"{'新增失败':<9} {'恢复':<5} {'ΔARS':<8} 结论")
    for r in sorted(rows, key=lambda x: -x["new_failures"]):
        flag = "⚠ Δ≥0" if r["monotonic_violation"] else (
            "⚠ 变绿" if r["recovery_anomaly"] else "")
        print(f"  {r['fault']:<5} {str(r['activated'])[0]:<5} "
              f"{str(r['detected_by_suite'])[0]:<5} "
              f"{r['changed_cases']:<5} {r['new_failures']:<9} "
              f"{r['recovered_failures']:<5} {r['ars_delta']:>+8.4f}  {flag}")
    print(f"\n  单调性违例 {len(viol)} 个；「红变绿」异常 {len(anom)} 个")
    print(f"  结论：**{'单调' if not viol else '非单调'}**")
    print(f"\n产物：{outp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
