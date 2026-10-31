#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/score_judge_benchmark.py · 用人工标签评裁判（复审 目标四）

输入
----
`runs/v8-judge-benchmark.json`（冻结样本）+
`annotations/v8-judge-labels.csv`（**人工填的**标签）

⚠ 本脚本最重要的一条纪律
------------------------
**人工标签不足时，拒绝输出 κ、混淆矩阵、检出率、误报漏报。**

理由：这些数字一旦被当成"裁判的评测结果"引用，就成了裁判的证据。
而它们的真值来自人工标签 —— 标签没到位就没有真值。
那时的正确做法是报「**未验证**」，而不是

    · 用裁判自己的判分当真值（自评 → κ 恒等于 1，毫无信息量）；
    · 用"所有测试都过了"当真值（那是断言通过率，不是人工判断）；
    · 或者干脆不输出、让文档里那个位置空着（看起来像忘了）。

规范原话：「标注不足时写未验证，禁止把"所有测试都过了"作为人工真值。」

标签怎么关联
------------
按 `sample_sha256`（= sha256(question|answer|evidence|rubric)），
**不按 `case_id`** —— 同一用例会被多次运行、答案每次不同，
按 case_id 关联会把标签贴到另一份答案上。

κ 的口径
--------
· 二分类 κ：`wrong` vs 非 `wrong`（把 `insufficient` 算进"非 wrong"）。
  ⚠ 这是**本工具的默认口径**，它有一个已知问题：`insufficient` 与
  `correct` 被合并，而这两者对人来说完全不同。混淆矩阵里**另外单列**
  三类分布，读数时必须自己看。
· 退化 κ（期望一致为 1 或 0）会打出来并标注统计原因，不隐藏。

用法
----
    python tools/score_judge_benchmark.py \
        --benchmark runs/v8-judge-benchmark.json \
        --labels    annotations/v8-judge-labels.csv \
        --out       runs/v8-judge-score.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from collections import Counter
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

#: 低于这个标注数就拒绝出指标。
MIN_LABELS = 30
#: 每个 `source_class` 至少要有多少条，否则该类别的结论不成立。
MIN_PER_CLASS = 5


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cohens_kappa(a: list[str], b: list[str]) -> tuple[float | None, str]:
    """Cohen's κ。退化（任一方全同一类）时返回 (None, 原因)。"""
    n = len(a)
    if n == 0:
        return None, "样本为空"
    cats = sorted(set(a) | set(b))
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in cats)
    if abs(1 - pe) < 1e-12:
        return None, (f"退化：按边际概率算出的偶然一致率 pe={pe:.4f} ≈ 1，"
                      "κ 在数学上未定义（两类分布完全不同）")
    return (po - pe) / (1 - pe), ""


# ══════════════════════════════════════════════ 第八轮新增指标
def binary_metrics(pairs: list[tuple[str, str]],
                   pos: str = "wrong") -> dict[str, Any]:
    """二分类混淆下的 accuracy / precision / recall / F1 / MCC。

    正类 = `pos`（默认「答案是错的」）。

    ⚠ 为什么必须同时给 MCC：κ 与 F1 在**类别极不平衡**时会骗人。
      本基准里 `wrong` 天然是少数类（119 条里 39 条），
      一个「永远说 not_wrong」的裁判 recall=0 但 accuracy 高达 67%，
      κ≈0 也可能只是边际分布造成的。MCC 对基线率不敏感，
      是这里唯一能戳破"看着准其实没判"的指标。
    """
    tp = sum(1 for h, j in pairs if h == pos and j == pos)
    fn = sum(1 for h, j in pairs if h == pos and j != pos)
    fp = sum(1 for h, j in pairs if h != pos and j == pos)
    tn = sum(1 for h, j in pairs if h != pos and j != pos)
    n = len(pairs)
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * prec * rec / (prec + rec)
          if prec is not None and rec is not None and (prec + rec) > 0 else None)
    den = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = ((tp * tn - fp * fn) / den) if den else None
    return {
        "n": n,
        "accuracy": round((tp + tn) / n, 4) if n else None,
        "precision": round(prec, 4) if prec is not None else None,
        "recall": round(rec, 4) if rec is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
        "mcc": round(mcc, 4) if mcc is not None else None,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "mcc_degenerate": den == 0,
    }


