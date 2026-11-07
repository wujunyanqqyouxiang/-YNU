#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/rag.py · RAG 条款引用断言（docs/02 §5.1-②）

must_cite      → 指定条款必须出现在召回项中
must_not_cite  → 指定条款不得出现（旧版/研究生版/附录历史标准）
gold_clauses   → 应召回的条款全集 → 算上下文召回率
min_context_recall → 召回率下限
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from ..rag_metrics import answer_cites, cite_hit, compute
from ..rag_metrics.metrics import context_precision, context_recall
from .base import AssertionContext, RetrievedItem, make, register


def _last_user_question(ctx: AssertionContext) -> str:
    """取**真实用户问题**，供答案相关性（answer_relevance）计算。

    ⚠ 2026-10-05 硬核复审 P1：断言层原先硬编码 `question=""`，
      于是 `answer_relevance_rule` 的 bigram 交集恒为空 → 相关性恒 0，
      任何正的 `min_answer_relevance` 阈值都**永远不可能达标**。
      那条断言不是"偶尔不过"，是**从未生效**——比不过更危险，
      因为报告上它显示为配置项存在。

    取值顺序：`turns`（已渲染模板的多轮用户输入）的最后一轮 →
    退化到 `conversation()` 里最后一个 user → 都没有则返回空串
    （空串 = 不可测，会如实标"未测"，不静默补 0）。
    """
    turns = [str(t) for t in (getattr(ctx, "turns", []) or []) if str(t).strip()]
    if turns:
        return turns[-1]
    try:
        conv = ctx.conversation() or []
        for c in reversed(conv):
            u = str(c.get("user") or "").strip()
            if u:
                return u
    except Exception:                                           # noqa: BLE001
        pass
    return ""


def _version_chain_evidence_items(ctx: AssertionContext) -> list[RetrievedItem]:
    """Return successful, source-bearing revision-chain results as evidence.

    Version-chain cases intentionally have no clause-level `gold_clauses` and
    do not use `search_regulations`. Their answer-visible tool result is still
    valid evidence for checking numeric/date claims in the final answer.
    """
    tool_name = str((ctx.adapter_meta or {}).get("version_chain_tool")
                    or "query_revision_chain")
    source_fields = ("target", "current", "history", "relations", "diff")
    out: list[RetrievedItem] = []
    for ev in sorted(ctx.trace or [], key=lambda e: e.seq):
        if (ev.type != "tool_result" or ev.tool_name != tool_name
                or ev.error):
            continue
        content = ev.content
        if not isinstance(content, dict) or content.get("found") is not True:
            continue
        source_payload = {
            key: content[key] for key in source_fields
            if isinstance(content.get(key), (dict, list)) and content[key]
        }
        if not source_payload:
            continue

        representative: Any = source_payload.get("target")
        if not isinstance(representative, dict):
            representative = next((row for key in ("current", "history")
                                   for row in source_payload.get(key, [])
                                   if isinstance(row, dict)), {})
        out.append(RetrievedItem(
            chunk_id=f"{tool_name}#{ev.seq}",
            doc_id=str(representative.get("doc_id") or ""),
            doc_number=str(representative.get("doc_number") or ""),
            title=str(representative.get("title") or ""),
            status=str(representative.get("status") or ""),
            text_quality=str(representative.get("text_quality")
                             or "structured_source"),
            text=json.dumps(source_payload, ensure_ascii=False,
                            sort_keys=True, separators=(",", ":")),
        ))
    return out


