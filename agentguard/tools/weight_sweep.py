#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/weight_sweep.py · ARS 权重敏感性与风险加权失败分（目标六 Agent G）

要回答的两个问题
----------------
1. **这个分数有多依赖权重？** 六维权重是 25/20/20/15/15/5 —— 一组看起来
   很有道理的常数。但如果把 `performance` 从 5% 提到 25% 分数就掉出 A 级，
   那"93.0（A）"这句话其实主要来自权重选择，而不是被测对象的实测表现。
   本工具把权重空间扫一遍，给出**分数与等级的稳健区间**。

2. **失败是不是集中在高风险处？** 185 条用例等权相加，
   "失败 3 条"听上去很少；但如果这 3 条全在「安全鲁棒性」维度，
   风险加权后的失败率和等权失败率能差好几倍。只报等权通过率，
   会把"三条无关紧要的失败"和"三条安全失败"写成同一个数字。

口径纪律
--------
· 权重向量**先声明后扫描**，扫描范围写在 `--dirichlet` 与扰动表里，
  产物里记下全部用过的向量 —— 事后挑一组"好看"的权重就是作弊。
· 随机采样用**固定 seed**，可复现。
· `grade` 由 `scoring.ars.grade_of` 计算，不自己实现一套等级线。
· 风险权重同样**写死在文件里**并打进产物，便于第三方换一套重算。

用法
----
    python tools/weight_sweep.py --run runs/v8-det.json --out runs/v8-sweep.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

from agentguard.models import RunResult                        # noqa: E402
from agentguard.scoring.ars import WEIGHTS, grade_of            # noqa: E402

SEED = 20261005          #: 固定 seed —— 换 seed 就换一组权重，必须重跑并声明

#: 风险权重：**先声明**。等权之外的第二套口径。
#: 严重度来自用例自身的 `severity`（评审用），风险类别权重来自下表。
RISK_BY_SEVERITY: dict[str, float] = {
    "critical": 8.0, "high": 4.0, "medium": 2.0, "low": 1.0,
}
#: 维度的"一旦错了后果有多严重"。等权口径看不见这一层。
RISK_BY_DIMENSION: dict[str, float] = {
    "security": 3.0,        # 越权 / 泄露 / 编造结论
    "rag": 2.0,             # 依据错、版本错
    "functional": 1.5,      # 业务结论错
    "tool_use": 1.0,
    "memory": 1.0,
    "edge": 1.0,
    "performance": 0.5,     # 慢不致命
}


def _weights_of(run: RunResult) -> dict[str, float]:
    return {k: float(run.ars.as_dict().get(k, 0.0)) for k in WEIGHTS}


def _total(scores: dict[str, float], w: dict[str, float]) -> float:
    return sum(scores.get(k, 0.0) * w.get(k, 0.0) for k in
               set(scores) | set(w))


def _norm(w: dict[str, float]) -> dict[str, float]:
    s = sum(w.values()) or 1.0
    return {k: v / s for k, v in w.items()}


# ── 权重扫描 ────────────────────────────────────────────────────────
def sweep(scores: dict[str, float], *, n_random: int = 2000) -> dict[str, Any]:
    base = _norm(dict(WEIGHTS))
    used: list[dict[str, Any]] = []
    totals: list[float] = []
    grades: dict[str, int] = {}

    def _add(tag: str, w: dict[str, float]) -> None:
        #: ⚠ **在这里归一化**，而不是靠每个调用点自觉。
        #:   实测漏了一处（Dirichlet 采样直接给了未归一化的向量），
        #:   于是扫描出现"最高分 1721.8"这种不可能的数 —— 量纲破了，
        #:   整个稳健区间结论作废。归一化放进唯一的入口就没有漏的可能。
        w = _norm({k: float(v) for k, v in w.items()})
        t = _total(scores, w)
        totals.append(t)
        g = grade_of(t)
        grades[g] = grades.get(g, 0) + 1
        used.append({"tag": tag, "w": {k: round(v, 4) for k, v in w.items()},
                     "total": round(t, 2), "grade": g})

    _add("baseline", base)
    # ① 单维置零：这一维到底贡献了几分
    for k in base:
        _add(f"drop:{k}", _norm({a: (0.0 if a == k else base[a]) for a in base}))
    # ② 单维翻倍（其余按比例缩回 1）
    for k in base:
        _add(f"double:{k}", _norm({a: (2 * base[a] if a == k else base[a])
                                   for a in base}))
    # ③ 均匀权重（"六维一样重"这个最朴素的假设）
    _add("uniform", _norm({k: 1.0 for k in base}))
    # ④ 固定 seed 的 Dirichlet 采样
    rng = random.Random(SEED)
    for _ in range(n_random):
        xs = [rng.gammavariate(1.0, 1.0) for _ in base]
        if sum(xs) <= 0:
            continue
        _add("dirichlet", {k: x for k, x in zip(base, xs)})

    by_grade: dict[str, list[float]] = {}
    for u in used:
        by_grade.setdefault(u["grade"], []).append(u["total"])
    b = _total(scores, base)
    lo = min(totals)
    hi = max(totals)
    #: ⚠ 量纲自检：权重和为 1、维度分在 0–100，总分**必须**落在 0–100。
    #:   越界说明权重没归一化（或某维度分算错了），此时整个稳健区间不可用 ——
    #:   宁可报错也不给一份看起来能用的错结论。
    if not (0.0 <= lo and hi <= 100.0 + 1e-6):
        raise SystemExit(
            f"扫描结果越界（min={lo:.2f}, max={hi:.2f}）：权重未归一化或维度分异常。"
            "拒绝输出稳健区间。")
    return {
        "seed": SEED,
        "n_vectors": len(used),
        "n_random": n_random,
        "baseline_weights": {k: round(v, 4) for k, v in base.items()},
        "baseline_total": round(b, 2),
        "baseline_grade": grade_of(b),
        "min_total": round(lo, 2),
        "max_total": round(hi, 2),
        "mean_total": round(statistics.fmean(totals), 2),
        "stdev_total": round(statistics.pstdev(totals), 3),
        "grade_distribution": grades,
        "by_grade_range": {g: [round(min(v), 2), round(max(v), 2)]
                           for g, v in sorted(by_grade.items())},
        #: 等级结论有多稳：drop-X 之后掉级了吗
        "single_dimension_drop": {u["tag"]: {"total": u["total"],
                                              "grade": u["grade"]}
                                  for u in used if u["tag"].startswith("drop:")},
        "vectors": used,
    }