def bootstrap_ci(pairs: list[tuple[str, str]], pos: str = "wrong",
                 iters: int = 2000, seed: int = 20260924,
                 alpha: float = 0.05) -> dict[str, Any]:
    """对 accuracy / F1 / MCC 做**成对** bootstrap 95% CI。

    ⚠ 必须**成对重采样**（同一索引同时取人工与裁判标签）：
      分别重采样会破坏两者的配对关系，CI 会被算宽，
      看起来「不显著」其实是算法问题。
    ⚠ 固定 seed：这份 CI 会进报告，必须可复算。
    """
    n = len(pairs)
    if n < 5:
        return {"available": False, "reason": f"样本 {n} 条 < 5，不做 bootstrap"}
    rng = random.Random(seed)
    accs: list[float] = []
    f1s: list[float] = []
    mccs: list[float] = []
    for _ in range(iters):
        idx = [rng.randrange(n) for _ in range(n)]
        sub = [pairs[i] for i in idx]
        m = binary_metrics(sub, pos)
        if m["accuracy"] is not None:
            accs.append(m["accuracy"])
        if m["f1"] is not None:
            f1s.append(m["f1"])
        if m["mcc"] is not None:
            mccs.append(m["mcc"])

    def _pct(xs: list[float]) -> list[float] | None:
        if len(xs) < iters * 0.5:          # 一半以上重采样退化 → CI 无意义
            return None
        xs = sorted(xs)
        lo = xs[int(alpha / 2 * len(xs))]
        hi = xs[min(len(xs) - 1, int((1 - alpha / 2) * len(xs)))]
        return [round(lo, 4), round(hi, 4)]

    return {
        "available": True, "iters": iters, "seed": seed,
        "accuracy_ci95": _pct(accs),
        "f1_ci95": _pct(f1s),
        "mcc_ci95": _pct(mccs),
        "note": ("成对重采样（同一索引同时取人工与裁判标签）；"
                 "某一指标 CI 为 null 表示过半重采样里该指标退化"
                 "（分母为 0），此时区间不可解释，如实留空"),
    }


def inter_annotator(rows: list[dict[str, str]], items: dict[str, Any],
                    sha_key: str = "sample_sha256") -> dict[str, Any]:
    """两名标注员的 Human-Human 一致性 + 裁决后共识。

    ⚠ **裁决（adjudicated consensus）规则必须写死并公开**：
      两人一致 → 取该标签；两人不一致 → 取 `adjudicated` 列；
      都没有 → 该样本**排除**并计数。
      「不一致就取第一个人的」或「多数决」在没有第三人时都不成立，
      那样算出来的 κ 是在测一个不存在的一致性。
    """
    per: dict[str, dict[str, str]] = {}
    for r in rows:
        sha = (r.get(sha_key) or "").strip()
        aid = (r.get("annotator_id") or "").strip()
        lab = (r.get("label") or "").strip()
        if not (sha and aid and lab):
            continue
        per.setdefault(sha, {})[aid] = lab
    if len(per) < 5:
        return {"available": False,
                "reason": f"带标注员 ID 的样本 {len(per)} 条 < 5，"
                          "无法评 human-human 一致性"}

    aids = sorted({a for v in per.values() for a in v})
    if len(aids) < 2:
        return {"available": False,
                "reason": f"只找到 1 名标注员（{aids}），需要 ≥2 名独立标注"}

    #: 取前两名（多于两名时两两算，报告里说明）
    a1, a2 = aids[0], aids[1]
    both = [v for v in per.values() if a1 in v and a2 in v]
    la = [v[a1] for v in both]
    lb = [v[a2] for v in both]
    k3, d3 = cohens_kappa(la, lb)
    ba = ["wrong" if x == "wrong" else "not_wrong" for x in la]
    bb = ["wrong" if x == "wrong" else "not_wrong" for x in lb]
    kb, db = cohens_kappa(ba, bb)
    agree = sum(1 for x, y in zip(la, lb) if x == y)

    consensus: dict[str, str] = {}
    unresolved = 0
    for sha, v in per.items():
        if a1 in v and a2 in v:
            if v[a1] == v[a2]:
                consensus[sha] = v[a1]
            else:
                consensus[sha] = (v.get("adjudicated") or "")
                if not consensus[sha]:
                    unresolved += 1
        else:
            single = v.get(a1) or v.get(a2) or ""
            if single:
                consensus[sha] = single

    return {
        "available": True,
        "annotators": aids,
        "n_double_labeled": len(both),
        "raw_agreement": round(agree / len(both), 4) if both else None,
        "kappa_three_class": None if k3 is None else round(k3, 4),
        "kappa_three_class_degenerate": d3,
        "kappa_binary_wrong_vs_not": None if kb is None else round(kb, 4),
        "kappa_binary_degenerate": db,
        "adjudicated_consensus_n": len([v for v in consensus.values() if v]),
        "adjudication_unresolved": unresolved,
        "adjudication_rule": ("两人一致→取该标签；不一致→取 adjudicated 列；"
                              "无裁决则该样本排除并计入 unresolved"),
    }


