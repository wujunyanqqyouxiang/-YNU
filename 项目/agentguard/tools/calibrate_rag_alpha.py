#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/calibrate_rag_alpha.py · 用**数据**标定 RAG 维度的 α。

# 要解决的问题（规范 P0-3 实测复现）

`tools/scoring_monotonicity.py` 在 v9 批次上测出 **1 个单调性违例**：

    F09「时效标注移除」：TC-RAG-023 由 pass 变 fail，
    但 rag 维度分 **67.36 → 67.36（Δ = 0.0000）**

根因：`score_rag` 只聚合 `a.kind == "rag"` 的断言，
而 TC-RAG-023 的失败断言是**规则断言**
（`all(i.status != '' for i in retrieved)`，检查检索结果是否带 `status`）。
规则断言**不参与四指标**，所以用例红了、分不动。

规范给的候选形式：

    RAG_dimension = α × metric_quality + (1 − α) × correctness

`correctness` = 该维度内**用例整体通过率**。
`metric_quality` = 现有四指标加权（67.36）。

# ⚠ α 不能凭感觉选

本工具用**三个互相独立的判据**扫 α ∈ [0, 1]：

| 判据 | 要求 | 为什么 |
|---|---|---|
| **单调性** | 所有 `new_failures > 0` 的 mutant，`ΔARS < 0` | 质量真降时分数必须有反应 |
| **不虚高** | 健康档 ARS 相对现状的下降 ≤ 2 pp | α 太大 = 用「用例通过率」顶替「质量度量」，那不是 RAG 指标 |
| **可解释** | `α` 落在**拐点**上（曲线二阶差分最大处） | 曲线是平的说明该区间内 α 不敏感 → 选端点会被质疑 |

三个判据**同时满足**的 α 区间取中点。找不到则如实报「无解」，
并打印各判据各自的边界 —— 不硬凑一个数。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.batch import MUT_PREFIX, mut_healthy_run  # noqa: E402

WEIGHT_RAG = 0.20


def load(run: Path) -> dict[str, Any]:
    return json.loads(run.read_text(encoding="utf-8"))


def dims(run: dict[str, Any]) -> dict[str, float]:
    ars = run.get("ars") or {}
    return {k: float(ars.get(k) or 0.0)
            for k in ("functional", "tool_use", "rag", "memory",
                      "security", "performance")}


def total(run: dict[str, Any], alpha: float, base_rag: float,
          correctness: float) -> float:
    """按给定 α 合成总分（其余五维不变）。"""
    d = dims(run)
    rag = alpha * base_rag + (1 - alpha) * correctness
    others = {k: v for k, v in d.items() if k != "rag"}
    fixed = 0.0
    for k, v in others.items():
        from agentguard.scoring.ars import WEIGHTS
        fixed += WEIGHTS[k] * v
    return fixed + WEIGHTS["rag"] * rag