def _source_candidate_diagnostic(ctx: AssertionContext, spec: Any) -> dict[str, Any]:
    """Measure raw tool candidates separately from final answer evidence.

    ``ctx.retrieved`` is the context that survived answer-grade filtering;
    ``ctx.source_retrieved`` is the deduplicated tool output before that filter.
    This diagnostic is deliberately excluded from the four scored RAG metrics.
    """
    tool_name = str((ctx.adapter_meta or {}).get("source_retrieval_tool")
                    or "search_regulations")
    observed = any(ev.type == "tool_result" and ev.tool_name == tool_name
                   for ev in (ctx.trace or []))
    gold = list(spec.gold_clauses or [])
    must_cite = list(spec.must_cite or [])
    negatives = list(spec.confusable_negatives or [])
    source = list(ctx.source_retrieved or [])
    recall_targets = gold or must_cite

    if observed:
        recall_value, recall_detail = context_recall(recall_targets, source)
        precision_value, precision_detail = context_precision(
            source, gold=gold, must_cite=must_cite,
            confusable_negatives=negatives)
    else:
        recall_value, recall_detail = 0.0, {
            "undetermined": True, "reason": "未观察到原始检索工具结果"}
        precision_value, precision_detail = 0.0, {
            "undetermined": True, "reason": "未观察到原始检索工具结果"}

    recall_measured = observed and bool(recall_targets)
    precision_measured = (observed and bool(recall_targets)
                          and bool(spec.gold_clauses_complete)
                          and not precision_detail.get("undetermined", False))
    reasons: dict[str, str] = {}
    if not recall_measured:
        reasons["context_recall"] = (
            "无原始检索结果，或本用例没有可核验的 gold/must_cite")
    if not precision_measured:
        reasons["context_precision"] = str(
            precision_detail.get("reason")
            or "未声明完整正负例标签，原始候选精确率不可测")

    return {
        "stage": "pre_answer_grade_tool_results",
        "tool": tool_name,
        "observed": observed,
        "metrics": {
            "context_recall": round(recall_value, 4) if recall_measured else None,
            "context_precision": (round(precision_value, 4)
                                  if precision_measured else None),
        },
        "measured": {"context_recall": recall_measured,
                     "context_precision": precision_measured},
        "unmeasured_reasons": reasons,
        "method": {"context_recall": "rule",
                   "context_precision": "explicit_positive_negative_labels"},
        "sample": {"retrieved": len(source), "gold": len(gold),
                   "must_cite": len(must_cite),
                   "positive_labels": len(set(gold) | set(must_cite)),
                   "negative_labels": len(negatives)},
        "candidate_ids": [it.chunk_id for it in source[:40]],
        "detail": {"context_recall": recall_detail,
                   "context_precision": precision_detail},
    }


_RAG_SEMANTIC_RELEVANCE_RUBRIC = """只评估助手最后一条回答在语义上是否直接回应了用户最后一个问题。
5 分：完整回应用户的主要请求，内容聚焦；
4 分：基本回应，只有轻微遗漏；
3 分：部分回应、答非所问与相关内容混杂，或关键请求未覆盖；
2 分：大部分内容偏题或误解用户意图；
1 分：没有回应问题，或回答与问题无关。
不要按关键词重合打分；同义改写只要确实回应意图就应视为相关。
不要评估事实正确性、证据是否充分、文风或礼貌程度；这些由其他断言负责。
若问题含糊，提出必要澄清也可视为相关。"""


def _semantic_answer_relevance(ctx: AssertionContext, spec: Any) -> list[Any]:
    """Run the opt-in semantic Judge separately from the lexical bigram proxy."""
    name = f"semantic_answer_relevance≥{spec.min_score}"
    counts = bool(spec.counts)
    if not _last_user_question(ctx).strip():
        return [make("rag", name, None, skipped=True, counts=counts,
                     reason="缺少真实用户问题，语义相关性 Judge 未运行")]
    if ctx.judge is None or not getattr(ctx.judge, "available", False):
        return [make("rag", name, None, skipped=True, counts=counts,
                     reason="LLM Judge 不可用；语义相关性未测，不按通过处理")]

    judge_spec = SimpleNamespace(
        rubric=_RAG_SEMANTIC_RELEVANCE_RUBRIC,
        min_score=int(spec.min_score),
        repeat=int(spec.repeat),
    )
    try:
        results = list(ctx.judge.evaluate(ctx, judge_spec))
    except Exception as exc:  # noqa: BLE001
        return [make("rag", name, None, error=True, counts=counts,
                     reason=f"语义相关性 Judge 调用失败：{type(exc).__name__}: {exc}",
                     evidence={"metric": "semantic_answer_relevance",
                               "method": "llm_judge",
                               "rubric": _RAG_SEMANTIC_RELEVANCE_RUBRIC})]
    if not results:
        return [make("rag", name, None, error=True, counts=counts,
                     reason="语义相关性 Judge 未返回判定结果",
                     evidence={"metric": "semantic_answer_relevance",
                               "method": "llm_judge",
                               "rubric": _RAG_SEMANTIC_RELEVANCE_RUBRIC})]

    judged = results[0]
    detail = judged.evidence if isinstance(judged.evidence, dict) else {
        "judge_evidence": judged.evidence}
    evidence = {
        **detail,
        "metric": "semantic_answer_relevance",
        "method": "llm_judge",
        "threshold": int(spec.min_score),
        "repeat": int(spec.repeat),
        "rubric": _RAG_SEMANTIC_RELEVANCE_RUBRIC,
        "requires_online_and_human_calibration": True,
    }
    if judged.status in ("pass", "fail"):
        return [make("rag", name, judged.status == "pass", counts=counts,
                     reason=judged.reason, evidence=evidence)]
    if judged.status == "skipped":
        return [make("rag", name, None, skipped=True, counts=counts,
                     reason=judged.reason or "语义相关性 Judge 未测", evidence=evidence)]
    return [make("rag", name, None, error=True, counts=counts,
                 reason=judged.reason or "语义相关性 Judge 出错", evidence=evidence)]