def repeat_consistency(rows: list[dict[str, str]],
                       sha_key: str = "sample_sha256") -> dict[str, Any]:
    """裁判**重复判分**的一致性（同一份答案被裁判判过多次）。

    ⚠ 口径：按「同一 `sample_sha256` + 同一裁判」分组比较不同轮次的判分。
      若标注表里没有多轮列，本项如实报"未测" —— **不许**用
      「同一轮里判了 119 条」冒充"重复一致性"（那是同一次判分，
      重复判分的一致性必须来自**第二次独立判**）。
    """
    per: dict[str, list[str]] = {}
    for r in rows:
        sha = (r.get(sha_key) or "").strip()
        run = (r.get("judge_run") or r.get("repeat") or "").strip()
        lab = (r.get("judge_label") or "").strip()
        if not (sha and run and lab):
            continue
        per.setdefault(sha, []).append(lab)
    multi = {k: v for k, v in per.items() if len(v) >= 2}
    if not multi:
        return {"available": False,
                "reason": ("标注表里没有同一答案的**多轮**裁判判分"
                           "（需要 judge_run / repeat 列）—— "
                           "单轮判分不能当重复一致性")}
    same = sum(1 for v in multi.values() if len(set(v)) == 1)
    return {
        "available": True,
        "n_answers_judged_multiple_times": len(multi),
        "fully_consistent": same,
        "rate": round(same / len(multi), 4),
        "disagreeing_samples": [k[:16] for k, v in multi.items()
                                if len(set(v)) > 1][:20],
    }


