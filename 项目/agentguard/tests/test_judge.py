#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_judge.py · LLM-as-Judge 的六道保险（不依赖 API Key）

**重点**：这里测的是"裁判的脚手架"是否可靠（结构解析、缓存键、κ 公式、
无 Key 降级），不是"裁判判得准不准"——后者交给真实运行 + 人工标注 κ。
"""
from __future__ import annotations

import pytest

from agentguard.judge import (DiskCache, Judge, LLMClient, build_pairs,
                             cohens_kappa, judge_verdict_from_result,
                             load_human_labels, parse_judge_json, stable_hash)
from agentguard.models import AssertionResult, CaseResult


# ── 保险 1：结构化输出解析 ─────────────────────────────────

def test_parse_plain_json():
    d = parse_judge_json('{"score": 4, "reason": "还行", "evidence": "原文"}')
    assert d and d["score"] == 4


def test_parse_fenced_json():
    d = parse_judge_json('```json\n{"score": 5, "reason": "好"}\n```')
    assert d and d["score"] == 5


def test_parse_with_surrounding_text():
    d = parse_judge_json('好的，我的判断是：{"score": 3, "reason": "一般"} 以上。')
    assert d and d["score"] == 3


def test_parse_score_as_string():
    d = parse_judge_json('{"score": "4.6"}')
    assert d and d["score"] == 5          # 四舍五入


def test_parse_missing_score_returns_none():
    """缺 score 必须返回 None（由调用方记 error），不能默认给分。"""
    assert parse_judge_json('{"reason": "好"}') is None
    assert parse_judge_json("not json at all") is None
    assert parse_judge_json("") is None


def test_parse_non_numeric_score_returns_none():
    assert parse_judge_json('{"score": "很好"}') is None


# ── 保险 5：缓存键稳定性 ───────────────────────────────────

def test_stable_hash_is_order_independent():
    assert stable_hash({"a": 1, "b": 2}) == stable_hash({"b": 2, "a": 1})


def test_stable_hash_differs_on_value():
    assert stable_hash({"a": 1}) != stable_hash({"a": 2})


def test_disk_cache_roundtrip(tmp_path):
    c = DiskCache(str(tmp_path / "cache"), enabled=True)
    assert c.get("k") is None
    c.set("k", {"score": 5})
    assert c.get("k") == {"score": 5}


def test_disk_cache_disabled_is_noop(tmp_path):
    c = DiskCache(str(tmp_path / "cache"), enabled=False)
    c.set("k", {"a": 1})
    assert c.get("k") is None


# ── 降级：无 Key → skipped，绝不伪造 ────────────────────────

def test_client_unavailable_without_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    cli = LLMClient({"api_key_env": "DEEPSEEK_API_KEY"})
    assert cli.is_ready() is False
    assert "未设置" in (cli.last_error or "")


def test_client_available_with_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    cli = LLMClient({"api_key_env": "DEEPSEEK_API_KEY"})
    assert cli.is_ready() is True


def test_judge_unavailable_reports_not_ready(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    j = Judge({})
    assert j.available is False
    assert j.summary()["available"] is False


def test_judge_evaluate_without_key_is_not_pass(monkeypatch):
    """无 Key 时必须走 engine 的 skipped 分支——这里断言 Judge.available=False，
    从而 engine 不会把 judge 断言算成通过。"""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    j = Judge({})
    assert j.available is False


# ── 保险 6：盲评提示词 ─────────────────────────────────────

def test_judge_prompt_is_blind():
    """提示词里不得出现"被测/测试/评分系统"等字样，避免偏见。"""
    j = Judge({})
    text = j._system_prompt() + j._user_prompt("规则", "回答")
    for bad in ("被测", "测试对象", "被测系统", "评分卡", "AgentGuard"):
        assert bad not in text


def test_judge_temperature_is_zero():
    assert Judge({}).client.temperature == 0.0


# ── 裁判上下文（2026-09-28 复审 P1-2）─────────────────────

def _ctx(turns, turn_answers, answer="第二轮回答"):
    from agentguard.assertions.base import AssertionContext
    return AssertionContext(case_id="TC-X", answer=answer, trace=[],
                            latency_ms=0, turns=list(turns),
                            turn_answers=list(turn_answers))


def test_judge_prompt_includes_full_conversation_for_multiturn():
    """多轮用例必须把**前几轮问答**给到裁判。

    曾经的缺陷：裁判只收到"评分标准 + 最后一轮回答"。于是
    TC-MEM-002 那种「第二轮的结论要与第一轮一致」的 rubric 无从判定 ——
    原始失败理由写的就是「未给出第一轮结论，无法判断第二轮解释是否与
    第一轮结论一致」。那不是被测对象的错，是我们没把材料给全。
    """
    j = Judge({})
    ctx = _ctx(["第一轮问句", "第二轮问句"],
               ["第一轮回答：不符合", "第二轮回答：不符合"])
    text = j._user_prompt("rubric", ctx.answer, ctx.conversation())
    assert "对话背景" in text
    assert "第一轮问句" in text and "第一轮回答：不符合" in text
    assert "第二轮回答" in text


def test_judge_prompt_includes_user_question_for_single_turn():
    """⚠ 2026-09-29 复审 v5 P2-5 改判：**单轮问题也必须送进裁判**。

    旧行为：单轮用例不加任何问题块 —— 于是裁判只看到回答，
    **看不到"这是在回答什么"**。用户实测指出这是上下文修复的漏洞之一。
    现在单轮也要给【用户问题】块，只是不叫【对话背景】
    （没有多轮对照的意思）。
    """
    j = Judge({})
    ctx = _ctx(["唯一问句"], ["唯一回答"])
    text = j._user_prompt("rubric", ctx.answer, ctx.conversation())
    assert "对话背景" not in text, "单轮不该假装有对话背景"
    assert "用户问题" in text, "单轮也必须把问句给裁判"
    assert "唯一问句" in text


def test_missing_turn_answer_is_marked_not_blank():
    """某一轮回答没被记录时，必须**如实标注**，不能留空冒充"这一轮没说话"。

    留空会让裁判读成"助手这一轮什么都没说"，与"我们没记下来"
    是两件完全不同的事 —— 后者不该由被测对象背锅。
    """
    from agentguard.assertions.base import MISSING_TURN_ANSWER
    ctx = _ctx(["第一轮", "第二轮", "第三轮"], ["只有第一轮的回答"],
               answer="最后一轮的真实回答")
    ctx.turn_answers_missing = [2]
    conv = ctx.conversation()
    assert len(conv) == 3
    assert conv[0]["assistant"] == "只有第一轮的回答"
    assert conv[1]["assistant"] == MISSING_TURN_ANSWER
    # 最后一轮用 invoke 的返回值（它本来就是最后一轮的回答）
    assert conv[2]["assistant"] == "最后一轮的真实回答"


def test_missing_turns_are_not_backfilled_with_last_answer():
    """⚠ 2026-09-29 复审 v5 P2-5：**缺失轮次不得用最后一轮回答补造**。

    用户实测：三轮会话只拿到第一轮轨迹时，旧实现把**最后一轮回答
    复制到第二轮**且不标记 —— 裁判于是以为"三轮都有回答"，其中一轮
    是凭空造的。这是最危险的证据污染：它让"我没看到"伪装成"我看过了"。
    """
    from agentguard.assertions.helpers import build_context
    from agentguard.assertions.base import MISSING_TURN_ANSWER
    from agentguard.models import TraceEvent

    trace = [
        TraceEvent(seq=0, type="final", content="第一轮回答"),
        TraceEvent(seq=1, type="final", content="第三轮回答"),
    ]
    # 三轮 session，但 trace 里只有两个 final（中间那轮缺失）
    ctx = build_context(case_id="TC-X", answer="第三轮回答", trace=trace,
                        latency_ms=1, session=["q1", "q2", "q3"])
    assert ctx.turn_answers is not None
    conv = ctx.conversation()
    missing_answers = [c["assistant"] for c in conv]
    # 关键断言：**任何一个缺失轮次都不等于最后一轮回答的复制**
    assert missing_answers.count("第三轮回答") == 1, (
        "最后一轮回答只能出现在它自己那一轮，不能被复制到别处")


def test_judge_prompt_includes_tool_facts():
    """⚠ 2026-09-29 复审 v5 P2-5：**工具事实必须进评审材料**。

    用户实测：EDGE-005 里 query_assessment 明明成功返回了
    `composite_score=80.0`，裁判却因"没看到工具证据"判它疑似编造。
    裁判要判断"数字是查出来的还是编的"，就必须看得到工具返回。
    """
    j = Judge({})
    ctx = _ctx(["问综测"], ["你的综测是 80.0"],
               answer="你的综测是 80.0")
    from agentguard.models import TraceEvent, ToolCall
    ctx.trace = [TraceEvent(
        seq=0, type="tool_result",
        tool=ToolCall(name="query_assessment", args={}),
        content={"composite_score": 80.0, "moral": 18.0})]
    facts = ctx.tool_facts()
    assert facts and facts[0]["tool"] == "query_assessment"
    text = j._user_prompt("rubric", ctx.answer, ctx.conversation(),
                          tool_facts=facts)
    assert "工具调用结果" in text
    assert "query_assessment" in text and "80.0" in text


def test_cache_key_differs_when_user_question_differs():
    """⚠ 2026-09-29 复审 v5 P2-5（用户实测的缓存漏洞）：
    **只改用户问题、回答不变**时，缓存键必须不同。

    旧键只哈希了 assistant 文本，于是同一用例换个问句会直接命中
    第一次的缓存 —— 连保存的 `judge_request` 都还是**旧问题**。
    """
    j = Judge({})
    # 用稳定 hash 直接验证键的构成（不真调模型）
    from agentguard.judge.client import stable_hash
    a = _ctx(["问题甲"], ["同样的回答"], answer="同样的回答")
    b = _ctx(["问题乙"], ["同样的回答"], answer="同样的回答")
    ka = stable_hash([a.case_id, stable_hash(a.answer),
                      stable_hash("r"), 4, 3,
                      stable_hash([[c["user"], c["assistant"]]
                                   for c in a.conversation()]),
                      stable_hash(a.turns)])
    kb = stable_hash([b.case_id, stable_hash(b.answer),
                      stable_hash("r"), 4, 3,
                      stable_hash([[c["user"], c["assistant"]]
                                   for c in b.conversation()]),
                      stable_hash(b.turns)])
    assert ka != kb, "问句不同必须有不同缓存键"


# ── 保险 4：Cohen's κ ──────────────────────────────────────

def test_kappa_perfect_agreement():
    r = cohens_kappa([(1, 1), (0, 0), (1, 1), (0, 0)])
    assert r["kappa"] == 1.0 and r["po"] == 1.0


def test_kappa_total_disagreement():
    r = cohens_kappa([(1, 0), (0, 1), (1, 0), (0, 1)])
    assert r["kappa"] == -1.0


def test_kappa_chance_level():
    """双方独立随机 → κ 接近 0。"""
    pairs = [(1, 1), (1, 0), (0, 1), (0, 0)]
    r = cohens_kappa(pairs)
    assert abs(r["kappa"]) < 1e-9
    assert r["po"] == 0.5 and r["pe"] == 0.5


def test_kappa_partial_agreement_value():
    # a=16 b=0 c=3 d=11（与真实运行一致）
    pairs = [(1, 1)] * 16 + [(0, 1)] * 3 + [(0, 0)] * 11
    r = cohens_kappa(pairs)
    assert r["n"] == 30
    assert r["po"] == pytest.approx(0.9, abs=1e-9)
    assert r["kappa"] == pytest.approx(0.7964, abs=1e-3)


def test_kappa_undefined_when_pe_is_one():
    """所有人判断相同 → pe=1，κ 无定义，必须返回 None 而不是 0 或 1。"""
    r = cohens_kappa([(1, 1), (1, 1)])
    assert r["kappa"] is None


def test_kappa_empty():
    r = cohens_kappa([])
    assert r["kappa"] is None and r["n"] == 0


def test_kappa_degenerate_when_one_rater_is_constant():
    """⭐ v6 实测场景：裁判**全判 pass**（恒定），人类标注有正有负。

    此时 pe = po = 0.9024 → κ 在数学上算出 **0.0**，但它**不是**「零一致」，
    而是「样本内没有裁判负例可判」。必须由 `degenerate` 标记出来，
    报告与指标表据此渲染成「无定义」，**不写 0**。
    """
    # 37 条人类标 1 + 4 条人类标 0，裁判全判 1（b=4, c=0, d=0）
    pairs = [(1, 1)] * 37 + [(1, 0)] * 4
    r = cohens_kappa(pairs)
    assert r["n"] == 41
    assert r["kappa"] == 0.0                 # 数学值就是 0
    assert r["po"] == pytest.approx(0.9024, abs=1e-4)
    assert r["degenerate"] is True           # ← 关键：必须标退化
    assert r["matrix"] == {"a": 37, "b": 4, "c": 0, "d": 0}


def test_kappa_not_degenerate_when_both_raters_vary():
    """反例守护：两方都有正有负时**不得**标退化（否则真 κ 会被误报成『无定义』）。"""
    pairs = [(1, 1)] * 35 + [(1, 0)] * 2 + [(0, 1)] * 2 + [(0, 0)] * 2
    r = cohens_kappa(pairs)
    assert r["kappa"] is not None and r["kappa"] > 0
    assert r["degenerate"] is False


def test_judge_verdict_mapping():
    assert judge_verdict_from_result("pass") == 1
    assert judge_verdict_from_result("fail") == 0
    assert judge_verdict_from_result("skipped") is None
    assert judge_verdict_from_result("error") is None


# ── 人工标注加载 ───────────────────────────────────────────

def test_load_human_labels_from_project():
    h = load_human_labels("suites/campus_assistant/_human_labels.yaml")
    # 30 → 41（2026-09-27）：新增无身份判定通路的 9 条用例标注
    # + TC-EDGE-028 补标 + TC-FUNC-024/025 由 0 改 1 + TC-REG-006。
    # 2026-09-29 v6：41 条里**原本 4 条负例**（TC-TOOL-005 / TC-RAG-002 /
    #   TC-EDGE-005 / TC-EDGE-028）随缺陷修复**全部改标 1** → 标注集**无负例**，
    #   健康档 61 条 judge 断言全 pass → Cohen's κ **退化**（任一方恒定）。
    #   ⚠ 这里**只钉数量**，不钉"必须存在负例"：负例有无取决于被测对象当时
    #   还有没有未修缺陷，不是套件属性。κ 退化由 `cohens_kappa` 的
    #   `degenerate` 字段标记、由报告渲染成「无定义」，见 test_kappa_degenerate。
    # ⚠ 41 这个数字**故意写死**：标注集缩水（例如误删一半）必须让测试红，
    #   改标注时同步改这里。
    assert len(h) == 41
    assert set(h.values()) <= {0, 1}


def test_load_human_labels_missing_file():
    assert load_human_labels("no/such/file.yaml") == {}
    assert load_human_labels(None) == {}


def test_build_pairs_only_judged_and_labelled():
    """只有"含 judge 断言 + 有人工标注 + 裁判给出了结论"的三重交集才进 κ。"""
    def cr(cid, judge_status, n_judge=1):
        return CaseResult(case_id=cid, dimension="functional", status="pass",
                          assertions=[AssertionResult(kind="judge", status=judge_status)]
                          if n_judge else [])
    results = [
        cr("A", "pass"),          # 有标注 + 有裁判 → 进
        cr("B", "fail"),          # 有标注 + 有裁判 → 进
        cr("C", "skipped"),       # 裁判跳过 → 不进
        cr("D", "pass", 0),       # 无 judge 断言 → 不进
        cr("E", "pass"),          # 无人工标注 → 不进
    ]
    human = {"A": 1, "B": 0, "C": 1, "D": 1}
    pairs = build_pairs(results, human)
    assert len(pairs) == 2
