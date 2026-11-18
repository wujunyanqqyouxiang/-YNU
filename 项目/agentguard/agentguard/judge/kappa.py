#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge/kappa.py · 人工标注基准与 Cohen's κ（保险 4）

**为什么必须有人工标注**：
  LLM 裁判给的分"看起来很有道理"，但它跟人类判断一不一致是另一回事。
  κ 量化的是"扣掉偶然一致之后，裁判与人类的真实一致度"。

κ ≥ 0.6 视为 substantial agreement。

**纪律**：没有人工标注、或裁判不可用时，κ = None（报告显示"未测"），
**绝不填一个好看的数字**。
"""
from __future__ import annotations

from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[2]      # agentguard/


def load_human_labels(path: str | None) -> dict[str, int]:
    """加载人工标注：{case_id: 0/1}（1=应通过）。

    文件格式（YAML）：
        TC-FUNC-001: 1
        TC-RAG-002: 0
    也接受 {"labels": {...}} 形式。
    """
    if not path:
        return {}
    p = Path(path)
    if not p.is_absolute():
        p = _ROOT / path
    if not p.exists():
        return {}
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except Exception:                                           # noqa: BLE001
        return {}
    if isinstance(data, dict) and "labels" in data and isinstance(data["labels"], dict):
        data = data["labels"]
    if not isinstance(data, dict):
        return {}
    return {str(k): int(v) for k, v in data.items() if str(k) != "labels"}


def cohens_kappa(pairs: list[tuple[int, int]]) -> dict[str, float | None]:
    """二元分类的 Cohen's κ。

    pairs: [(judge_verdict, human_verdict), ...]，取值 0/1。
    返回 {kappa, po, pe, n, agree, degenerate}；样本不足或分母为 0 时 kappa=None。

    ⚠ **退化（degenerate）标记**：当**任一方判定恒定**（全是 0 或全是 1）时，
    κ 在数学上仍可能算出一个数（常见的是 0），但它**不可解释** —— 这就是
    κ 的"悖论"：一方从不变异时，偶然一致率 pe 被推到与 po 相等，κ 被压向 0，
    读起来像"两方零一致"，实际是"样本里根本没有可供分歧的负例"。
    2026-09-29 v6 实测踩到：健康档 61 条 judge 断言**全 pass**，41 条人工标注
    里的负例全部随缺陷修复改标为 1，于是 judge 恒定 → κ 显示 0.0000（误导）。
    因此本函数显式返回 `degenerate: True/False`，由报告与指标表决定**怎么写**：
    degenerate 时写「无定义（样本内无负例）」，**不写 0**。
    """
    n = len(pairs)
    if n == 0:
        return {"kappa": None, "po": None, "pe": None, "n": 0, "agree": None,
                "degenerate": None}
    a = sum(1 for j, h in pairs if j == 1 and h == 1)
    d = sum(1 for j, h in pairs if j == 0 and h == 0)
    b = sum(1 for j, h in pairs if j == 1 and h == 0)
    c = sum(1 for j, h in pairs if j == 0 and h == 1)
    # 「任一方恒定」= 裁判从不判 0（b+d==0）或从不判 1（a+c==0），
    # 或人类从不判 0（c+d==0）或从不判 1（a+b==0）。
    degenerate = (b + d == 0) or (a + c == 0) or (c + d == 0) or (a + b == 0)
    po = (a + d) / n
    pe = ((a + b) / n) * ((a + c) / n) + ((c + d) / n) * ((b + d) / n)
    if abs(1.0 - pe) < 1e-12:
        # 期望一致率为 1（某一方判定恒定）→ κ 无定义
        return {"kappa": None, "po": round(po, 4), "pe": round(pe, 4),
                "n": n, "agree": round(po, 4), "degenerate": True}
    kappa = (po - pe) / (1.0 - pe)
    return {"kappa": round(kappa, 4), "po": round(po, 4),
            "pe": round(pe, 4), "n": n, "agree": round(po, 4),
            "degenerate": degenerate,
            "matrix": {"a": a, "b": b, "c": c, "d": d}}


def judge_verdict_from_result(status: str) -> int | None:
    """把裁判结论转成 0/1。skipped / error 返回 None（不参与 κ 计算）。"""
    if status == "pass":
        return 1
    if status == "fail":
        return 0
    return None


def build_pairs(case_results: list, human: dict[str, int]) -> list[tuple[int, int]]:
    """从用例结果里抽出 (裁判结论, 人工标注) 配对。

    只取**含 judge 断言**且**有人工标注**的用例。
    """
    pairs: list[tuple[int, int]] = []
    for cr in case_results:
        if cr.case_id not in human:
            continue
        judge_assertions = [a for a in cr.assertions if a.kind == "judge"]
        if not judge_assertions:
            continue
        verdict = judge_verdict_from_result(judge_assertions[0].status)
        if verdict is None:
            continue
        pairs.append((verdict, int(human[cr.case_id])))
    return pairs