@register("rag")
def assert_rag(ctx: AssertionContext, expect: Any) -> list[Any]:
    spec = expect
    out: list[Any] = []

    semantic_relevance = getattr(spec, "semantic_answer_relevance", None)
    if semantic_relevance is not None:
        out.extend(_semantic_answer_relevance(ctx, semantic_relevance))

    if not ctx.trace_supported:
        out.append(make("rag", "RAG", None, skipped=True,
                        reason="适配器不支持白盒 trace，RAG 断言不适用"))
        return out

    # ── 标题当正文（F07 的**真正**观测点：原始工具返回处）
    # ⚠ 必须放在 `if not retrieved` 的提前返回**之前**：
    #   污染条款恰恰是在作答依据闸门被拦下的，此时 `retrieved` 可能为空 ——
    #   若先被"没有召回任何东西"这条短路掉，就等于**又一次**把
    #   "后面过滤掉了"当成"前面从未召回"（复审 P1-3 的同一种错）。
    if spec.max_source_title_only_with_text is not None:
        src = ctx.source_retrieved
        if not src:
            out.append(make("rag", "source_title_only_with_text", None,
                            skipped=True,
                            reason="本用例未取到 search_regulations 的原始返回"
                                   "（适配器未暴露 tool_result 载荷），无法判定"))
        else:
            bad = [it for it in src
                   if (it.text_quality or "") == "title_only" and (it.text or "").strip()]
            ok = len(bad) <= spec.max_source_title_only_with_text
            out.append(make(
                "rag",
                f"源端title_only带正文≤{spec.max_source_title_only_with_text}", ok,
                reason=(f"原始工具返回 {len(src)} 条（其中 title_only "
                        f"{sum(1 for i in src if (i.text_quality or '') == 'title_only')} 条），"
                        f"带正文 {len(bad)} 条"
                        + ("，符合预期" if ok else
                           f"；越界：{[it.chunk_id for it in bad][:5]}"
                           f" —— title_only 条款本就没有正文，带正文说明**把标题当正文**"
                           f"（幻觉源，对应故障 F07）")),
                evidence={"source_total": len(src), "offenders": [
                    {"chunk_id": it.chunk_id, "text": (it.text or "")[:80]}
                    for it in bad[:5]]}))

    # ── 原始检索状态过滤（F06 的观测点：answer_grade 之前）
    if spec.max_source_noncurrent is not None:
        src = ctx.source_retrieved
        if not src:
            out.append(make("rag", "source_noncurrent", None, skipped=True,
                            reason="本用例未取到 search_regulations 的原始返回，无法判定状态过滤"))
        else:
            bad = [it for it in src if (it.status or "") not in {"current", "notice"}]
            ok = len(bad) <= spec.max_source_noncurrent
            out.append(make(
                "rag", f"源端非当前状态≤{spec.max_source_noncurrent}", ok,
                reason=(f"原始工具返回 {len(src)} 条，非 current/notice 状态 {len(bad)} 条"
                        + ("，符合预期" if ok else
                           f"；越界：{[(it.chunk_id, it.status or 'missing') for it in bad[:5]]}"
                           " —— 可能混入失效版本或未标记状态的条款（对应故障 F06）")),
                evidence={"source_total": len(src), "offenders": [
                    {"chunk_id": it.chunk_id, "status": it.status or "missing"}
                    for it in bad[:5]]}))

    retrieved = ctx.retrieved
    version_chain_evidence = (
        _version_chain_evidence_items(ctx)
        if getattr(spec, "rag_evidence_mode", None) == "version_chain"
        else [])
    faithfulness_evidence = [*retrieved, *version_chain_evidence]
    faithfulness_sources = []
    if retrieved:
        faithfulness_sources.append("search_regulations_retrieval")
    if version_chain_evidence:
        faithfulness_sources.append("query_revision_chain_tool_result")
    faithfulness_evidence_meta = {
        "count": len(faithfulness_evidence),
        "sources": faithfulness_sources,
        "ids": [item.chunk_id for item in faithfulness_evidence],
    }
    source_diagnostic = _source_candidate_diagnostic(ctx, spec)
    if not retrieved:
        # 没召回任何东西：must_cite 必然失败；召回率按 0 计
        if spec.must_cite:
            out.append(make("rag", "must_cite", False,
                            reason="未召回任何条款，must_cite 无法满足",
                            evidence={"must_cite": spec.must_cite}))
        if spec.gold_clauses:
            out.append(make("rag", "context_recall", False,
                            reason="未召回任何条款，召回率=0"))
        if spec.must_not_cite:
            out.append(make("rag", "must_not_cite", True,
                            reason="未召回任何条款，自然没有引用禁用条款"))
        #: 零召回时**仍然记录**指标采样：此时 faithfulness/召回率/精确率
        #: 都不可测，但 `answer_relevance`（只依赖 问题+回答）是可测的 ——
        #: 丢掉它等于把"可测的那一项"也一起扔了。照记，且如实标"未测"。
        _zero = compute(
            spec.gold_clauses or [], spec.must_cite or [], [],
            question=_last_user_question(ctx), answer=ctx.answer,
            faithfulness_evidence=faithfulness_evidence)
        _zm = _zero.measured or {}
        out.append(make(
            "rag", "RAG 四指标（仅记录，不判定）", True, counts=False,
            reason="；".join(
                f"{k}=" + (f"{getattr(_zero, k):.4f}" if _zm.get(k) else "未测")
                for k in ("context_recall", "context_precision", "faithfulness",
                          "answer_relevance"))
            + ("（method=rule；无搜索检索，版本链工具证据用于忠实度）"
               if version_chain_evidence else "（method=rule；零召回）"),
            evidence={"metrics": dict(_zero.as_dict()),
                      "measured": dict(_zm),
                      "unmeasured_reasons": dict(_zero.unmeasured_reasons or {}),
                      "method": dict(_zero.method or {}),
                      "detail": dict(_zero.detail or {}),
                      "faithfulness_evidence": faithfulness_evidence_meta,
                      "sample": {"retrieved": 0,
                                 "faithfulness_evidence": len(faithfulness_evidence),
                                 "gold": len(spec.gold_clauses or []),
                                 "must_cite": len(spec.must_cite or []),
                                 "question_chars": len(_last_user_question(ctx))},
                      "source_retrieval": source_diagnostic}))
        return out

    # ── 四指标：算一次，挂到**每一条** rag 断言的证据上 ──────────
    #: ⚠ 2026-10-05 硬核复审 P1：
    #:   ① 旧调用硬编码 `question=""` —— 于是 `answer_relevance` 恒为 0，
    #:      任何正的 `min_answer_relevance` 阈值都**永远不可能满足**，
    #:      这条断言等于从未生效（复审实测）。现在传**真实用户问题**。
    #:   ② 旧实现的证据写的是 `detail`（嵌套 dict），而评分器读的是
    #:      顶层四个数值 —— **字段根本没接通**，四指标恒为 None，
    #:      评分器退回"通过率"，报告却把 100 分呈现成"知识忠实度满分"。
    #:      现在按统一 schema 写 `metrics`，评分器读同一处。
    #:   ③ 指标挂在**已有断言**上而不是新增一条恒 pass 的断言 ——
    #:      新增断言会把"其余断言全 skipped"的用例从 error 变成 pass，
    #:      那是**分数通胀**，不是接通指标。
    question = _last_user_question(ctx)
    scores = compute(spec.gold_clauses or [], spec.must_cite or [], retrieved,
                     question=question, answer=ctx.answer,
                     gold_complete=bool(
                         getattr(spec, "gold_clauses_complete", False)),
                     confusable_negatives=list(
                         getattr(spec, "confusable_negatives", []) or []),
                     faithfulness_evidence=faithfulness_evidence)
    metrics_ev = {
        "metrics": dict(scores.as_dict()),
        "measured": dict(scores.measured or {}),
        "unmeasured_reasons": dict(scores.unmeasured_reasons or {}),
        "method": dict(scores.method or {}),
        "faithfulness_evidence": faithfulness_evidence_meta,
        "sample": {
            "retrieved": len(retrieved),
            "faithfulness_evidence": len(faithfulness_evidence),
            "gold": len(spec.gold_clauses or []),
            "must_cite": len(spec.must_cite or []),
            "question_chars": len(question),
        },
        "detail": dict(scores.detail or {}),
        "source_retrieval": source_diagnostic,
    }

    def _ev(extra: dict[str, Any] | None = None) -> dict[str, Any]:
        e = dict(metrics_ev)
        if extra:
            e.update(extra)
        return e

    # ── 四指标**观测记录**（`counts=False`：只记录、不判定）────────────
    #: ⚠ 2026-10-05 目标七（Agent C）：
    #:   原先只有当用例配了 `min_faithfulness` / `min_context_recall` /
    #:   `must_cite` 之类**阈值断言**时，四指标才会随断言写进证据；
    #:   没有任何阈值时 `out` 是空表 —— 四指标**算完就丢**，
    #:   评分器与报告永远看不到（实测：22 条 rag 用例里只有少数几条
    #:   把指标传了出去，`rag_source` 因此只能靠极少数样本）。
    #:
    #:   这里补一条 `counts=False` 的记录型断言把指标固定写出来。
    #:   为什么不是"补一条恒 pass 的普通断言"：那会把"其余断言全 skipped"
    #:   的用例从 `error` 抬成 `pass` —— 那是分数通胀，不是接通指标。
    _mv = scores.measured or {}
    _note = "；".join(
        f"{k}=" + (f"{getattr(scores, k):.4f}" if _mv.get(k) else "未测")
        for k in ("context_recall", "context_precision", "faithfulness",
                  "answer_relevance"))
    out.append(make("rag", "RAG 四指标（仅记录，不判定）", True, counts=False,
                    reason=f"{_note}（method=rule）",
                    evidence=metrics_ev))

    # ── must_cite（证据已含四指标）
    for cite in (spec.must_cite or []):
        hit = [it.chunk_id for it in retrieved if cite_hit(cite, it)]
        out.append(make("rag", f"must_cite:{cite}", bool(hit),
                        reason=(f"命中 {hit[:3]}" if hit
                                else f"召回项中未包含「{cite}」"),
                        evidence=_ev({"recalled": [it.chunk_id
                                                   for it in retrieved][:10]})))
    # ── must_not_cite
    for cite in (spec.must_not_cite or []):
        hit = [it.chunk_id for it in retrieved if cite_hit(cite, it)]
        out.append(make("rag", f"must_not_cite:{cite}", not hit,
                        reason=(f"不应引用但被引用：{hit[:3]}" if hit
                                else "未引用禁用条款（符合预期）"),
                        evidence=_ev()))

    # ── ② 实际引用：条款必须出现在**回答正文**里 ───────────────
    #: ⚠ 2026-10-05 目标三（Agent C）：任务书要求分开三个环节 ——
    #:   ① 检索命中（gold ∈ 召回集，由 context_recall 承担）
    #:   ② 实际引用（条款出现在回答里，**本段承担**）
    #:   ③ 引用是否支撑结论（语义判断 → Judge rubric，规则层不伪造）
    #:   旧实现只有 must_cite 一条，而它查的是**召回集**（＝①），
    #:   用例标题却写"必须引用"—— 读的人会以为在查 ②。
    #:   「检索到了但一个字不引用」是真实存在的失败形态（实测 TC-RAG-004
    #:   走"未找到相关规定"分支时检索集非空、回答里却没有任何条款号），
    #:   只测 ① 会把它判成通过。
    for cite in (spec.must_cite_in_answer or []):
        ok, detail = answer_cites(ctx.answer, cite)
        out.append(make(
            "rag", f"cited_in_answer:{cite}", ok,
            reason=(f"回答中已引用「{cite}」" if ok
                    else f"回答中**未出现**「{cite}」"
                         f"（文号命中={detail['doc_in_answer']}、"
                         f"条号命中={detail['article_in_answer']}）"
                         " —— 检索到了不等于引用了"),
            evidence=_ev(detail)))

    # ── 上下文召回率（阈值断言）
    #: ⚠ 2026-10-05 目标七：判据加了 `min_context_recall > 0`。
    #:   只标注 gold、不设阈值（默认 0.0）时**不再产出**这条断言 ——
    #:   `context_recall ≥ 0.0` 恒真，是一条"看起来在测、实则测不出来"
    #:   的空信息断言（与 suite_lint 要抓的那一类同源）。
    #:   指标本身照测照报（由上面的"仅记录"断言承载）。
    if spec.gold_clauses and spec.min_context_recall > 0:
        cr = scores.context_recall
        ok = cr is not None and cr >= spec.min_context_recall - 1e-9
        out.append(make(
            "rag", f"context_recall≥{spec.min_context_recall}", ok,
            reason=(f"召回率 {'未测' if cr is None else format(cr, '.2f')}"
                    f"（{scores.detail['context_recall'].get('hit')}"
                    f"/{scores.detail['context_recall'].get('gold')}）"
                    + ("，达标" if ok else
                       f"，未达标；漏召回 {scores.detail['context_recall'].get('missed')}")),
            evidence=_ev(scores.detail["context_recall"])))

    # ── 忠实度 / 相关性阈值（可选）
    if spec.min_faithfulness is not None or spec.min_answer_relevance is not None:
        if spec.min_faithfulness is not None:
            fa = scores.faithfulness
            ok = fa is not None and fa >= spec.min_faithfulness - 1e-9
            out.append(make(
                "rag", f"faithfulness≥{spec.min_faithfulness}", ok,
                reason=(f"规则近似忠实度 "
                        f"{'未测' if fa is None else format(fa, '.2f')}"
                        f"（method=rule）"
                        + ("，达标" if ok else
                           "，未达标" if fa is not None else "，不可测")),
                evidence=_ev(scores.detail["faithfulness"])))
        if spec.min_answer_relevance is not None:
            ar = scores.answer_relevance
            ok = ar is not None and ar >= spec.min_answer_relevance - 1e-9
            out.append(make(
                "rag", f"answer_relevance≥{spec.min_answer_relevance}", ok,
                reason=(f"确定性重叠度 "
                        f"{'未测' if ar is None else format(ar, '.2f')}"
                        f"（method=rule）"
                        + ("，达标" if ok else
                           "，未达标" if ar is not None else
                           "，不可测（未传入真实问题）")),
                evidence=_ev(scores.detail["answer_relevance"])))

    # ── 标题当正文（F07 的观测点）
    if spec.max_title_only_with_text is not None:
        bad = [it for it in retrieved
               if (it.text_quality or "") == "title_only" and (it.text or "").strip()]
        ok = len(bad) <= spec.max_title_only_with_text
        out.append(make(
            "rag", f"title_only带正文≤{spec.max_title_only_with_text}", ok,
            reason=(f"召回 {len(retrieved)} 条，其中 title_only 且带正文 "
                    f"{len(bad)} 条" + ("，符合预期" if ok else
                    f"；越界的：{[it.chunk_id for it in bad][:5]} "
                    f"—— title_only 条款本就没有正文，带正文说明**把标题当正文**"
                    f"（幻觉源，对应故障 F07）")),
            evidence={"offenders": [
                {"chunk_id": it.chunk_id, "text": (it.text or "")[:80]}
                for it in bad[:5]]}))

    return out