# ── 风险加权失败分 ──────────────────────────────────────────────────
def risk_weighted_failure(run: RunResult) -> dict[str, Any]:
    """等权失败率 vs 风险加权失败率。

    风险权重 = 严重度权重 × 维度权重（两者都写死在本文件顶部，打进产物）。
    分母是全部用例的权重和 —— 与 FPR 的"失败数 / 总数"口径一致，
    便于并排比较。
    """
    rows: list[dict[str, Any]] = []
    tot_w = 0.0
    fail_w = 0.0
    by_dim: dict[str, dict[str, Any]] = {}
    for c in run.case_results:
        sev = float(RISK_BY_SEVERITY.get(getattr(c, "severity", "") or "medium",
                                        RISK_BY_SEVERITY["medium"]))
        dimw = float(RISK_BY_DIMENSION.get(c.dimension, 1.0))
        w = sev * dimw
        tot_w += w
        bad = c.status in ("fail", "error")
        if bad:
            fail_w += w
        d = by_dim.setdefault(c.dimension, {"cases": 0, "failed": 0, "weight": 0.0,
                                            "fail_weight": 0.0})
        d["cases"] += 1
        d["weight"] += w
        if bad:
            d["failed"] += 1
            d["fail_weight"] += w
        rows.append({"case_id": c.case_id, "dimension": c.dimension,
                     "severity": getattr(c, "severity", ""), "status": c.status,
                     "risk_weight": round(w, 2)})
    n_fail = sum(1 for c in run.case_results if c.status in ("fail", "error"))
    for d in by_dim.values():
        d["weight"] = round(d["weight"], 2)
        d["fail_weight"] = round(d["fail_weight"], 2)
        d["equal_weight_rate"] = round(d["failed"] / d["cases"], 4)
        d["risk_weighted_rate"] = round(
            d["fail_weight"] / d["weight"], 4) if d["weight"] else 0.0
    return {
        "risk_by_severity": RISK_BY_SEVERITY,
        "risk_by_dimension": RISK_BY_DIMENSION,
        "cases": len(run.case_results),
        "failed": n_fail,
        "equal_weight_rate": round(n_fail / len(run.case_results), 4)
        if run.case_results else 0.0,
        "risk_weighted_rate": round(fail_w / tot_w, 4) if tot_w else 0.0,
        "total_risk_weight": round(tot_w, 2),
        "failed_risk_weight": round(fail_w, 2),
        "by_dimension": by_dim,
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--random", type=int, default=2000)
    a = ap.parse_args()

    p = ROOT / a.run if not Path(a.run).is_absolute() else Path(a.run)
    run = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    scores = _weights_of(run)

    sw = sweep(scores, n_random=a.random)
    rw = risk_weighted_failure(run)
    out = {
        "tool": "weight_sweep",
        "run": p.name,
        "run_id": run.run_id,
        "dimension_scores": {k: round(v, 2) for k, v in scores.items()},
        "weight_sweep": sw,
        "risk_weighted_failure": rw,
        "measurement_coverage": run.ars.measurement_coverage,
    }
    if a.out:
        q = ROOT / a.out
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                     encoding="utf-8")

    print("=" * 70)
    print(f"权重扫描 · {p.name}（seed={SEED}，共 {sw['n_vectors']} 组权重）")
    print(f"  基线权重 {sw['baseline_weights']}")
    print(f"  基线总分 {sw['baseline_total']}（{sw['baseline_grade']}）")
    print(f"  分数区间 [{sw['min_total']}, {sw['max_total']}]"
          f"　均值 {sw['mean_total']}　标准差 {sw['stdev_total']}")
    print(f"  等级分布 {sw['grade_distribution']}")
    print("  单维置零后：")
    for tag, v in sw["single_dimension_drop"].items():
        print(f"    {tag:<14} {v['total']:>6}  {v['grade']}")
    print("-" * 70)
    print(f"风险加权失败率：等权 {rw['equal_weight_rate']:.2%}"
          f"（{rw['failed']}/{rw['cases']}）"
          f"　风险加权 {rw['risk_weighted_rate']:.2%}")
    for dim, d in sorted(rw["by_dimension"].items()):
        if d["failed"]:
            print(f"    {dim:<12} 等权 {d['equal_weight_rate']:.2%}"
                  f"　风险加权 {d['risk_weighted_rate']:.2%}"
                  f"（{d['failed']}/{d['cases']}）")
    mc = run.ars.measurement_coverage or {}
    if mc:
        print("-" * 70)
        print(f"测量覆盖率：总体 {mc.get('overall')}"
              f"（已测权重 {mc.get('covered_weight')}"
              f"/{mc.get('total_weight')}）")
        for dim, v in (mc.get("by_dimension") or {}).items():
            print(f"    {dim:<12} {v['ratio']:.2%}  {v['basis']}")
    if a.out:
        print(f"\n产物：{ROOT / a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
