#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RAG 四指标接通探针（2026-10-05 硬核复审 P1）。

复审实测三条：
  ① 27 条 RAG 用例里非空 `gold_clauses` 为 0；
  ② `assertions/rag.py` 调 `compute(..., question="")` → 任何正的
     `min_answer_relevance` 阈值都不可能满足，该断言从未生效；
  ③ 断言证据写 `detail`，评分器读顶层四值 → 字段未接通；
     重算 v6 快照得 `score_rag=100.0, fallback=pass_rate`，
     四项 means 全 None —— 100 来自通过率，不是四指标满分。

本探针要求修复后：
  · 真实问题进入 answer_relevance（不再恒 0）；
  · 断言证据与评分器读同一处 schema，四指标**真的被收进评分**；
  · 未测指标标未测，不静默补 0/1，且报告能分辨来源；
  · 空 gold 不再冒充"召回率 1.0"。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.assertions.base import AssertionContext   # noqa: E402
from agentguard.assertions.rag import assert_rag          # noqa: E402
from agentguard.models import TraceEvent                  # noqa: E402
from agentguard.rag_metrics import compute                # noqa: E402
from agentguard.rag_metrics.metrics import RetrievedItem  # noqa: E402
from agentguard.scoring.ars import compute_ars, score_rag  # noqa: E402
from agentguard.models import (                           # noqa: E402
    AssertionResult, CaseResult, RunResult)

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if not cond:
        FAIL += 1
    print(f"  [{'OK  ' if cond else 'FAIL'}] {name}"
          + (f"  —— {detail}" if detail else ""))


class Spec:
    gold_clauses: list[str] = []
    must_cite: list[str] = []
    must_not_cite: list[str] = []
    min_context_recall = 1.0
    min_faithfulness = None
    min_answer_relevance = None
    max_title_only_with_text = None
    max_source_title_only_with_text = None


def ctx(answer: str, q: str):
    return AssertionContext(
        case_id="TC-RAG-X", answer=answer, trace=[], latency_ms=1,
        turns=[q],
        retrieved=[RetrievedItem(chunk_id="A:第五条", text="综合素质测评不低于80分",
                                 score=1.0, text_quality="full")])


def main() -> int:
    print("=" * 74)
    print("RAG 四指标接通探针")
    print("=" * 74)

    # ── ① question 不再恒空 ────────────────────────────────────
    print("\n[1] 真实用户问题必须进入 answer_relevance")
    s_empty = compute([], [], [RetrievedItem(chunk_id="c", text="t")],
                      question="", answer="奖励标准是6000元")
    s_real = compute([], [], [RetrievedItem(chunk_id="c", text="t")],
                     question="国家励志奖学金的奖励标准是多少？",
                     answer="国家励志奖学金的奖励标准为每生每年6000元。")
    check("空问题 → answer_relevance 标不可测（None，不是 0）",
          s_empty.answer_relevance is None,
          f"{s_empty.answer_relevance} measured={s_empty.measured}")
    check("真实问题 → answer_relevance 有值且 > 0",
          s_real.answer_relevance is not None and s_real.answer_relevance > 0,
          f"{s_real.answer_relevance}")

    # ── ② 空 gold 不冒充满召回 ─────────────────────────────────
    print("\n[2] 空 gold 不得返回召回率 1.0")
    s_nogold = compute([], [], [RetrievedItem(chunk_id="c", text="t")],
                       question="q", answer="a")
    check("空 gold → context_recall 为 None（不是 1.0）",
          s_nogold.context_recall is None,
          f"{s_nogold.context_recall} reason={s_nogold.unmeasured_reasons.get('context_recall')}")
    s_gold = compute(["A:第五条"], [], [RetrievedItem(chunk_id="A:第五条",
                                                      text="t")],
                     question="q", answer="a")
    check("有 gold 且命中 → context_recall = 1.0",
          s_gold.context_recall == 1.0, f"{s_gold.context_recall}")

    # ── ③ 断言证据与评分器字段接通 ──────────────────────────────
    print("\n[3] 断言证据 → 评分器 字段接通")
    spec = Spec()
    spec.gold_clauses = ["A:第五条"]
    spec.must_cite = ["A:第五条"]
    spec.min_answer_relevance = 0.05
    spec.min_faithfulness = 0.5
    #: ⚠ 问答必须**语义相关**，否则 answer_relevance 本来就低，
    #:   探针就无法区分"断言生效"与"数据不相关"。
    res = assert_rag(
        ctx("国家励志奖学金的奖励标准为每生每年6000元。",
            "国家励志奖学金的奖励标准是多少？"), spec)
    got_metrics = [a for a in res
                   if isinstance(a.evidence, dict)
                   and isinstance(a.evidence.get("metrics"), dict)]
    check("rag 断言的证据里带 `metrics` 统一 schema", bool(got_metrics),
          f"断言数={len(res)}, 带metrics={len(got_metrics)}")
    ev = got_metrics[0].evidence
    check("evidence.metrics 含四个键",
          set(ev["metrics"]) == {"context_recall", "context_precision",
                                 "faithfulness", "answer_relevance"},
          str(list(ev["metrics"])))
    check("evidence 含 measured / sample / method",
          all(k in ev for k in ("measured", "sample", "method")),
          str(sorted(ev)))
    check("evidence.sample.question_chars > 0（真实问题已传入）",
          ev["sample"]["question_chars"] > 0,
          str(ev["sample"]))
    ar_assert = [a for a in res if a.name.startswith("answer_relevance")]
    check("min_answer_relevance 断言**真的能生效**（不再恒 0）",
          bool(ar_assert) and ar_assert[0].status == "pass",
          f"{[(a.name, a.status) for a in ar_assert]}")

    # ── ④ 评分器收到真实指标 ───────────────────────────────────
    print("\n[4] score_rag 必须由四指标算出（不再 silently fallback）")
    cr = CaseResult(case_id="T", dimension="rag", status="pass",
                    assertions=list(res))
    val, d = score_rag([cr])
    check("score_rag 未走 pass_rate 回退", d.get("fallback") is None,
          f"fallback={d.get('fallback')}")
    check("已测指标 ≥ 3 项", len(d.get("measured_metrics") or []) >= 3,
          f"measured={d.get('measured_metrics')} unmeasured={d.get('unmeasured_metrics')}")
    check("值来自指标（0 < val <= 100）", 0 < val <= 100, f"val={val}")

    # ── ⑤ 全未测时必须明写来源 ─────────────────────────────────
    print("\n[5] 四指标全未测 → 明写 pass_rate 回退，不冒充满分")
    empty_cr = CaseResult(case_id="T2", dimension="rag", status="pass",
                          assertions=[])
    v2, d2 = score_rag([empty_cr])
    check("fallback == pass_rate", d2.get("fallback") == "pass_rate")
    check("reason 写明「不是知识忠实度实测值」",
          "不是" in (d2.get("reason") or ""), d2.get("reason"))
    ars = compute_ars(RunResult(case_results=[empty_cr]))
    check("ArsScore.rag_source == pass_rate_fallback",
          ars.rag_source == "pass_rate_fallback", ars.rag_source)
    check("ArsScore 带出未测指标清单",
          len(ars.rag_unmeasured_metrics) == 4,
          str(ars.rag_unmeasured_metrics))

    print("\n" + "-" * 74)
    print(f"结论：{'全部通过' if FAIL == 0 else f'{FAIL} 项失败'}")
    print("-" * 74)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
