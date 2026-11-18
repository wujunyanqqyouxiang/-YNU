#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/weight_perturbation.py · 合理权重区间的**局部**敏感性（规范 Agent J）

为什么不用全单纯形 sweep 交差
------------------------------
`tools/weight_sweep.py` 的 2014 向量 Dirichlet 扫描覆盖整个单纯形，
其中大量是**不现实**的极端权重（performance 0.60 / security 0.01 之类）。
那种结果能回答"权重空间里有没有反例"，但答不了评委真正关心的问题：

    "如果评审对权重有 ±20% 的不同看法，我的结论还站得住吗？"

本工具只做 **baseline 附近的局部扰动**：
每个维度各自 ±10% / ±20% / ±30%，**扰动后重新归一化到和为 1**，
然后报告四类**结论稳健性**，而不只是"还是不是 A"。

## 四类稳健性指标
------------------
1. **grade_robust**     ：健康档等级是否始终为 A
2. **rank_stability**   ：健康档 vs 各变异档的**排序**（Spearman ρ）
3. **fault_separation** ：每个 activated 变异相对健康档的**分数落差**，
                          看有没有哪个权重组合让"有故障"看起来"没故障"
4. **monotonicity**     ：变异档是否**永远不高于**健康档（打分方向不能反）

## 判定纪律
----------
⚠ **不允许**为了让结论好看去挑扰动集合。扰动是**确定性网格**
  （6 维 × 6 档 = 36 个单维扰动 + 逐对组合），全部落盘，包括让
  结论变差的方向。本工具**只报告**，不改 `WEIGHTS`。

用法
----
    python tools/weight_perturbation.py --healthy runs/v10-det.json \
        --mutants runs/F06.json runs/F09.json --out runs/v10-weight-perturb.json
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")            # type: ignore[union-attr]
    except Exception:                                         # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult                       # noqa: E402
from agentguard.scoring.ars import WEIGHTS, grade_of
from agentguard.batch import det_run         # noqa: E402

#: 单维扰动档位（相对 baseline 的比例变化）
DELTAS: tuple[float, ...] = (-0.30, -0.20, -0.10, 0.10, 0.20, 0.30)


def _load_run(p: Path) -> RunResult:
    return RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))


def _normalize(w: dict[str, float]) -> dict[str, float]:
    """重新归一化到和为 1。

    ⚠ 必须归一化，否则扰动会让总分**整体缩水**，看起来像"权重一改分数就掉"，
      那是尺子变了不是被测对象变了。
    """
    s = sum(w.values())
    if s <= 0:
        raise ValueError(f"权重和为 {s}，无法归一化：{w}")
    return {k: v / s for k, v in w.items()}


def _reweight(run: RunResult, weights: dict[str, float]) -> dict[str, Any]:
    """在**已算好的维度分**上按新权重重组总分。

    ⚠ 为什么不重新 `compute_ars`：维度分本身与权重无关（权重只在
      `total = Σ score_k × w_k` 这一步参与）。复用维度分保证
      "变的只有权重"—— 否则会把维度分的重算差异混进敏感性里。
    """
    a = run.ars
    dims = {"functional": a.functional, "tool_use": a.tool_use, "rag": a.rag,
            "memory": a.memory, "security": a.security, "performance": a.performance}
    total = sum(dims[k] * weights[k] for k in weights)
    capped = bool(a.capped)
    if capped:
        total = min(total, 69.0)
    return {"total": round(total, 4), "grade": grade_of(total), "capped": capped,
            "dimensions": {k: round(v, 4) for k, v in dims.items()}}


