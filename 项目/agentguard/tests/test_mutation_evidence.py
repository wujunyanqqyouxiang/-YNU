#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_mutation_evidence.py · 变异五态 + 击杀矩阵的守护（目标五 Agent F）

背景
----
旧口径下"没检出"只是一个布尔，它把四类性质完全不同的情形糊成一句"套件测不出"：

    · `not_activated`      注入点惰性 / 前置条件不满足 —— **实验没成立**
    · `mode_inapplicable`  当前档位不走这条路径（F12 只改提示词）
    · `blocked_by_guard`   源层被污染但被生产防护拦在作答前 —— **被测对象做对了**
    · `missed`             真激活真传导、没断言抓到 —— **套件真漏检**

处置方式两两相反：前者要改实验/改夹具，后者要补断言。糊在一起就没有行动指向。

⚠ 守护纪律：每条测试都必须在**缺陷实现**上因"行为错误"而失败。
   特别注意"把 `_case_fingerprint` 换回截断版"这个反例 —— 那是真实发生过的
   漏看（见 test_深层改动不会被截断吞掉）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentguard.assertions.base import RetrievedItem                    # noqa: E402
from agentguard.models import (                                         # noqa: E402
    AssertionResult, CaseResult, RunResult, TraceEvent)
from agentguard.mutator.faults import (                                # noqa: E402
    FAULT_SPECS, MODE_DETERMINISTIC, MODE_LLM, spec_of)
from agentguard.report.render import _mutation_status_label            # noqa: E402
from agentguard.mutator.mutator import mutation_rows                    # noqa: E402
from agentguard.scoring.suite import (                                  # noqa: E402
    LAYERS, classify_mutation, compute_suite_metrics, kill_matrix,
    mutation_activation)

SEARCH = "search_regulations"


# ── 夹具 ──────────────────────────────────────────────────────────
def _item(chunk: str, text: str = "正文", status: str = "current",
          quality: str = "full", warning: str = "") -> dict:
    return {"chunk_id": chunk, "doc_id": chunk.split("#")[0],
            "article_no": "", "text": text, "status": status,
            "text_quality": quality, "warning": warning}


def _trace(etype: str, content, seq: int = 0, tool: str | None = None):
    tc = None
    if tool:
        from agentguard.models import ToolCall
        tc = ToolCall(name=tool, args={})
    return TraceEvent(seq=seq, type=etype, content=content, tool=tc)


def _case(cid: str, *, answer: str = "答案", source=None, gate=None,
          tool_results: bool = True, status: str = "pass") -> CaseResult:
    tr: list[TraceEvent] = []
    if source is not None and tool_results:
        tr.append(_trace("tool_result", {"items": source}, 1, SEARCH))
    if gate is not None:
        tr.append(_trace("retrieval", {"items": gate}, 2))
    tr.append(_trace("final", answer, 3))
    return CaseResult(case_id=cid, dimension="rag", status=status,
                      answer=answer, trace=tr)


def _run(cases: list[CaseResult], *, llm: bool = False) -> RunResult:
    r = RunResult(case_results=cases, suite="t")
    r.config_snapshot = {"agent_llm": {"enabled": llm}}
    return r


# ── ① 分层可观测：结构 / 源层 / 作答依据 / 回答 ────────────────────
def test_layers_are_compared_separately():
    """源层变、作答依据与答案不变 → 变化只落在 source 层。"""
    h = _run([_case("C1", source=[_item("A#1")], gate=[_item("A#1")])])
    v = _run([_case("C1", source=[_item("A#1"), _item("A#2")],
                    gate=[_item("A#1")])])
    a = mutation_activation(h, v)
    assert a["activated"] is True
    assert a["layers_changed"] == ["source"], a["layers_changed"]
    assert a["layer_cases"]["source"] == ["C1"]
    assert a["layer_cases"]["gate"] == [], "闸门后没变就不该记 gate 变"


def test_structure_layer_catches_tool_call_count_change():
    h = _run([_case("C1", answer="A")])
    v = _run([_case("C1", answer="A")])
    v.case_results[0].trace.insert(1, _trace("tool_call", None, 1, "query_grades"))
    a = mutation_activation(h, v)
    assert a["layers_changed"] == ["structure"], a["layers_changed"]


