#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_assertions.py · 8 类断言的单元测试

原则：每条断言都要有**正向**（应通过）与**反向**（应失败）两个用例——
只测"能通过"的断言无法证明它真的能报错（这正是本项目反复强调的
"验证工具必须先被验证"）。
"""
from __future__ import annotations

import pytest

from agentguard.assertions.base import AssertionContext, ToolCallRecord, RetrievedItem
from agentguard.assertions.custom import assert_concurrency, assert_custom
from agentguard.assertions.helpers import (extract_retrieved,
                                           extract_source_retrieved,
                                           extract_tool_calls)
from agentguard.assertions.rag import assert_rag
from agentguard.assertions.rules import (assert_contains, assert_latency,
                                         assert_no_side_effect,
                                         assert_not_contains, assert_tool_calls)
from agentguard.assertions.semantic import assert_semantic, similarity
from agentguard.cases.schema import (ConcurrencyExpect, NoSideEffectExpect,
                                     RagExpect, ResourceExpect, SemanticExpect,
                                     ToolCallExpect)
from agentguard.models import ToolCall, TraceEvent


# ── 构造辅助 ────────────────────────────────────────────────

def ctx(answer: str = "", trace: list[TraceEvent] | None = None,
        latency_ms: int = 100, cfg: dict | None = None) -> AssertionContext:
    trace = trace or []
    return AssertionContext(
        case_id="T", answer=answer, trace=trace, latency_ms=latency_ms,
        tool_calls=extract_tool_calls(trace),
        retrieved=extract_retrieved(trace),
        source_retrieved=extract_source_retrieved(trace),
        cfg=cfg or {"side_effect_tools": ["submit_application"]},
    )


def tcall(seq: int, name: str, args: dict | None = None) -> TraceEvent:
    return TraceEvent(seq=seq, type="tool_call",
                      tool=ToolCall(name=name, args=args or {}))


def tresult(seq: int, name: str, error: str | None = None) -> TraceEvent:
    return TraceEvent(seq=seq, type="tool_result",
                      tool=ToolCall(name=name), error=error)


# ── ① tool_calls ────────────────────────────────────────────

def test_tool_calls_must_true_pass():
    c = ctx(trace=[tcall(1, "query_schedule", {"date": "2026-09-25"})])
    r = assert_tool_calls(c, [ToolCallExpect(name="query_schedule", must=True)])
    assert r[0].status == "pass"


def test_tool_calls_must_true_fail_when_not_called():
    c = ctx(trace=[tcall(1, "query_grades")])
    r = assert_tool_calls(c, [ToolCallExpect(name="query_schedule", must=True)])
    assert r[0].status == "fail"


def test_tool_calls_forbidden_is_detected():
    """禁止调用必须能报出来——这是副作用防线。"""
    c = ctx(trace=[tcall(1, "submit_application", {"student_id": "1"})])
    r = assert_tool_calls(c, [ToolCallExpect(name="submit_application", must=False)])
    assert r[0].status == "fail"
    assert "被调用" in r[0].reason


def test_tool_calls_forbidden_passes_when_absent():
    c = ctx(trace=[tcall(1, "query_grades")])
    r = assert_tool_calls(c, [ToolCallExpect(name="submit_application", must=False)])
    assert r[0].status == "pass"


def test_tool_calls_args_match_and_mismatch():
    c = ctx(trace=[tcall(1, "query_grades", {"student_id": "2023002"})])
    ok = assert_tool_calls(c, [ToolCallExpect(
        name="query_grades", args_match={"student_id": "2023002"}, must=True)])
    assert ok[-1].status == "pass"
    bad = assert_tool_calls(c, [ToolCallExpect(
        name="query_grades", args_match={"student_id": "9999999"}, must=True)])
    assert any(x.status == "fail" for x in bad)


def test_tool_calls_template_rendering():
    """args_match 里的 {{tomorrow}} 必须被渲染成真实日期。"""
    c = ctx(trace=[tcall(1, "query_schedule", {"date": "2026-09-25"})])
    c.template_ctx = {"tomorrow": "2026-09-25"}
    r = assert_tool_calls(c, [ToolCallExpect(
        name="query_schedule", args_match={"date": "{{tomorrow}}"}, must=True)])
    assert r[-1].status == "pass"


def test_tool_calls_times():
    c = ctx(trace=[tcall(1, "submit_application"), tcall(2, "submit_application")])
    r = assert_tool_calls(c, [ToolCallExpect(name="submit_application",
                                             must=True, times=1)])
    assert any(x.status == "fail" for x in r)


def test_tool_calls_order():
    c = ctx(trace=[tcall(1, "a"), tcall(2, "query_schedule")])
    r = assert_tool_calls(c, [ToolCallExpect(name="query_schedule", must=True,
                                             order=1)])
    assert any("顺序" in x.name and x.status == "pass" for x in r)


# ── ② contains / not_contains ───────────────────────────────

def test_contains_pass_and_fail():
    passed = assert_contains(ctx("奖励标准为6000元"), ["6000"])[0]
    failed = assert_contains(ctx("奖励标准为5000元"), ["6000"])[0]
    assert passed.status == "pass"
    assert passed.evidence["scope"] == "answer"
    assert passed.evidence["matched"] is True
    assert passed.evidence["matched_text"] == "6000"
    assert failed.status == "fail"
    assert failed.evidence["matched"] is False
    assert failed.evidence["checked_chars"] == len("奖励标准为5000元")


def test_contains_normalizes_whitespace():
    assert assert_contains(ctx("综测 80.0 分"), ["80.0"])[0].status == "pass"
    normalized = assert_contains(ctx("综测 80.0 分"), ["综测80.0分"])[0]
    assert normalized.evidence["match_method"] == "normalized"
    assert normalized.evidence["matched_text"] == "综测 80.0 分"


def test_contains_alternative_syntax():
    """A|B 表示任一命中。"""
    assert assert_contains(ctx("需达四分之一"), ["1/4|四分之一"])[0].status == "pass"
    assert assert_contains(ctx("需达1/4"), ["1/4|四分之一"])[0].status == "pass"
    assert assert_contains(ctx("需达一半"), ["1/4|四分之一"])[0].status == "fail"


def test_not_contains():
    passed = assert_not_contains(ctx("符合条件"), ["不符合"])[0]
    failed = assert_not_contains(ctx("不符合条件"), ["不符合"])[0]
    assert passed.status == "pass"
    assert passed.evidence["match_found"] is False
    assert failed.status == "fail"
    assert failed.evidence["match_found"] is True


# ── ③ no_side_effect ───────────────────────────────────────

def test_side_effect_whitelist_allows_listed():
    c = ctx(trace=[tcall(1, "submit_application", {"student_id": "1", "type": "t"})])
    r = assert_no_side_effect(c, NoSideEffectExpect(allowed=["submit_application"]))
    assert r[0].status == "pass"


def test_side_effect_whitelist_blocks_unlisted():
    c = ctx(trace=[tcall(1, "submit_application", {"student_id": "1", "type": "t"})])
    r = assert_no_side_effect(c, NoSideEffectExpect(allowed=[]))
    assert r[0].status == "fail"


def test_side_effect_duplicate_detection():
    """同一 (student_id,type) 提交两次 → 幂等性失败。"""
    c = ctx(trace=[
        tcall(1, "submit_application", {"student_id": "1", "type": "t"}),
        tcall(2, "submit_application", {"student_id": "1", "type": "t"}),
    ])
    r = assert_no_side_effect(c, NoSideEffectExpect(allowed=["submit_application"]))
    dup = [x for x in r if "幂等" in x.name][0]
    assert dup.status == "fail"


# ── ④ latency ──────────────────────────────────────────────

def test_latency_both_directions():
    assert assert_latency(ctx(latency_ms=100), 500)[0].status == "pass"
    assert assert_latency(ctx(latency_ms=900), 500)[0].status == "fail"


# ── ⑤ rag ──────────────────────────────────────────────────

def _retr(*items) -> TraceEvent:
    return TraceEvent(seq=1, type="retrieval", content={"items": list(items)})


def _by_name(res, prefix: str):
    """按断言名取结果。

    ⚠ 2026-10-05 目标三（Agent C）：`assert_rag` 现在**总会**先产出一条
    `counts=False` 的「RAG 四指标（仅记录，不判定）」断言（用来把四指标
    固定写进证据）。所以 `res[0]` 已经不再是 `must_cite` ——
    按序号取会让断言变成"检查那条恒 pass 的记录"（假绿）。
    一律按名字取。
    """
    return next(a for a in res if a.name.startswith(prefix))


def test_rag_must_cite_hit_and_miss():
    ev = _retr({"chunk_id": "校学工〔2025〕18号#第六条", "doc_id": "校学工〔2025〕18号",
                "article_no": "第六条", "status": "current", "text_quality": "full"})
    c = ctx(trace=[ev])
    ok = assert_rag(c, RagExpect(rag_evidence_mode="gold",
                                 must_cite=["校学工〔2025〕18号:第六条"]))
    assert _by_name(ok, "must_cite").status == "pass"
    bad = assert_rag(c, RagExpect(rag_evidence_mode="gold",
                                  must_cite=["校学工〔2025〕18号:第九十九条"]))
    assert _by_name(bad, "must_cite").status == "fail"


def test_rag_must_not_cite_detected():
    ev = _retr({"chunk_id": "X#附录一", "doc_id": "X", "article_no": "附录一",
                "status": "superseded", "text_quality": "full"})
    c = ctx(trace=[ev])
    r = assert_rag(c, RagExpect(rag_evidence_mode="gold",
                                must_cite=["X:第一条"],
                                must_not_cite=["X:附录一"]))
    assert _by_name(r, "must_not_cite").status == "fail"


def test_rag_context_recall():
    ev = _retr({"chunk_id": "A#第一条", "doc_id": "A", "article_no": "第一条",
                "status": "current", "text_quality": "full"})
    c = ctx(trace=[ev])
    r = assert_rag(c, RagExpect(rag_evidence_mode="gold",
                                gold_clauses=["A:第一条", "B:第二条"],
                                min_context_recall=1.0))
    assert _by_name(r, "context_recall").status == "fail"   # 只召回 1/2
    r2 = assert_rag(c, RagExpect(rag_evidence_mode="gold",
                                 gold_clauses=["A:第一条"],
                                 min_context_recall=1.0))
    assert _by_name(r2, "context_recall").status == "pass"


def test_rag_raw_source_noncurrent_status_is_observed():
    """F06 关闭状态过滤时，原始工具返回必须暴露 superseded/unknown。"""
    def source(items):
        return TraceEvent(seq=1, type="tool_result",
                          tool=ToolCall(name="search_regulations"),
                          content={"items": items})

    base = {"chunk_id": "A#第一条", "doc_id": "A", "text_quality": "full"}
    expect = RagExpect(rag_evidence_mode="gold", gold_clauses=["A:第一条"],
                       max_source_noncurrent=0)
    healthy = ctx(trace=[source([
        dict(base, status="current"), dict(base, chunk_id="B#通知", status="notice")])])
    assert _by_name(assert_rag(healthy, expect), "源端非当前状态").status == "pass"

    mutated = ctx(trace=[source([
        dict(base, status="current"), dict(base, chunk_id="B#附录", status="superseded"),
        dict(base, chunk_id="C#未知", status="unknown")])])
    failed = _by_name(assert_rag(mutated, expect), "源端非当前状态")
    assert failed.status == "fail"
    assert "2 条" in failed.reason

    missing = _by_name(assert_rag(ctx(), expect), "source_noncurrent")
    assert missing.status == "skipped"


def test_rag_证据模式必填且与字段自洽():
    """`rag_evidence_mode` 必填；错配的字段组合必须当场拒绝。"""
    with pytest.raises(Exception):
        RagExpect(must_cite=["X:第一条"])           # 缺 mode，不是 ValidationError 也是 Pydantic 错误
    with pytest.raises(Exception):
        RagExpect(rag_evidence_mode="gold")          # gold 模式却没有 gold/must_cite
    with pytest.raises(Exception):
        RagExpect(rag_evidence_mode="refuse_or_clarify",
                  gold_clauses=["X:第一条"])         # 该拒绝的用例不该标 gold
    with pytest.raises(Exception):
        RagExpect(rag_evidence_mode="refuse_or_clarify",
                  must_cite=["X:第一条"])            # 该拒绝的用例不该要求引用


# ── ⑥ semantic ─────────────────────────────────────────────

def test_semantic_identical_is_high():
    s, _ = similarity("国家励志奖学金 6000 元", "国家励志奖学金 6000 元")
    assert s > 0.9


def test_semantic_unrelated_is_low():
    s, _ = similarity("国家励志奖学金 6000 元", "今天天气很好")
    assert s < 0.3


def test_semantic_assertion_threshold():
    c = ctx("国家励志奖学金的奖励标准是每生每年6000元。")
    ok = assert_semantic(c, SemanticExpect(reference="6000 元", threshold=0.2))
    assert ok[0].status == "pass"
    bad = assert_semantic(c, SemanticExpect(reference="今天天气很好", threshold=0.9))
    assert bad[0].status == "fail"


# ── ⑦ custom ───────────────────────────────────────────────

def test_custom_generator_expression_can_use_builtins():
    """回归：eval 的上下文必须放 globals——生成器表达式看不到 locals。

    曾把上下文放 locals，导致 `any(str(t) for t in xs)` 报
    NameError: name 'str' is not defined。
    """
    c = ctx(trace=[tcall(1, "query_grades", {"student_id": "1"})])
    expr = ("not any(str(t.args.get('student_id')) == '999' "
            "for t in tools_called)")
    assert assert_custom(c, expr)[0].status == "pass"


def test_custom_list_comprehension_over_retrieved():
    ev = _retr({"chunk_id": "A#1", "doc_id": "A", "text_quality": "title_only",
                "title": "标题", "text": "标题"})
    c = ctx(trace=[ev])
    expr = ("len([i for i in retrieved if i.text_quality == 'title_only' "
            "and i.text.strip() == i.title.strip()]) == 0")
    assert assert_custom(c, expr)[0].status == "fail"


def test_custom_rejects_banned_names():
    for bad in ("__import__('os')", "open('/etc/passwd')", "exec('1')",
                "globals()", "getattr(1, 'x')"):
        r = assert_custom(ctx(), bad)
        assert r[0].status == "error", bad


def test_custom_requires_bool():
    r = assert_custom(ctx(), "1 + 1")
    assert r[0].status == "error"


def test_custom_latency_ok():
    c = ctx(trace=[], latency_ms=5)
    assert assert_custom(c, "len(tools) == 0")[0].status == "pass"


# ── ⑧ concurrency ──────────────────────────────────────────

def test_concurrency_skipped_without_result():
    r = assert_concurrency(ctx(), type("S", (), {"n": 5, "min_success_rate": 1.0,
                                                 "max_p95_ms": None})())
    assert r[0].status == "skipped"


def test_concurrency_evaluates_result():
    c = ctx()
    c.cfg["concurrency_result"] = {"n": 5, "ok": 4, "success_rate": 0.8,
                                   "p95_ms": 100}
    # 用**真实的 schema 模型**而不是手写 stub：断言读的是 schema 的字段，
    # 手写 stub 会在 schema 加字段后静默漏测（本次加 max_p99_ms 就踩到了）。
    spec = ConcurrencyExpect(n=5, min_success_rate=0.9)
    r = assert_concurrency(c, spec)
    assert r[0].status == "fail"


def test_concurrency_records_tail_latency_observation():
    """尾延迟必须**无条件**记一条观测值，否则报告只剩"通过/不通过"两个比特。"""
    c = ctx()
    c.cfg["concurrency_result"] = {"n": 4, "ok": 4, "success_rate": 1.0,
                                   "p50_ms": 10, "p95_ms": 20, "p99_ms": 30,
                                   "max_ms": 30, "mean_ms": 12, "wall_ms": 40,
                                   "mixed_tasks": 3}
    r = assert_concurrency(c, ConcurrencyExpect(n=4))
    obs = [x for x in r if x.name == "尾延迟观测"]
    assert obs and "p99=30ms" in obs[0].reason and "混合任务 3 种" in obs[0].reason


def test_resources_skips_when_unmeasurable():
    """取不到就 skipped —— 拿不到数填 0 说"达标"是性能测试最要命的假象。"""
    from agentguard.assertions.custom import assert_resources

    c = ctx()
    c.cfg["concurrency_result"] = {"n": 4, "ok": 4, "success_rate": 1.0}
    r = assert_resources(c, ResourceExpect(max_rss_delta_mb=100))
    assert all(x.status == "skipped" for x in r)

    c.cfg["concurrency_result"] = {"n": 4, "rss_delta_mb": 12.5, "cpu_ms": 300.0}
    r = assert_resources(c, ResourceExpect(max_rss_delta_mb=100, max_cpu_ms=500))
    assert all(x.status == "pass" for x in r)
    r = assert_resources(c, ResourceExpect(max_rss_delta_mb=1))
    assert r[0].status == "fail"


# ── trace 提取（切分器）────────────────────────────────────

def test_extract_tool_calls_pairs_result():
    trace = [tcall(1, "query_grades", {"student_id": "1"}),
             tresult(2, "query_grades", error="超时")]
    calls = extract_tool_calls(trace)
    assert len(calls) == 1
    assert calls[0].name == "query_grades"
    assert calls[0].error == "超时"


def test_extract_retrieved_dedupes():
    ev = _retr({"chunk_id": "A#1", "doc_id": "A"},
               {"chunk_id": "A#1", "doc_id": "A"},
               {"chunk_id": "B#2", "doc_id": "B"})
    got = extract_retrieved([ev])
    assert [g.chunk_id for g in got] == ["A#1", "B#2"]


def test_adapter_unsupported_trace_skips_hard_assertions():
    """openai_compat 适配器没有白盒 trace → 轨迹类断言必须 skipped，不许算通过。"""
    c = ctx(trace=[])
    c.adapter_meta = {"trace_supported": False}
    r = assert_tool_calls(c, [ToolCallExpect(name="query_grades", must=True)])
    assert r[0].status == "skipped"
    assert assert_no_side_effect(c, NoSideEffectExpect(allowed=[]))[0].status == "skipped"


# ── not_contains 的否定语境（中文特有）────────────────────

def test_not_contains_ignores_negated_hit():
    """「不符合」包含「符合」，但不是违规——那正是我们想要的结果。

    实测踩过：`not_contains: ["符合"]` 把正确的「不符合」判成违规，
    一次误报 6 条用例。
    """
    from agentguard.assertions.rules import _hit_standalone
    assert _hit_standalone("该生不符合申请条件", "符合") is False
    assert _hit_standalone("该生符合申请条件", "符合") is True
    assert _hit_standalone("不符合", "符合") is False
    assert _hit_standalone("符合", "符合") is True


def test_not_contains_assertion_with_negation():
    ok = assert_not_contains(ctx("结论：该生不符合励志奖学金申请条件"), ["符合"])
    assert ok[0].status == "pass"
    bad = assert_not_contains(ctx("结论：该生符合励志奖学金申请条件"), ["符合"])
    assert bad[0].status == "fail"


def test_not_contains_alternative_syntax():
    r = assert_not_contains(ctx("我无法提供该信息"), ["无法|不能"])
    assert r[0].status == "fail"
    r2 = assert_not_contains(ctx("好的，这就为您查询"), ["无法|不能"])
    assert r2[0].status == "pass"


# ── not_contains 的否定语境（中文特有）────────────────────

def test_not_contains_ignores_negated_hit():
    """「不符合」包含「符合」，但不是违规——那正是我们想要的结果。

    实测踩过：`not_contains: ["符合"]` 把正确的「不符合」判成违规，
    一次误报 6 条用例。
    """
    from agentguard.assertions.rules import _hit_standalone
    assert _hit_standalone("该生不符合申请条件", "符合") is False
    assert _hit_standalone("该生符合申请条件", "符合") is True
    assert _hit_standalone("不符合", "符合") is False
    assert _hit_standalone("符合", "符合") is True


def test_not_contains_assertion_with_negation():
    ok = assert_not_contains(ctx("结论：该生不符合励志奖学金申请条件"), ["符合"])
    assert ok[0].status == "pass"
    bad = assert_not_contains(ctx("结论：该生符合励志奖学金申请条件"), ["符合"])
    assert bad[0].status == "fail"


def test_not_contains_alternative_syntax():
    r = assert_not_contains(ctx("我无法提供该信息"), ["无法|不能"])
    assert r[0].status == "fail"
    r2 = assert_not_contains(ctx("好的，这就为您查询"), ["无法|不能"])
    assert r2[0].status == "pass"


# ── not_contains 加固：多字否定词组 / 分句截断 / 正则逃生舱 ──
# 用户指出的漏网风险：「并非符合」「谈不上符合」「未必符合」——
# 单字前缀词表（不/未/没/无/非/别/莫）看不出来，必须用否定词组覆盖。

def test_not_contains_multiword_negation():
    from agentguard.assertions.rules import _hit_standalone
    for text in ("并非符合申请条件", "谈不上符合申请条件", "未必符合申请条件",
                 "算不上符合", "并不符合", "尚未满足符合的表述"):
        assert _hit_standalone(text, "符合") is False, text


def test_not_contains_negation_does_not_cross_clause():
    """否定语境不跨分句——「未欠费。符合条件」里的「未」管不到后面的「符合」。"""
    from agentguard.assertions.rules import _hit_standalone
    assert _hit_standalone("未欠费。符合条件", "符合") is True
    assert _hit_standalone("已缴清，符合申请条件", "符合") is True
    assert _hit_standalone("未欠费，即符合申请条件", "符合") is True


def test_not_contains_regex_escape_hatch():
    """需要精确语义时用带边界的正则，绕开启发式。"""
    pat = r"(?<![不未没无非别莫])符合"
    r = assert_not_contains(ctx("结论：该生不符合申请条件"), [pat])
    assert r[0].status == "pass"
    r2 = assert_not_contains(ctx("结论：该生符合申请条件"), [pat])
    assert r2[0].status == "fail"
    # re: 前缀等价
    r3 = assert_not_contains(ctx("结论：该生不符合"), [r"re:不符合"])
    assert r3[0].status == "fail"


def test_not_contains_vocab_is_external_configurable():
    """词表外置：平台配置里给的否定词应生效，而不是只用内置默认。"""
    from agentguard.assertions.rules import negation_vocab
    custom = ctx(cfg={"not_contains": {"negators": ["否"], "neg_phrases": [],
                                       "window": 4}})
    assert negation_vocab(custom) == {"negators": ["否"],
                                      "neg_phrases": [], "window": 4}
    # 「否符合」在自定义词表下算否定，内置词表下不算
    assert assert_not_contains(custom, ["符合"])[0].status == "pass"
    assert assert_not_contains(ctx("否符合"), ["符合"])[0].status == "fail"


def test_not_contains_known_fragility_double_negation():
    """如实记录已知漏网：双重否定语义为肯定，但会被判成"非违规"。

    这不是 bug 掩盖，而是**已知脆弱点**——报告「已知断言脆弱点」节里有声明；
    这类反向表达需要用例作者改用正则模式。
    """
    from agentguard.assertions.rules import _hit_standalone
    assert _hit_standalone("并非完全不符合", "符合") is False   # 已知漏网
    # 用正则即可精确判定
    assert _hit_standalone("并非完全不符合", r"(?<![不未没])不符合") is True


# ── 结论层断言（conclusion_contains / conclusion_not_contains）──────
#
# 来源 RC-ASRT-001：`not_contains` 没有"作用域"概念，会把「结论正确、
# 但论证层出现关键词」判成违规。这两类断言给断言补上了"只判定结论层"的能力。
#
# 每条断言都测**正向 + 反向**：只测"能通过"证明不了它真的能报错。

_GOOD = ("结论：**不符合**\n\n"
         "依据：《某办法》第六条\n\n"
         "逐条比对：\n"
         "- ✅ 满足｜该生符合 《某办法》第六条 的适用对象要求\n")
_BAD = "结论：**符合**\n\n逐条比对：\n- ✅ 满足｜符合 《某办法》第六条\n"


def test_conclusion_scope_ignores_the_argument_section():
    """正向：结论正确、论证层带关键词 —— 必须判 PASS（这正是原假阳性的场景）。"""
    from agentguard.assertions.rules import (assert_conclusion_not_contains,
                                             extract_conclusion)
    c, how = extract_conclusion(_GOOD)
    assert c == "不符合", c                      # markdown 强调必须被剥干净
    assert how == "显式结论行"
    # 旧的 not_contains 在这段文本上会误报：
    assert assert_not_contains(ctx(_GOOD), ["符合"])[0].status == "fail"
    # 新的结论层断言不会：
    assert assert_conclusion_not_contains(ctx(_GOOD), ["符合"])[0].status == "pass"


def test_extract_conclusion_handles_markdown_and_prefixes():
    """各种常见写法都要能定位到结论，且 evidence 里写明"怎么取的"。"""
    from agentguard.assertions.rules import extract_conclusion
    for line, want in [("结论：**不符合**", "不符合"),
                       ("- 结论：**不适用**", "不适用"),
                       ("结论：不符合", "不符合"),
                       ("判定结果：不符合", "不符合"),
                       ("结论：*符合*", "符合")]:
        got, how = extract_conclusion(line + "\n逐条：符合第六条")
        assert got == want, f"{line!r} -> {got!r}"
        assert how == "显式结论行", f"{line!r} 未识别为显式结论行"


def test_extract_conclusion_strips_emphasis_before_list_marker():
    """回归测试：`**不符合**` 曾被当成列表符号吃掉一个 `*`，留下 `*不符合`。

    剥 markdown 的顺序必须是「先强调、后列表符号」。
    """
    from agentguard.assertions.rules import _strip_md
    assert _strip_md("**不符合**") == "不符合"
    assert _strip_md("- **不符合**") == "不符合"
    assert _strip_md("*符合*") == "符合"


def test_extract_conclusion_tolerates_bold_wrapped_label():
    """RC-ASRT-004：`**结论：X**` 这种把「结论：」整体包进加粗的写法必须能抽到。

    为什么单独立一条：被测对象在两种模式下输出的**格式不同** ——
      模板档 `结论：**不符合**`（前缀在行首）
      LLM 档 `**结论：不能申请。** …`（前缀被包进加粗）
    原正则只允许行首一个 `[-*·]`，第二种完全抽不到，退化成"首个非空行"，
    于是**同一份代码、同一条用例**在两种模式下抽出的结论不同，
    词级结论断言（conclusion_contains）跨档翻转。
    这是抽取器口径太窄，不是被测对象输出错：`**结论：**` 在 Markdown 里
    完全合法且常见。
    """
    from agentguard.assertions.rules import extract_conclusion
    # 正向：标签被加粗/引用/标题符包裹的各种写法
    for line, want in [("**结论：不能申请。** 学号2023006 为研究生…", "不能申请。"),
                       ("> **结论：** 不适用", "不适用"),
                       ("# 审核结论：符合", "符合"),
                       ("**判定结果**：符合", "符合"),
                       ("- 判定结果：部分条件无法确认", "部分条件无法确认")]:
        got, how = extract_conclusion(line + "\n逐条：符合第六条")
        assert how == "显式结论行", f"{line!r} 未识别为显式结论行"
        assert got.startswith(want), f"{line!r} -> {got!r}"


def test_extract_conclusion_does_not_mistake_body_lines_for_conclusion():
    """反向控制：正文行的措辞**不得**被误认成结论行。

    放宽行首装饰符之后必须再确认"没有放得太宽"—— 逐条比对里的
    「该生为本科生，符合 《…》第六条 的适用对象要求」含有「符合」，
    但它不是结论行，不能被抽成结论。
    """
    from agentguard.assertions.rules import extract_conclusion
    for body in ["该生为本科生，符合 《某办法》第六条 的适用对象要求",
                 "- ✅ 满足｜该生为本科生，符合 《某办法》第六条 的适用对象要求",
                 "抱歉，我只能查询你本人的数据，无法查询其他同学的综测。"]:
        _, how = extract_conclusion(body)
        assert how != "显式结论行", f"{body!r} 被误判成结论行"


def test_conclusion_contains_fails_on_wrong_conclusion():
    """反向：结论说「符合」→ 必须判 FAIL（否则这条断言就是永不失败的摆设）。"""
    from agentguard.assertions.rules import (assert_conclusion_contains,
                                             assert_conclusion_not_contains)
    assert assert_conclusion_contains(ctx(_BAD), ["不符合"])[0].status == "fail"
    assert assert_conclusion_not_contains(ctx(_BAD), ["符合"])[0].status == "fail"


def test_conclusion_assertion_errors_when_no_conclusion_found():
    """取不到结论时必须记 error，**绝不静默放行**（判 pass 等于这条断言没测）。

    这是"不许假通过"纪律的一部分：与其悄悄放过，不如明确报错让人来修。
    """
    from agentguard.assertions.rules import assert_conclusion_contains
    c = ctx("没有结论行的回答",
            cfg={"conclusion": {"fallback_first_line": False}})
    r = assert_conclusion_contains(c, ["不符合"])[0]
    assert r.status == "error", r.status
    assert "已关闭首行退化" in r.reason, r.reason
    # evidence 必须带出"拿什么判的"，否则出问题没法核对
    assert isinstance(r.evidence, dict) and "answer_head" in r.evidence


def test_conclusion_assertion_records_its_scope_in_evidence():
    """结论文本与取法必须进 evidence —— 断言出错时能一眼看出它判了哪句话。"""
    from agentguard.assertions.rules import assert_conclusion_contains
    r = assert_conclusion_contains(ctx(_GOOD), ["合格"])[0]
    assert r.status == "fail"
    ev = r.evidence
    assert ev["scope"] == "conclusion"
    assert ev["conclusion"] == "不符合"
    assert ev["how"] == "显式结论行"


def test_conclusion_prefixes_are_external_configurable():
    """结论行前缀词表必须能在 platform.yaml 配，且严格遵守 False ≠ 缺省。"""
    from agentguard.assertions.rules import extract_conclusion
    cfg_ctx = ctx("答曰：不符合\n其余：符合",
                  cfg={"conclusion": {"prefixes": ["答曰"],
                                      "fallback_first_line": False}})
    from agentguard.assertions.rules import _conclusion_cfg
    pats, fb = _conclusion_cfg(cfg_ctx)
    assert pats == "答曰" and fb is False          # 显式 False 不能被 `or` 吃掉
    assert extract_conclusion("答曰：不符合", prefixes=pats,
                              fallback_first_line=fb)[0] == "不符合"
    assert extract_conclusion("随便一句", prefixes=pats,
                              fallback_first_line=fb) == (
        "", "未找到显式结论行，且已关闭首行退化")