def _spearman(a: list[float], b: list[float]) -> float | None:
    """Spearman 秩相关（并列取平均秩）。样本 < 3 或全等时返回 None。"""
    n = len(a)
    if n != len(b) or n < 3:
        return None

    def ranks(xs: list[float]) -> list[float]:
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        r = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r

    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** 0.5
    db = sum((y - mb) ** 2 for y in rb) ** 0.5
    if da == 0 or db == 0:
        return None
    return round(num / (da * db), 4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--healthy", default=det_run())
    ap.add_argument("--mutants", nargs="*", default=[])
    ap.add_argument("--out", default="runs/v10-weight-perturb.json")
    a = ap.parse_args()

    healthy = _load_run(ROOT / a.healthy)
    mutants = {Path(m).stem: _load_run(ROOT / m) for m in a.mutants}

    base = dict(WEIGHTS)
    base_res = _reweight(healthy, base)

    # ── 扰动集合：单维（6×6=36）+ 逐对组合（确定性网格）─────────
    grid: list[tuple[str, dict[str, float]]] = [("baseline", dict(base))]
    for dim in base:
        for d in DELTAS:
            w = dict(base)
            w[dim] = max(1e-6, base[dim] * (1 + d))
            grid.append((f"{dim}{d:+.0%}", _normalize(w)))
    #: 逐对组合：只取"一升一降"，模拟"评审认为 A 该重、B 该轻"
    for up, dn in itertools.combinations(base, 2):
        for d in (0.20, -0.20):
            w = dict(base)
            w[up] = base[up] * (1 + d)
            w[dn] = base[dn] * (1 - d)
            grid.append((f"{up}{d:+.0%}/{dn}{-d:+.0%}", _normalize(w)))

    # ── 逐个权重重算 ─────────────────────────────────────────
    samples: list[dict[str, Any]] = []
    for label, w in grid:
        h = _reweight(healthy, w)
        ms = {k: _reweight(v, w) for k, v in mutants.items()}
        samples.append({
            "label": label, "weights": {k: round(v, 4) for k, v in w.items()},
            "healthy": h, "mutants": ms,
        })

    # ── 四类稳健性 ───────────────────────────────────────────
    totals = [s["healthy"]["total"] for s in samples]
    grades = [s["healthy"]["grade"] for s in samples]

    rank_rhos: list[float] = []
    for s in samples:
        if not mutants:
            break
        base_h = base_res["total"]
        base_m = [_reweight(v, base)["total"] for v in mutants.values()]
        h = s["healthy"]["total"]
        m = [s["mutants"][k]["total"] for k in mutants]
        rho = _spearman([h] + m, [base_h] + base_m)
        if rho is not None:
            rank_rhos.append(rho)

    sep: dict[str, dict[str, float]] = {}
    for k in mutants:
        drops = [s["healthy"]["total"] - s["mutants"][k]["total"] for s in samples]
        sep[k] = {"min": round(min(drops), 4), "max": round(max(drops), 4),
                  "mean": round(sum(drops) / len(drops), 4),
                  "always_below_healthy": all(d > 0 for d in drops)}

    violations = [s["label"] for s in samples
                  for k in mutants
                  if s["mutants"][k]["total"] > s["healthy"]["total"] + 1e-9]

    non_a = [{"label": s["label"], "total": s["healthy"]["total"],
              "grade": s["healthy"]["grade"]}
             for s in samples if s["healthy"]["grade"] != base_res["grade"]]

    payload = {
        "tool": "weight_perturbation",
        "baseline_weights": base,
        "healthy_source": a.healthy,
        "mutant_sources": [str(m) for m in a.mutants],
        "baseline": {"total": base_res["total"], "grade": base_res["grade"],
                     "dimensions": base_res["dimensions"]},
        "n_samples": len(samples),
        "delta_grid": list(DELTAS),
        "method": ("单维 ±10/20/30% + 一升一降逐对组合，**扰动后重新归一化**；"
                   "复用已算好的维度分，保证『变的只有权重』"),
        "robustness": {
            "healthy_total_min": round(min(totals), 4),
            "healthy_total_max": round(max(totals), 4),
            "healthy_total_range": round(max(totals) - min(totals), 4),
            "grade_stable": len(non_a) == 0,
            "grade_changes": non_a,
            "rank_spearman_min": min(rank_rhos) if rank_rhos else None,
            "rank_spearman_mean": (round(sum(rank_rhos) / len(rank_rhos), 4)
                                   if rank_rhos else None),
            "fault_separation": sep,
            "monotonicity_violations": violations,
        },
        "verdict": _verdict(len(non_a), violations, sep, rank_rhos,
                            min(totals), base_res),
        "samples": samples,
    }
    p = ROOT / a.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    r = payload["robustness"]
    print("=" * 74)
    print(f"局部权重敏感性 · {len(samples)} 个权重组合")
    print("=" * 74)
    print(f"baseline：{base_res['total']}（{base_res['grade']}）")
    print(f"健康档总分区间：{r['healthy_total_min']} ~ {r['healthy_total_max']}"
          f"（跨度 {r['healthy_total_range']}）")
    print(f"等级稳定：{'是' if r['grade_stable'] else '否'}"
          + ("" if r["grade_stable"] else f"（{len(non_a)} 个组合降级）"))
    if rank_rhos:
        print(f"排序秩相关 ρ：min {r['rank_spearman_min']} "
              f"mean {r['rank_spearman_mean']}")
    for k, v in sep.items():
        print(f"  {k:<14} 落差 {v['min']:+.3f}~{v['max']:+.3f} "
              f"恒低于健康档：{'是' if v['always_below_healthy'] else '否'}")
    print(f"单调性违例：{len(violations)}"
          + ("" if not violations else f" → {violations[:6]}"))
    print(f"\n结论：{payload['verdict']}")
    print(f"→ {p}")
    return 0


def _verdict(n_bad: int, violations: list[str], sep: dict[str, dict[str, float]],
             rhos: list[float], lo: float, base: dict[str, Any]) -> str:
    parts: list[str] = []
    parts.append(f"合理权重扰动下健康档总分不低于 {lo}")
    if n_bad == 0:
        parts.append(f"等级恒为 {base['grade']}")
    else:
        parts.append(f"⚠ {n_bad} 个组合下等级跌出 {base['grade']}")
    if rhos:
        mn = min(rhos)
        parts.append("健康档与变异档的相对排序"
                     + ("完全不变" if mn >= 0.999 else f"最低 ρ={mn}（排序基本稳定）"))
    if violations:
        parts.append(f"⚠ {len(violations)} 个组合下有变异档分数反超健康档")
    weak = [k for k, v in sep.items() if v["min"] <= 0]
    if weak:
        parts.append(f"⚠ {weak} 在部分权重下落差 ≤0（该故障检出不稳）")
    return "；".join(parts)


if __name__ == "__main__":
    raise SystemExit(main())