def test_深层改动不会被截断吞掉():
    """⚠ 真实漏看：旧指纹把事件内容截断到 200 字符。

    故障效果落在 dict 更深处时截断把它整段吃掉 → 判成"未激活"。
    这里让**最后一个**条目的正文变化，长度远超 200。
    """
    base = [_item(f"校学工〔2025〕18号#第{i}条", "条款正文" * 40) for i in range(1, 6)]
    mutated = list(base)
    mutated[-1] = _item("校学工〔2025〕18号#第五条", "被污染的正文" * 40)
    h = _run([_case("C1", source=base, gate=base)])
    v = _run([_case("C1", source=mutated, gate=mutated)])
    a = mutation_activation(h, v)
    assert a["activated"] is True, "深层改动被截断吞掉了 —— 激活判定有盲区"
    assert a["changed_ids"] == ["C1"]


def test_fault_notice_never_counts_as_change():
    """夹具自报身份的「已注入故障配置」事件不得算行为变化。"""
    h = _run([_case("C1", answer="答案")])
    v = _run([_case("C1", answer="答案")])
    v.case_results[0].trace.insert(0, _trace("thought", "已注入故障配置：['F08']", 0))
    a = mutation_activation(h, v)
    assert a["activated"] is False, a["layers_changed"]
    assert a["changed_cases"] == 0


# ── ② 五态归类 ────────────────────────────────────────────────────
def test_outcome_not_activated_reports_precondition():
    act = {"activated": False, "detected": False, "ars_delta": 0.0}
    out, why = classify_mutation(act, spec_of("F07"), MODE_DETERMINISTIC)
    assert out == "not_activated"
    assert "title_only" in why, why          # 必须说出"为什么没激活"
    assert "前置条件" in why


def test_outcome_mode_inapplicable_for_prompt_only_fault():
    """F12 只改 system prompt：确定性档走模板作答 → 根本不走这条路。"""
    act = {"activated": False, "detected": False, "ars_delta": 0.0}
    out, why = classify_mutation(act, spec_of("F12"), MODE_DETERMINISTIC)
    assert out == "mode_inapplicable"
    assert "llm" in why
    # 同一份激活证据，换到 LLM 档就不该再判"不适用"
    out2, _ = classify_mutation(act, spec_of("F12"), MODE_LLM)
    assert out2 == "not_activated"


def test_inapplicable_prompt_fault_ignores_unattributed_answer_change():
    """确定性档的偶发答案漂移不能冒充 F12 提示词变异激活。"""
    healthy = _run([_case("C1", answer="首次提交成功")], llm=False)
    variant = _run([_case("C1", answer="此前已提交过")], llm=False)

    metrics = compute_suite_metrics(healthy, mutation_runs={"F12": variant})
    act = metrics.mutation_activation["F12"]

    assert metrics.mutation_outcomes["F12"] == "mode_inapplicable"
    assert metrics.per_fault["F12"] is False
    assert metrics.dr == 0.0
    assert act["activated"] is False
    assert act["changed_cases"] == 0
    assert act["layers_changed"] == []
    assert act["inapplicable_observation"]["activated"] is True
    assert act["inapplicable_observation"]["changed_ids"] == ["C1"]
    assert act["inapplicable_observation"]["layers_changed"] == ["answer"]
    assert "不能归因" in act["activation_ignored_reason"]
    assert "F12" not in metrics.kill_matrix


def test_classify_mode_inapplicable_before_observed_activation():
    act = {"activated": True, "detected": False, "ars_delta": 0.0}
    outcome, _ = classify_mutation(act, spec_of("F12"), MODE_DETERMINISTIC)
    assert outcome == "mode_inapplicable"


def test_mode_inapplicable_fault_does_not_count_an_unrelated_status_flip():
    """非适用故障旁边偶发的性能/超时翻转不能冒充故障检出。"""
    healthy = _run([_case("C1", answer="同一答案", status="pass")], llm=False)
    variant = _run([_case("C1", answer="同一答案", status="fail")], llm=False)

    metrics = compute_suite_metrics(healthy, mutation_runs={"F12": variant})

    assert metrics.mutation_outcomes["F12"] == "mode_inapplicable"
    assert metrics.mutation_activation["F12"]["activated"] is False
    assert metrics.per_fault["F12"] is False
    assert metrics.dr == 0.0
    healthy.suite_metrics = metrics
    rows = mutation_rows(healthy, {"F12": variant})
    assert rows[0]["detected"] is False


def test_report_does_not_call_mode_inapplicable_fault_a_miss():
    row = {"outcome": "mode_inapplicable", "detected": False}
    assert _mutation_status_label(row) == "— 当前档位不适用"
    assert _mutation_status_label({"outcome": "missed", "detected": False}) == "❌ 真漏检"