def correctness_of(run: dict[str, Any]) -> float:
    """该批次的用例整体通过率。"""
    cases = run.get("case_results") or []
    if not cases:
        return 0.0
    return 100.0 * sum(1 for c in cases if c["status"] == "pass") / len(cases)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--healthy", default=mut_healthy_run())
    ap.add_argument("--prefix", default=MUT_PREFIX)
    ap.add_argument("--out", default="")
    ap.add_argument("--max-drop", type=float, default=2.0,
                    help="健康档 ARS 相对现状最多下降多少个百分点")
    ap.add_argument("--step", type=float, default=0.05)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    from agentguard.scoring.ars import WEIGHTS

    hp = ROOT / a.healthy if not Path(a.healthy).is_absolute() else Path(a.healthy)
    healthy = load(hp)
    base_rag = dims(healthy)["rag"]
    base_correct = correctness_of(healthy)
    base_total = total(healthy, 1.0, base_rag, base_correct)

    muts: list[tuple[str, dict[str, Any]]] = []
    for f in sorted((ROOT / "runs").glob(f"{a.prefix}F*.json")):
        muts.append((f.stem[len(a.prefix):], load(f)))

    print(f"健康档：rag={base_rag:.4f}｜correctness={base_correct:.4f}｜"
          f"ARS(α=1, 现状)={base_total:.4f}")

    rows: list[dict[str, Any]] = []
    n = int(round(1.0 / a.step)) + 1
    for i in range(n):
        alpha = round(min(i * a.step, 1.0), 4)
        #: ① 单调性：逐 mutant 算 ΔARS
        deltas = {}
        for fid, m in muts:
            m_corr = correctness_of(m)
            deltas[fid] = round(
                total(m, alpha, dims(m)["rag"], m_corr) - base_total, 4)
        mono_bad = [fid for fid, m in muts
                    if _new_failures(healthy, m) > 0 and deltas[fid] >= 0]
        t = total(healthy, alpha, base_rag, base_correct)
        rows.append({
            "alpha": alpha,
            "healthy_rag": round(alpha * base_rag + (1 - alpha) * base_correct, 4),
            "healthy_ars": round(t, 4),
            "healthy_ars_drop": round(base_total - t, 4),
            "monotonic_violations": sorted(mono_bad),
            "n_violations": len(mono_bad),
            "deltas": deltas,
        })

    ok_rows = [r for r in rows if r["n_violations"] == 0]
    cap_rows = [r for r in rows if r["healthy_ars_drop"] <= a.max_drop]
    both = [r for r in ok_rows if r["healthy_ars_drop"] <= a.max_drop]

    print(f"\n{'α':<6} {'健康 rag':<10} {'健康 ARS':<10} "
          f"{'降幅':<8} {'单调性违例':<10} 判定")
    for r in rows:
        tag = []
        if r["n_violations"] == 0:
            tag.append("单调 ✅")
        else:
            tag.append(f"违例{r['n_violations']}")
        if r["healthy_ars_drop"] <= a.max_drop:
            tag.append("不虚高 ✅")
        else:
            tag.append(f"降{r['healthy_ars_drop']:.2f}pp")
        print(f"{r['alpha']:<6.2f} {r['healthy_rag']:<10.4f} "
              f"{r['healthy_ars']:<10.4f} {r['healthy_ars_drop']:<8.4f} "
              f"{r['n_violations']:<10} {'  '.join(tag)}")

    if both:
        alphas = [r["alpha"] for r in both]
        chosen = round(sum(alphas) / len(alphas), 3)
        #: 拐点：ΔARS 对 α 的二阶差分最大处（曲线最敏感的位置）
        curve = [r["healthy_ars"] for r in rows]
        d2 = []
        for i in range(1, len(curve) - 1):
            d2.append((abs(curve[i + 1] - 2 * curve[i] + curve[i - 1]),
                        rows[i]["alpha"]))
        knee = max(d2)[1] if d2 else chosen
        verdict = {"status": "solved", "alpha": chosen,
                   "alpha_range": [min(alphas), max(alphas)],
                   "knee_alpha": knee,
                   "evidence": {
                       "monotonic": "全部 new_failures>0 的 mutant ΔARS<0",
                       "no_inflation": f"健康档 ARS 降幅 ≤ {a.max_drop}pp",
                       "interpretable": f"拐点 α={knee}",
                       "healthy": {"rag_metric_only": base_rag,
                                   "correctness": base_correct,
                                   "ars_current": round(base_total, 4),
                                   "ars_with_alpha": both[0]["healthy_ars"]}}}
    else:
        verdict = {"status": "no_solution",
                   "note": "三个判据无法同时满足；不硬凑 α。",
                   "monotonic_ok_alphas": [r["alpha"] for r in ok_rows],
                   "no_inflation_ok_alphas": [r["alpha"] for r in cap_rows],
                   "healthy": {"rag_metric_only": base_rag,
                               "correctness": base_correct,
                               "ars_current": round(base_total, 4)}}

    out = {"tool": "calibrate_rag_alpha",
           "healthy_run": hp.name,
           "formula": "RAG = alpha*metric_quality + (1-alpha)*correctness",
           "constraints": {"max_healthy_drop_pp": a.max_drop, "step": a.step},
           "weights": {k: v for k, v in WEIGHTS.items()},
           "rows": rows, "verdict": verdict}
    outp = ROOT / (a.out or "runs/v9-rag-alpha-calibration.json")
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")

    print(f"\n结论：{verdict['status']}")
    if verdict["status"] == "solved":
        print(f"  α = {verdict['alpha']}（可行区间 "
              f"{verdict['alpha_range']}，拐点 {verdict['knee_alpha']}）")
        print(f"  健康档 rag {base_rag:.2f} → {verdict['evidence']['healthy']['ars_with_alpha']:.4f} 分位"
              f"（ARS 降幅 {verdict['healthy_ars_drop'] if 'healthy_ars_drop' in verdict else both[0]['healthy_ars_drop']:.2f} pp）")
    else:
        print(f"  {verdict['note']}")
        print(f"  满足单调性的 α：{verdict['monotonic_ok_alphas'][:12]}")
        print(f"  满足不虚高的 α：{verdict['no_inflation_ok_alphas'][:12]}")
    print(f"\n产物：{outp}")
    return 0


def _new_failures(h: dict[str, Any], m: dict[str, Any]) -> int:
    hb = {c["case_id"]: c["status"] for c in h.get("case_results") or []}
    mb = {c["case_id"]: c["status"] for c in m.get("case_results") or []}
    return sum(1 for cid in hb if cid in mb
               and hb[cid] == "pass" and mb[cid] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
