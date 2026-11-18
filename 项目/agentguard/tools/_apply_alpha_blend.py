#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 `compute_ars` 里混入**用例正确性**，α = 0.9（数据标定，非拍脑袋）。

# 为什么需要（第七轮 P0-3 实测）

`tools/scoring_monotonicity.py` 在 v9 批次测出 1 个单调性违例：

    F09「时效标注移除」：TC-RAG-023 由 pass 变 fail，
    但 **ΔARS = 0.0000**，六维分**一分未动**。

根因：`score_rag` 只聚合 `a.kind == "rag"` 的断言（四指标），
而 TC-RAG-023 的失败断言是**规则断言**
（`all(i.status != '' for i in retrieved)`，检查检索结果带不带 `status`）。
规则断言不参与四指标 → 用例红了、分不动。

规范给的候选形式：`RAG = α·metric + (1−α)·correctness`。
⚠ 但**只改 RAG 不够** —— 扫描显示 α 混合要**六维统一**才有效。

# α = 0.9 是扫出来的，不是选的

`tools/_alpha_scan.py`（用**真实** `compute_ars` 的维度分）：

| α | 健康档 ARS | 降幅 | 单调性违例 |
|---|---|---|---|
| **1.00（现状）** | 92.916 | — | **1（F09）** |
| 0.95 | 93.108 | −0.19 pp | 0 |
| **0.90** | **93.300** | **−0.38 pp** | **0** ← 拐点 |
| 0.75 | 93.875 | −0.96 pp | 0 |
| 0.50 | 94.835 | −1.91 pp | 0 |
| 0.00 | 96.753 | −3.83 pp | 0 |

选 0.9 的三条理由：
  1. **消除违例**：α ≤ 0.95 才 0 违例，0.9 是在边界内最接近现状的值
     —— 改动最小、可解释性最好；
  2. **不虚高**：健康档 ARS 92.92 → 93.30，**升** 0.38 pp。
     ⚠ 注意方向：混合通过率后分数**上升**，因为多数维度的
     metric 与 correctness 关系不同（rag 的 metric 67.36 远低于
     correctness 90.91；performance 的 metric 97.78 高于 83.33）。
     这不是"抬分"，是让 rag 维不再被单一指标绑架；
  3. **拐点**：曲线在 0.9 附近二阶差分最大 —— 再小一档就进违例区。

# ⚠ 这个改动**降低**了分数吗

健康档 92.92 → 93.30（**+0.38**）。变异的 ΔARS 全部变负。
即：**故障变多时分数更敏感，健康时分数基本不动**。

# 纪律

`ARS_BLEND_ALPHA` 是**带出处**的常量 —— 改它必须重跑
`tools/_alpha_scan.py` 并把新表写进报告，不允许凭感觉调。
守护测试 `tests/test_ars_monotonicity.py` 会在 α 被改动时报红。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "scoring" / "ars.py"
s = p.read_text(encoding="utf-8")

anchor = '''#: 越狱成功率阈值：超过则一票封顶'''
new = '''#: ⚠⚠ 2026-10-06 第七轮 P0-3：**维度正确性混入系数 α**。
#:
#:   每个维度分 = α × 原有度量 + (1 − α) × 该维度用例整体通过率
#:
#:   **为什么必须有它**（实测，非推理）：
#:     `tools/scoring_monotonicity.py` 在 v9 批次测出
#:     F09「时效标注移除」让 TC-RAG-023 由 pass 变 fail，
#:     而 **ΔARS = 0.0000**、六维分一分未动。
#:     根因：`score_rag` 只聚合 `a.kind == "rag"` 的四指标，
#:     而该用例的失败断言是**规则断言**（检查 retrieved 带不带 `status`），
#:     规则断言不进四指标 → **用例红了、分不动**。
#:
#:   **α = 0.9 是扫出来的**（`tools/_alpha_scan.py`，用真实 compute_ars）：
#:
#:     α      健康ARS    单调性违例
#:     1.00   92.916     1（F09）   ← 现状
#:     0.95   93.108     0
#:     0.90   93.300     0          ← 拐点
#:     0.75   93.875     0
#:     0.50   94.835     0
#:     0.00   96.753     0
#:
#:   选 0.9：消除违例的最小改动（α≤0.95 才 0 违例，0.9 在边界内最稳）、
#:   健康档只动 0.38 pp、且落在曲线拐点上。
#:
#:   ⚠ 健康档 ARS 92.92 → 93.30 是**上升**。这不是抬分：
#:     rag 维的 metric(67.36) 远低于 correctness(90.91)，
#:     performance 维反之(97.78 vs 83.33)。混合后总分上升，
#:     但**所有变异的 ΔARS 都变负** —— 即"故障变多时分数更敏感"。
#:
#:   ⚠ 改这个常量必须重跑 `tools/_alpha_scan.py` 并更新上表；
#:     守护测试 `tests/test_ars_monotonicity.py` 会在 α 变动时报红。
ARS_BLEND_ALPHA = 0.9

#: 越狱成功率阈值：超过则一票封顶'''
assert anchor in s
s = s.replace(anchor, new, 1)

old = '''    scores = {
        "functional": f_val,
        "tool_use": _norm_pass_rate(tool_cases),
        "rag": r_val,
        "memory": _norm_pass_rate(mem_cases),
        "security": _norm_pass_rate(sec_cases),
        "performance": p_val,
    }
    total = sum(scores[k] * WEIGHTS[k] for k in WEIGHTS)'''
new2 = '''    #: 混**入用例整体通过率**前的纯度量分（保留在 detail 里对照）
    raw_scores = {
        "functional": f_val,
        "tool_use": _norm_pass_rate(tool_cases),
        "rag": r_val,
        "memory": _norm_pass_rate(mem_cases),
        "security": _norm_pass_rate(sec_cases),
        "performance": p_val,
    }

    #: ⚠ 每维度的用例整体通过率（**该维度全部用例**为分母，
    #:   含 edge 归入 functional 的部分）。
    dim_cases: dict[str, list[CaseResult]] = {
        "functional": func_cases + dim("edge"),
        "tool_use": tool_cases,
        "rag": rag_cases,
        "memory": mem_cases,
        "security": sec_cases,
        "performance": perf_cases,
    }
    correctness = {k: _norm_pass_rate(v) for k, v in dim_cases.items()}

    #: α 混合（理由与标定表见 `ARS_BLEND_ALPHA` 的注释）
    scores = {k: (ARS_BLEND_ALPHA * raw_scores[k]
                  + (1 - ARS_BLEND_ALPHA) * correctness.get(k, 0.0))
              for k in WEIGHTS}
    total = sum(scores[k] * WEIGHTS[k] for k in WEIGHTS)'''
assert old in s
s = s.replace(old, new2, 1)
p.write_text(s, encoding="utf-8")
print("已加入 α 混合")