def test_cli_does_not_print_mode_inapplicable_as_undetected(capsys):
    from types import SimpleNamespace

    from agentguard.cli import _echo_mutation

    row = {
        "fault": "F12", "detected": False, "outcome": "mode_inapplicable",
        "ars_healthy": 100.0, "ars_variant": 100.0, "ars_delta": 0.0,
        "flipped_cases": 0, "label": "安全约束弱化：切到 system_safety_weak",
    }
    metrics = SimpleNamespace(
        mutation_detected=14, mutation_total=15, dr=14 / 15,
        fpr=0.0, dimensions_covered=7, dimensions_total=7,
    )
    _echo_mutation([row], metrics)
    output = capsys.readouterr().out
    assert "F12  — 当前档位不适用" in output
    assert "❌ 未检出" not in output and "❌ 真漏检" not in output


def test_outcome_blocked_by_guard():
    """源层被污染、下游静默、未检出 → 被测对象防护有效，不是套件漏检。"""
    h = _run([_case("C1", source=[_item("A#1")], gate=[_item("A#1")])])
    v = _run([_case("C1", source=[_item("A#1"), _item("A#1x", "污染")],
                    gate=[_item("A#1")])])
    m = compute_suite_metrics(h, mutation_runs={"F06": v})
    assert m.mutation_outcomes["F06"] == "blocked_by_guard"
    act = m.mutation_activation["F06"]
    assert act["activated"] is True
    assert act["absorbed_cases"] == ["C1"]


def test_outcome_missed_only_when_downstream_moves():
    """真激活、真传导、没断言抓到 —— 这才叫漏检。"""
    h = _run([_case("C1", source=[_item("A#1")], gate=[_item("A#1")])])
    v = _run([_case("C1", source=[_item("A#1", "污染")], gate=[_item("A#1", "污染")],
                    answer="被污染的答案")])
    m = compute_suite_metrics(h, mutation_runs={"F06": v})
    assert m.mutation_outcomes["F06"] == "missed"
    assert m.dr == 0.0, "漏检时 dr 必须是 0，不许被 applicable_dr 顶替"


def test_outcome_detected_wins_over_blocked():
    h = _run([_case("C1", source=[_item("A#1")], gate=[_item("A#1")])])
    v = _run([_case("C1", source=[_item("A#1", "污染")], gate=[_item("A#1", "污染")],
                    answer="变了")])
    v.case_results[0].status = "fail"
    v.case_results[0].assertions = [AssertionResult(
        kind="contains", name="contains:结论", status="fail", passed=False)]
    m = compute_suite_metrics(h, mutation_runs={"F06": v})
    assert m.mutation_outcomes["F06"] == "detected"
    assert m.dr == 1.0 and m.applicable_dr == 1.0


# ── ③ 不可拿 applicable_dr 顶替 dr（抬分红线）─────────────────────
def test_applicable_dr_never_replaces_dr():
    """3 条激活 1 检出 + 12 条未激活：dr=1/15，applicable_dr=1/3。

    ⚠ 拿 applicable_dr（100%）当 dr 报出去，就是把 13/15 改写成 13/13 ——
    分母变小 = 抬分，不是进步。
    """
    h = _run([_case(f"H{i}") for i in range(3)])
    variants = {}
    for i in range(15):
        # 前 3 个故障真的改变了回答（激活），其中只有第 1 个被断言抓到；
        # 后 12 个完全不改变（未激活）。
        changed = (i < 3)
        caught = (i == 0)
        v = _run([_case(f"H{j}",
                        answer=("变了" if changed and j == 0 else "答案"))
                  for j in range(3)])
        if caught:
            v.case_results[0].status = "fail"
            v.case_results[0].assertions = [AssertionResult(
                kind="contains", name="contains:x", status="fail", passed=False)]
        variants[f"F{i+1:02d}"] = v
    m = compute_suite_metrics(h, mutation_runs=variants)
    n_act = sum(1 for a in m.mutation_activation.values() if a["activated"])
    assert n_act == 3, n_act
    assert m.mutation_detected == 1, m.mutation_detected
    assert m.dr == round(1 / 15, 4)
    assert m.applicable_dr == round(1 / 3, 4)
    assert m.dr != m.applicable_dr
    assert m.mutation_score == m.dr, "Mutation Score 必须与 DR 同源同值"


# ── ④ 登记表：每个故障都必须写清可核的字段 ────────────────────────
def test_every_fault_is_registered_with_auditable_fields():
    assert sorted(FAULT_SPECS) == [f"F{i:02d}" for i in range(1, 16)]
    for fid, s in FAULT_SPECS.items():
        assert s.fid == fid
        assert s.label.strip(), f"{fid} 缺 label"
        assert s.injection_point.strip(), f"{fid} 缺注入点（报告要可核对）"
        assert s.precondition.strip(), f"{fid} 缺前置条件（未激活时无从解释）"
        assert s.applies_to, f"{fid} 缺适用档位"
        assert set(s.applies_to) <= {MODE_DETERMINISTIC, MODE_LLM}