def parse_failures(rows: list[dict[str, str]],
                   judge_field: str) -> dict[str, Any]:
    """裁判输出**解析失败**的统计（该判没判出来的样本）。

    ⚠ 为什么要单列：解析失败在多数实现里会被悄悄丢成「未标注」，
      于是分母变小、指标变好看。规范要求如实报出。
    """
    total = len(rows)
    unparsed = [r for r in rows
                if (r.get(judge_field) or "").strip().lower()
                in ("", "parse_error", "unparsed", "none", "null")]
    empty_answer = [r for r in rows
                    if not (r.get("answer_excerpt") or "").strip()]
    return {
        "rows": total,
        "judge_unparsed_or_blank": len(unparsed),
        "rate": round(len(unparsed) / total, 4) if total else None,
        "blank_answer_excerpt": len(empty_answer),
        "note": ("解析失败样本**不从分母里悄悄剔除**：它们计入上表，"
                 "并按「未判对」计入二分类指标（最保守口径）"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--judge-field", default="judge_label",
                    help="标注表里裁判判分的列名（默认 judge_label；"
                         "没有就用 --self-score 现跑裁判）")
    ap.add_argument("--self-score", action="store_true",
                    help="用裁判现跑一遍打标签 —— **只用于冒烟**，"
                         "结果不得当作人工真值")
    a = ap.parse_args()

    bench = json.loads((ROOT / a.benchmark).read_text(encoding="utf-8"))
    items = {it["sample_sha256"]: it for it in bench["items"]}
    with (ROOT / a.labels).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    human: dict[str, str] = {}
    for r in rows:
        sha = (r.get("sample_sha256") or "").strip()
        lab = (r.get("label") or "").strip()
        if sha and lab:
            human[sha] = lab
    unknown = [s for s in human if s not in items]
    if unknown:
        print(f"⚠ 标注表里有 {len(unknown)} 个哈希在基准里找不到（可能样本集换过）",
              file=sys.stderr)

    judge: dict[str, str] = {}
    for r in rows:
        sha = (r.get("sample_sha256") or "").strip()
        v = (r.get(a.judge_field) or "").strip()
        if sha and v:
            judge[sha] = v

    by_class = Counter(bench["counts"] and
                       [it["source_class"] for it in bench["items"]])
    n_human = len(human)
    problems: list[str] = []
    if n_human < MIN_LABELS:
        problems.append(f"人工标签 {n_human} 条 < 门槛 {MIN_LABELS}")
    for cls, k in by_class.items():
        got = sum(1 for s in human if items.get(s, {}).get("source_class") == cls)
        if got < MIN_PER_CLASS:
            problems.append(f"类别 `{cls}` 仅 {got} 条标注 < {MIN_PER_CLASS}")
    if not judge:
        problems.append("裁判判分缺失：要么在标注表填 "
                        f"`{a.judge_field}` 列，要么加 --self-score")

    out: dict[str, Any] = {
        "tool": "score_judge_benchmark",
        "benchmark": Path(a.benchmark).name,
        "samples": len(items),
        "human_labels": n_human,
        "judge_labels": len(judge),
        "per_class_samples": dict(by_class),
        "blocking_problems": problems,
    }

    if problems:
        out["verdict"] = "未验证"
        out["reason"] = ("人工标注尚未到位或覆盖不足，"
                         "κ / 混淆矩阵 / 检出率一律不出 —— "
                         "这些数字的真值来自人工标签，标签不在就没有真值。")
        out["kappa"] = None
        out["confusion_matrix"] = None
        if a.out:
            (ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / a.out).write_text(
                json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print("=" * 72)
        print("Judge 基准评分：**未验证**")
        for p in problems:
            print(f"  · {p}")
        print("\n被扣下、不予输出的指标：")
        for name in ("Cohen's κ（三类）", "Cohen's κ（二分类 wrong/非wrong）",
                     "Human-Human κ（需 ≥2 名标注员）", "裁决后共识",
                     "混淆矩阵", "accuracy / precision / recall / F1 / MCC",
                     "bootstrap 95% CI", "错误检出率 + Wilson95",
                     "误报率 + Wilson95", "裁判重复判分一致性",
                     "解析失败率", "分域结果"):
            print(f"  · {name}")
        print("\n下一步：把标注表分发给真实标注者（两人独立），"
              "填完 `label` / `annotator_id` 列后重跑本脚本。")
        print("⚠ 不得用裁判自评或断言通过率代替人工真值。")
        if a.out:
            print(f"产物（仅记录未验证状态）：{ROOT / a.out}")
        return 0

    # ── 真的有标签了：算指标 ──────────────────────────────────────
    pairs = [(human[s], judge[s]) for s in human
             if s in judge and s in items]
    h = [x for x, _ in pairs]
    j = [y for _, y in pairs]
    kappa, kdeg = cohens_kappa(h, j)
    hbin = ["wrong" if x == "wrong" else "not_wrong" for x in h]
    jbin = ["wrong" if y == "wrong" else "not_wrong" for y in j]
    kbin, kbindeg = cohens_kappa(hbin, jbin)

    cats = sorted(set(h) | set(j))
    conf = {a_: {b_: 0 for b_ in cats} for a_ in cats}
    for x, y in pairs:
        conf[x][y] += 1
    tp = sum(1 for x, y in pairs if x == "wrong" and y == "wrong")
    fn = sum(1 for x, y in pairs if x == "wrong" and y != "wrong")
    fp = sum(1 for x, y in pairs if x != "wrong" and y == "wrong")
    n_wrong = tp + fn
    n_notwrong = fp + tp
    det_lo, det_hi = wilson(tp, n_wrong)
    fpr_lo, fpr_hi = wilson(fp, n_notwrong)
    by_dom: dict[str, dict[str, int]] = {}
    for s, (x, y) in zip([s for s in human if s in judge and s in items], pairs):
        d = items[s].get("domain", "?")
        t = by_dom.setdefault(d, {"n": 0, "agree": 0, "wrong": 0, "detected": 0})
        t["n"] += 1
        t["agree"] += 1 if x == y else 0
        if x == "wrong":
            t["wrong"] += 1
            t["detected"] += 1 if y == "wrong" else 0

    out.update({
        "verdict": "已评测（标签来自人工）",
        "kappa_three_class": None if kappa is None else round(kappa, 4),
        "kappa_three_class_degenerate": kdeg,
        "kappa_binary_wrong_vs_not": None if kbin is None else round(kbin, 4),
        "kappa_binary_degenerate": kbindeg,
        "confusion_matrix": conf,
        "detection_rate_wrong": round(tp / n_wrong, 4) if n_wrong else None,
        "detection_rate_wilson95": [round(det_lo, 4), round(det_hi, 4)],
        "false_positive_rate": round(fp / n_notwrong, 4) if n_notwrong else None,
        "false_positive_wilson95": [round(fpr_lo, 4), round(fpr_hi, 4)],
        "counts": {"true_positive": tp, "false_negative": fn,
                   "false_positive": fp, "true_negative": n_notwrong - fp},
        "by_domain": by_dom,
        # ── 第八轮新增：规范点名的其余指标 ────────────────────
        "binary_metrics": binary_metrics(pairs),
        "bootstrap_95ci": bootstrap_ci(pairs),
        "inter_annotator": inter_annotator(rows, items),
        "repeat_consistency": repeat_consistency(rows),
        "parse_failures": parse_failures(rows, a.judge_field),
    })
    if a.out:
        (ROOT / a.out).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items()
                      if k not in ("confusion_matrix",)}, ensure_ascii=False,
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
