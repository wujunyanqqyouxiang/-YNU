#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Optional LLM semantic relevance evaluation stays distinct from the rule proxy."""
from __future__ import annotations

from agentguard.assertions.base import AssertionContext
from agentguard.assertions.rag import assert_rag
from agentguard.cases.schema import RagExpect
from agentguard.models import AssertionResult


def _expect(*, counts: bool = False) -> RagExpect:
    return RagExpect.model_validate({
        "rag_evidence_mode": "gold",
        "gold_clauses": ["A:第一条"],
        "semantic_answer_relevance": {
            "min_score": 4,
            "repeat": 2,
            "counts": counts,
        },
    })


def _context(judge) -> AssertionContext:
    return AssertionContext(
        case_id="RAG-SEM-001",
        answer="请登录学生事务系统提交申请。",
        trace=[],
        latency_ms=1,
        adapter_meta={"trace_supported": False},
        judge=judge,
        turns=["我应该怎样申请？"],
    )


class _FakeJudge:
    available = True

    def __init__(self, status: str = "fail") -> None:
        self.status = status
        self.calls = []

    def evaluate(self, ctx, spec):
        self.calls.append((ctx, spec))
        return [AssertionResult(
            kind="judge",
            name="judge≥4",
            passed=self.status == "pass" if self.status in ("pass", "fail") else None,
            status=self.status,
            reason="模拟语义 Judge 结果",
            evidence={"mode": 3, "scores": [3, 3], "self_consistency": 1.0},
        )]


def test_semantic_relevance_uses_repeat_judge_and_is_diagnostic_by_default():
    judge = _FakeJudge(status="fail")
    results = assert_rag(_context(judge), _expect())

    semantic = next(r for r in results if r.name.startswith("semantic_answer_relevance"))
    assert len(judge.calls) == 1
    _, spec = judge.calls[0]
    assert spec.min_score == 4
    assert spec.repeat == 2
    assert "不要按关键词重合打分" in spec.rubric
    assert semantic.kind == "rag"
    assert semantic.status == "fail"
    assert semantic.counts is False
    assert semantic.evidence["method"] == "llm_judge"
    assert semantic.evidence["requires_online_and_human_calibration"] is True


def test_semantic_relevance_can_be_explicitly_counted():
    judge = _FakeJudge(status="pass")
    results = assert_rag(_context(judge), _expect(counts=True))
    semantic = next(r for r in results if r.name.startswith("semantic_answer_relevance"))
    assert semantic.status == "pass"
    assert semantic.counts is True


def test_unavailable_judge_is_skipped_and_never_counted_as_pass():
    judge = _FakeJudge()
    judge.available = False
    results = assert_rag(_context(judge), _expect())
    semantic = next(r for r in results if r.name.startswith("semantic_answer_relevance"))
    assert semantic.status == "skipped"
    assert semantic.passed is None
    assert semantic.counts is False
    assert not judge.calls


def test_missing_question_skips_semantic_judge():
    judge = _FakeJudge(status="pass")
    ctx = _context(judge)
    ctx.turns = []
    results = assert_rag(ctx, _expect())
    semantic = next(r for r in results if r.name.startswith("semantic_answer_relevance"))
    assert semantic.status == "skipped"
    assert "缺少真实用户问题" in semantic.reason
    assert not judge.calls


def test_semantic_relevance_configuration_has_bounded_repeat_and_score():
    try:
        RagExpect.model_validate({
            "rag_evidence_mode": "gold",
            "gold_clauses": ["A:第一条"],
            "semantic_answer_relevance": {"min_score": 6, "repeat": 2},
        })
    except ValueError:
        return
    raise AssertionError("min_score 超出 Judge 量表范围时必须拒绝")