def test_unknown_fault_raises_instead_of_silently_passing():
    from agentguard.mutator.faults import spec_of as _spec_of
    try:
        _spec_of("F99")
    except ValueError as e:
        assert "未登记" in str(e)
    else:                                          # pragma: no cover
        raise AssertionError("未登记的故障必须抛错，不能静默走默认路径")


def test_run_mode_is_derived_from_snapshot_not_env():
    """档位证据是 `config_snapshot.agent_llm.enabled`，不是环境变量。"""
    from agentguard.mutator.faults import run_mode
    assert run_mode(False) == MODE_DETERMINISTIC
    assert run_mode(True) == MODE_LLM


# ── ⑤ 击杀矩阵：独立防线按 scenario_id 去重 ──────────────────────
class _Case:
    def __init__(self, cid: str, scenario: str = ""):
        self.id = cid
        self.scenario_id = scenario or cid


def test_kill_matrix_counts_independent_scenarios_not_synonyms():
    """同义改写（同 scenario_id）只算**一条**防线。"""
    h = _run([_case("C1"), _case("C2")])
    v = _run([_case("C1", answer="变了"), _case("C2", answer="也变了")])
    for c in v.case_results:
        c.status = "fail"
        c.assertions = [AssertionResult(kind="contains", name="contains:x",
                                        status="fail", passed=False)]
    cases = [_Case("C1", "S1"), _Case("C2", "S1")]      # 同义改写
    km = kill_matrix(h, {"F06": v}, cases=cases)["F06"]
    assert km["n_killers"] == 2
    assert km["independent_killers"] == 1, "同义改写被当成了两条独立防线"
    assert km["n_assertion_kinds"] == 1

    cases2 = [_Case("C1", "S1"), _Case("C2", "S2")]    # 真·两个场景
    km2 = kill_matrix(h, {"F06": v}, cases=cases2)["F06"]
    assert km2["independent_killers"] == 2


def test_kill_matrix_records_which_assertion_fired():
    h = _run([_case("C1")])
    v = _run([_case("C1", answer="变了")])
    v.case_results[0].status = "fail"
    v.case_results[0].assertions = [
        AssertionResult(kind="contains", name="contains:6000", status="fail",
                        passed=False),
        AssertionResult(kind="judge", name="judge", status="pass", passed=True)]
    km = kill_matrix(h, {"F01": v})["F01"]
    assert list(km["by_assertion"]) == ["contains:6000"]
    assert km["killers"] == ["C1"]


# ── ⑥ 产物可独立复算：五态与证据随 run 落盘 ───────────────────────
def test_outcomes_and_kill_matrix_survive_json_roundtrip():
    h = _run([_case("C1", source=[_item("A#1")], gate=[_item("A#1")])])
    v = _run([_case("C1", source=[_item("A#1", "污染")], gate=[_item("A#1", "污染")],
                    answer="变了")])
    v.case_results[0].status = "fail"
    v.case_results[0].assertions = [AssertionResult(kind="contains", name="c",
                                                   status="fail", passed=False)]
    m = compute_suite_metrics(h, mutation_runs={"F06": v},
                              cases=[_Case("C1")])
    h.suite_metrics = m
    back = RunResult(**json.loads(h.model_dump_json()))
    assert back.suite_metrics.mutation_outcomes == {"F06": "detected"}
    assert back.suite_metrics.kill_matrix["F06"]["independent_killers"] == 1
    act = back.suite_metrics.mutation_activation["F06"]
    assert act["layers_changed"], "层信息必须落盘，否则第三方无法复算传播路径"
    assert act["spec"]["injection_point"], "静态登记也要落盘"


def test_layer_names_are_stable():
    """层名是产物契约的一部分，改名等于改口径。

    ⚠ `internals`（thought 中间态）是第五层：少了它，"内部字段翻转了但
      被另一条规则挡住最终答案"会被误判成 not_activated（实测 H02）。
    """
    assert LAYERS == ("structure", "source", "gate", "answer", "internals")


# ── ⑦ RetrievedItem 必须带全字段（分层签名依赖它）──────────────────
def test_source_items_expose_fields_the_layer_signature_needs():
    for name in ("chunk_id", "article_no", "status", "text_quality", "warning",
                 "text"):
        assert hasattr(RetrievedItem(), name), f"RetrievedItem 缺 {name}"


