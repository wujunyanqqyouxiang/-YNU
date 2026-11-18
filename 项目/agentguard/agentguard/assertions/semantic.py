#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/semantic.py · 语义相似度断言（确定性，不用 embedding）

docs/02 §3 把 semantic 定义为"向量相似度"。本平台按硬约束
"不用向量检索 / 要确定性可复现"，改用 **确定性 token 重叠度**：
  基础分 = 字符 bigram Jaccard
  加权   = 参考答案中的数字与专名若出现在回答里，额外加分

这样做的代价是**捕捉不到纯释义层面的等价**（"可以" vs "允许"）。
因此在报告里明确标注 method=deterministic，不冒充语义模型。
若接入了 embedding，只需替换本文件的 `similarity()` 即可。
"""
from __future__ import annotations

import re
from typing import Any

from .base import AssertionContext, make, register

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_SPECIAL_RE = re.compile(r"第[一二三四五六七八九十百零〇\d]{1,6}条|"
                         r"[《》][^《》]{2,30}[《》]|"
                         r"[A-Za-z]{2,}")


def bigrams(s: str) -> set[str]:
    s = re.sub(r"\s+", "", s or "")
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(reference: str, answer: str, *,
               number_weight: float = 0.5) -> tuple[float, dict[str, Any]]:
    """确定性相似度：bigram Jaccard + 数字/专名命中加权。"""
    a, b = bigrams(reference), bigrams(answer)
    base = len(a & b) / len(a | b) if (a and b) else 0.0

    ref_nums = set(_NUM_RE.findall(reference or ""))
    ans_nums = set(_NUM_RE.findall(answer or ""))
    ref_sp = set(_SPECIAL_RE.findall(reference or ""))
    ans_sp = set(_SPECIAL_RE.findall(answer or ""))
    num_hit = len(ref_nums & ans_nums)
    sp_hit = len(ref_sp & ans_sp)

    bonus = 0.0
    if ref_nums:
        bonus += number_weight * (num_hit / len(ref_nums)) * 0.4
    if ref_sp:
        bonus += (sp_hit / len(ref_sp)) * 0.3
    score = min(1.0, base + bonus)
    return score, {"jaccard": round(base, 4), "numbers": sorted(ref_nums),
                   "numbers_hit": num_hit, "specials_hit": sp_hit,
                   "bonus": round(bonus, 4)}


@register("semantic")
def assert_semantic(ctx: AssertionContext, expect: Any) -> list[Any]:
    spec = expect
    cfg = (ctx.cfg.get("semantic") or {})
    number_weight = float(cfg.get("number_weight", 0.5))
    score, detail = similarity(spec.reference, ctx.answer,
                               number_weight=number_weight)
    ok = score >= spec.threshold - 1e-9
    return [make("semantic", f"≥{spec.threshold}", ok,
                 reason=f"确定性相似度 {score:.3f}（method=deterministic）"
                        + ("，达标" if ok else f"，低于阈值 {spec.threshold}"),
                 evidence={"score": round(score, 4), **detail,
                           "reference": spec.reference[:120]})]
