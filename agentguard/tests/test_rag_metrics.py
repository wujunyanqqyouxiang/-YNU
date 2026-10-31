#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_rag_metrics.py · RAG 四指标与引用匹配的单元测试"""
from __future__ import annotations

import pytest

from agentguard.assertions.base import RetrievedItem
from agentguard.rag_metrics import (cite_hit, compute, context_precision,
                                    context_recall, faithfulness_rule,
                                    answer_relevance_rule, split_cite)


def item(cid: str, *, doc: str = "", art: str = "", status: str = "current",
         quality: str = "full", text: str = "") -> RetrievedItem:
    return RetrievedItem(chunk_id=cid, doc_id=doc or cid.split("#")[0],
                         article_no=art, status=status, text_quality=quality,
                         text=text)


# ── 引用拆分与匹配 ─────────────────────────────────────────

def test_split_cite():
    assert split_cite("01:第六条") == ("01", "第六条")
    assert split_cite("校学工〔2025〕18号:第五条") == ("校学工〔2025〕18号", "第五条")
    assert split_cite("裸文号") == ("裸文号", "")


def test_cite_hit_matches_doc_and_article():
    it = item("校学工〔2025〕18号#第六条", doc="校学工〔2025〕18号", art="第六条")
    assert cite_hit("校学工〔2025〕18号:第六条", it) is True
    assert cite_hit("校学工〔2025〕18号:第九条", it) is False
    assert cite_hit("别的文号:第六条", it) is False


def test_cite_hit_tolerates_doc_number_form():
    """引用里给的是文号，召回项的 doc_id 是别的形态——靠 doc_number 兜住。"""
    it = RetrievedItem(chunk_id="slug#第一条", doc_id="slug",
                       doc_number="校教〔2026〕9号", article_no="第一条")
    assert cite_hit("校教〔2026〕9号:第一条", it) is True


def test_cite_hit_whitespace_insensitive():
    it = item("A B#第 一 条", doc="A B")
    assert cite_hit("A B:第 一 条", it) is True


# ── 上下文召回率 ───────────────────────────────────────────

def test_recall_full_and_partial():
    r = [item("A#第一条", art="第一条"), item("B#第二条", art="第二条")]
    v, d = context_recall(["A:第一条", "B:第二条"], r)
    assert v == 1.0 and d["hit"] == 2

    v2, d2 = context_recall(["A:第一条", "C:第三条"], r)
    assert v2 == 0.5
    assert d2["missed"] == ["C:第三条"]


def test_recall_empty_gold_is_one():
    """没标 gold 就不该扣分（1.0 = 无要求），但要在 detail 里说明 gold=0。"""
    v, d = context_recall([], [item("A#1")])
    assert v == 1.0 and d["gold"] == 0


def test_recall_no_retrieved():
    v, d = context_recall(["A:第一条"], [])
    assert v == 0.0 and d["hit"] == 0


# ── 上下文精确率 ───────────────────────────────────────────

def test_precision_counts_relevant():
    r = [item("A#第一条", art="第一条"), item("Z#第九条", art="第九条")]
    v, d = context_precision(r, gold=["A:第一条"])
    assert v == 0.5 and d["relevant"] == 1


def test_precision_undetermined_without_reference():
    """没有 gold/must_cite 时不能假装精确率高，必须标 undetermined。"""
    v, d = context_precision([item("A#1")], gold=[], must_cite=[])
    assert d["undetermined"] is True
    assert v == 0.0


# ── 忠实度（规则近似）────────────────────────────────────────

def test_faithfulness_supported_numbers():
    r = [item("A#1", text="奖励标准为每生每年6000元。")]
    v, d = faithfulness_rule("奖励标准为6000元。", r)
    assert v == 1.0 and d["unsupported"] == []


def test_faithfulness_ignores_numeric_tokens_in_chunk_id_citation():
    """来源 ID 中的年份和文号不是回答事实，不应拉低忠实度。"""
    r = [item("校学工〔2025〕18号#第二条", text="奖励标准为每生每年6000元。")]
    answer = "奖励标准为6000元（chunk_id: 校学工〔2025〕18号#第二条）"
    value, detail = faithfulness_rule(answer, r)

    assert value == 1.0
    assert detail["unsupported"] == []


def test_faithfulness_detects_fabricated_number():
    r = [item("A#1", text="奖励标准为每生每年6000元。")]
    v, d = faithfulness_rule("奖励标准为每生每年8000元。", r)
    assert v < 1.0
    assert "8000" in d["unsupported"]


def test_faithfulness_detects_fabricated_article():
    r = [item("A#1", text="第五条 申请条件如下。")]
    v, d = faithfulness_rule("依据第九条，申请人须…", r)
    assert "第九条" in d["unsupported"]


def test_faithfulness_no_claims_is_one():
    v, _ = faithfulness_rule("请咨询辅导员。", [item("A#1", text="x")])
    assert v == 1.0


# ── 答案相关性 ─────────────────────────────────────────────

def test_answer_relevance_higher_for_overlap():
    hi, _ = answer_relevance_rule("国家励志奖学金标准", "国家励志奖学金标准为6000元")
    lo, _ = answer_relevance_rule("国家励志奖学金标准", "今天天气不错")
    assert hi > lo


def test_answer_relevance_empty():
    v, _ = answer_relevance_rule("", "abc")
    assert v == 0.0


# ── 一次算完 ───────────────────────────────────────────────

def test_compute_returns_all_four_with_method():
    r = [item("A#第一条", art="第一条", text="奖励标准6000元")]
    s = compute(["A:第一条"], ["A:第一条"], r,
                question="励志奖学金是多少", answer="奖励标准为6000元")
    assert set(s.as_dict()) == {"context_recall", "context_precision",
                                "faithfulness", "answer_relevance"}
    assert all(v == "rule" for v in s.method.values())
    assert s.context_recall == 1.0