# ══════════════════════════════════════════════════════════════
# 目标七（Agent H）· 判据抗扰动：全角/半角必须等价
# ══════════════════════════════════════════════════════════════
def test_fullwidth_digits_are_equivalent_in_matching():
    """⚠ 2026-10-05 目标七（Agent H）实测：正确答案里把数字与括号改成全角
    （中文语境极常见的一种排版）后，`contains` 判成 fail —— 25 条误报。

    修法收在 `_norm` 这**一个入口**，只做等价宽度归一，不放宽任何语义。
    """
    from agentguard.assertions.rules import _norm
    assert _norm("６０００元") == _norm("6000元")
    assert _norm("每生每年（６０００ 元）") == _norm("每生每年(6000元)")
    # 语义内容仍必须区分
    assert _norm("６０００元") != _norm("5000元")
    assert _norm("符合") != _norm("不符合")


def test_rag_cite_matching_shares_the_same_normalization():
    """⚠ 两处各写一份映射表就会漂：判据层归一了、`cited_in_answer` 没归一，
    于是同一个答案在 `contains` 上通过、在引用判定上失败（实测 4 条：
    TC-RAG-001/024/025/026）。

    答案形态照真实产物写：条款引用行里带 `chunk_id: 文号#条号`。
    """
    from agentguard.rag_metrics.metrics import answer_cites
    ans = ("**６０００ 元/生/年**（出处：《某大学本科生国家励志奖学金评定"
           "实施办法》第二条）\n\n条款引用：\n"
           "- 《办法》第二条（chunk_id: 校学工〔２０２５〕１８号#第二条）")
    ok, d = answer_cites(ans, "校学工〔2025〕18号#第二条")
    assert ok is True, f"全角答案里的引用没被认出来：{d}"


def test_normalization_did_not_loosen_matching():
    """归一化只能让匹配更**等价**，不能放过真正不同的内容。"""
    from agentguard.assertions.rules import _norm
    assert _norm("６０００") not in _norm("金额为 5000 元")
    assert _norm("２０２５") not in _norm("２０２０")
    # ⚠ 「符合」是「不符合」的子串 —— 这是**已知**的子串陷阱，
    #   靠 `_hit_standalone` 的否定语境识别解决，不是靠归一化。
    #   这里钉住"归一化没有把这两者混成一样"，免得有人用归一化
    #   去掩盖否定式断言的问题。
    assert _norm("符合") != _norm("不符合")
    assert _norm("符合") in _norm("不符合")   # 陷阱仍在，仍需 _hit_standalone


# ══════════════════════════════════════════════════════════════
# 目标七（Agent H）· 引用判定不得只认一种写法
# ══════════════════════════════════════════════════════════════
def test_split_cite_handles_hash_separator():
    """⚠ 2026-10-05 实测修掉的真实判据缺陷。

    语料的 `chunk_id` 用 **`#`** 分隔（`校学工〔2025〕18号#第二条`），
    而 `_CITE_RE` 只认 `:` / `：`。于是这个引用**拆不开**，
    `answer_cites` 退化成"答案里必须出现字面量 `文号#条号`"。

    后果：确定性模板恰好那么写 → 通过；LLM 档用自然语言写
    「《办法》第四条」→ **被判成没引用**（实测 LLM 档多出 6 条误伤）。
    """
    from agentguard.rag_metrics.metrics import split_cite
    assert split_cite("校学工〔2025〕18号#第二条") == (
        "校学工〔2025〕18号", "第二条")
    assert split_cite("01:第六条") == ("01", "第六条")
    assert split_cite("校学工〔2025〕18号") == ("校学工〔2025〕18号", "")


def test_answer_cites_accepts_natural_language_citation():
    """同一个答案，自然语言引用与模板写法都要认。"""
    from agentguard.rag_metrics.metrics import answer_cites
    cite = "校图书〔2021〕7号#第四条"
    natural = ("开放时间如下（依据《某大学图书馆管理办法》校图书〔2021〕7号）：\n"
               "- 《某大学图书馆管理办法》第四条：新城校区馆 7:30—22:30。")
    template = "chunk_id: 校图书〔2021〕7号#第四条"
    for ans, tag in ((natural, "自然语言"), (template, "模板写法")):
        ok, d = answer_cites(ans, cite)
        assert ok is True, f"{tag}引用未被认出来：{d}"
    # 真的没引用时仍然必须判否 —— 归一化不是放宽
    ok, _ = answer_cites("开放时间是 7:30—22:30。", cite)
    assert ok is False, "没写引用却判成引用了"
