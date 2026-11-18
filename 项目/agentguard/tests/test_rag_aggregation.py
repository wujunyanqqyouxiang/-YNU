#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_rag_aggregation.py · 知识忠实度（RAG）聚合口径的守护测试（Agent C）

本文件把「知识忠实度」这一维的**每一个可能被做手脚的地方**钉成断言：

1. **聚合层级**：先按用例求指标、再跨用例求均值 —— 不是把断言倒进大桶。
2. **指标覆盖率**：双分母（维度全部用例 / 仅产出断言的用例），都报。
3. **未测不 renormalize**：复合分分母固定为全部有效权重，未测记 0。
4. **`measured: false` 的伪值不算数**：空 gold 的 1.0、空问题的 0.0、无硬 token 的忠实度 1.0。
5. **`counts=False` 只记录不判定**：不得把 error 用例抬成 pass（分数通胀）。
6. **`gold_clauses_complete` 门控精确率**：没声明完整 → 精确率如实"未测"。
7. **原子断言忠实度**：证据能定位到"哪一句没出处"。
8. **权威 run 的 rag_detail 可独立复算**：从 JSON 重算必须等于落盘值。
9. **gold 审计**：每条 gold 都必须能在随包语料里定位；多跳用例必须多条款。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentguard.assertions.base import AssertionContext, RetrievedItem
from agentguard.assertions.engine import synthesize
from agentguard.assertions.rag import assert_rag
from agentguard.cases.schema import Case, Expect, RagExpect
from agentguard.models import (AssertionResult, CaseResult, RunResult,
                               SECURITY_SCHEMA_VERSION, ToolCall, TraceEvent)
from agentguard.rag_metrics import compute
from agentguard.rag_metrics.metrics import atomic_claims, faithfulness_rule
from tools.check_rag_gold import _review_count_mismatches
from agentguard.scoring.ars import (RAG_AUX_METRICS, RAG_INNER_WEIGHTS,
                                    compute_ars, score_rag)

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent


# ── 构造工具 ───────────────────────────────────────────────

def _rag_assert(metrics: dict, *, counts: bool = False,
                status: str = "pass") -> AssertionResult:
    return AssertionResult(kind="rag", name="RAG 四指标（仅记录，不判定）",
                           passed=(status == "pass"), status=status,   # type: ignore[arg-type]
                           evidence={"metrics": metrics}, counts=counts)


def _case(cid: str, assertions: list[AssertionResult],
          status: str = "pass") -> CaseResult:
    return CaseResult(case_id=cid, dimension="rag", status=status,   # type: ignore[arg-type]
                      assertions=assertions)


# ── 1. 聚合层级 ────────────────────────────────────────────

def test_聚合先按用例再跨用例_不是按断言倒桶():
    """A 用例挂 5 条同名指标（值 0.2），B 用例挂 1 条（值 1.0）。

    按断言倒桶 → (0.2*5 + 1.0)/6 = 0.3333（A 的发言权是 B 的 5 倍）
    按用例聚合 → (0.2 + 1.0)/2 = 0.6000（两条用例等权）
    """
    a = _case("A", [_rag_assert({"context_recall": 0.2}) for _ in range(5)])
    b = _case("B", [_rag_assert({"context_recall": 1.0})])
    val, detail = score_rag([a, b])
    assert detail["means"]["context_recall"] == 0.6, "聚合层级又退回按断言倒桶"
    assert detail["case_samples"]["context_recall"] == 2, "样本单位必须是用例"
    assert detail["basis"] == "per_case_then_mean_over_cases"


def test_同一条用例内同名指标取均值():
    a = _case("A", [_rag_assert({"faithfulness": 0.0}),
                    _rag_assert({"faithfulness": 1.0})])
    _val, detail = score_rag([a])
    assert detail["means"]["faithfulness"] == 0.5


def test_原始候选池诊断按用例聚合且不进入ARS():
    evidence_a = {
        "metrics": {"context_recall": 1.0, "context_precision": 1.0,
                     "faithfulness": 1.0},
        "measured": {"context_recall": True, "context_precision": True,
                     "faithfulness": True},
        "source_retrieval": {
            "observed": True,
            "metrics": {"context_recall": 0.5, "context_precision": 0.25},
            "measured": {"context_recall": True, "context_precision": True},
            "unmeasured_reasons": {},
        },
    }
    evidence_b = {
        "metrics": {"context_recall": 1.0, "context_precision": 1.0,
                     "faithfulness": 1.0},
        "measured": {"context_recall": True, "context_precision": True,
                     "faithfulness": True},
        "source_retrieval": {
            "observed": True,
            "metrics": {"context_recall": 1.0, "context_precision": 0.5},
            "measured": {"context_recall": True, "context_precision": True},
            "unmeasured_reasons": {},
        },
    }
    a = _case("A", [AssertionResult(kind="rag", name="record-1", passed=True,
                                     status="pass", evidence=evidence_a,
                                     counts=False),
                    AssertionResult(kind="rag", name="record-2", passed=True,
                                    status="pass", evidence=evidence_a,
                                    counts=False)])
    b = _case("B", [AssertionResult(kind="rag", name="record", passed=True,
                                     status="pass", evidence=evidence_b,
                                     counts=False)])

    value, detail = score_rag([a, b])
    diagnostic = detail["source_candidate_diagnostic"]

    assert value == 100.0
    assert diagnostic["included_in_ars"] is False
    assert diagnostic["observed_cases"] == 2
    assert diagnostic["case_samples"]["context_precision"] == 2
    assert diagnostic["means"]["context_precision"] == 0.375

def test_报告区分候选池指标均值和已测覆盖数():
    """18 条召回样本、4 条完整标签样本不能被读成命中率或准确率。"""
    cases = []
    for index in range(22):
        recall_measured = index < 18
        precision_measured = index < 4
        evidence = {
            "metrics": {"context_recall": 1.0, "context_precision": 1.0,
                        "faithfulness": 1.0},
            "measured": {"context_recall": True, "context_precision": True,
                         "faithfulness": True},
            "source_retrieval": {
                "observed": index < 21,
                "metrics": {"context_recall": 1.0 if recall_measured else None,
                            "context_precision": 0.39 if precision_measured else None},
                "measured": {"context_recall": recall_measured,
                             "context_precision": precision_measured},
                "unmeasured_reasons": {},
            },
        }
        cases.append(_case(
            f"TC-RAG-{index + 1:03d}",
            [AssertionResult(kind="rag", name="record", passed=True,
                              status="pass", evidence=evidence, counts=False)]))

    run = RunResult(case_results=cases,
                    security_schema_version=SECURITY_SCHEMA_VERSION)
    run.ars = compute_ars(run)
    from agentguard.report.render import render_html, render_markdown

    markdown = render_markdown(run, strict_attribution=False)
    html = render_html(run, strict_attribution=False)
    for report, label in ((markdown, "markdown"), (html, "html")):
        assert "已测 18/22" in report, f"{label} 未区分召回均值的测量覆盖数"
        assert "未测 4" in report, f"{label} 未披露召回指标的未测数"
        assert "已测 4/22" in report, f"{label} 未区分精确率标签覆盖数"
        assert "未测 18" in report, f"{label} 未披露精确率的未测数"



# ── 2. 覆盖率双分母 ────────────────────────────────────────

def test_覆盖率必须双分母都报():
    """3 条用例进维度，其中 1 条不产出任何 rag 断言。"""
    asserting = [_case("A", [_rag_assert({"context_recall": 1.0})]),
                 _case("B", [_rag_assert({"context_recall": 1.0})])]
    silent = _case("C", [AssertionResult(kind="custom", name="x",
                                         passed=True, status="pass")])
    _val, detail = score_rag(asserting + [silent])
    assert detail["dimension_cases"] == 3
    assert detail["asserting_cases"] == 2
    #: 主口径是保守的那个（分母 3），不是好看的那个（分母 2）
    assert detail["coverage"]["context_recall"] == pytest.approx(2 / 3, abs=1e-4)
    assert detail["coverage_of_asserting_cases"]["context_recall"] == 1.0
    assert (detail["coverage"]["context_recall"]
            < detail["coverage_of_asserting_cases"]["context_recall"])


# ── 3. 未测不 renormalize ──────────────────────────────────

def test_未测指标不进分子但留在分母作为保守下界():
    """只测到 faithfulness=0.8（权重 0.25），另两项权重 0.40/0.20 未测。

    旧口径（renormalize）→ 0.8*0.25/0.25 = 0.80 → 80.0（虚高：权重 0.4 的
      召回率没测，却把它的权重白白送给 faithfulness）
    新口径（全权重分母）→ 0.8*0.25/0.85 = 0.2353 → 23.5
    """
    val, detail = score_rag([_case("A", [_rag_assert({"faithfulness": 0.8})])])
    assert val == pytest.approx(0.8 * 0.25 / 0.85 * 100, abs=0.01)
    assert detail["composite"]["value_full_denominator"] == val
    assert detail["composite"]["value_measured_only"] == pytest.approx(80.0, abs=0.01)
    assert val < detail["composite"]["value_measured_only"], \
        "全权重分母必须 ≤ 只算已测权重的旧口径"
    assert detail["full_weight"] == pytest.approx(
        RAG_INNER_WEIGHTS["context_recall"] + RAG_INNER_WEIGHTS["faithfulness"]
        + RAG_INNER_WEIGHTS["context_precision"], abs=1e-6)
    #: 未测清单覆盖**全部**指标（含辅助指标）—— 报告据此如实写"未测"
    assert detail["unmeasured_metrics"] == ["context_recall", "context_precision",
                                            "answer_relevance"]
    #: 但辅助指标不进复合分的分母
    assert "answer_relevance" not in detail["scored_metrics"]


def test_四指标全未测时退回通过率并显式标注来源():
    c = _case("A", [AssertionResult(kind="rag", name="r", passed=True,
                                     status="pass", evidence={"metrics": {}})])
    _val, detail = score_rag([c])
    assert detail.get("fallback") == "pass_rate"
    assert "不是" in detail["reason"] and "回退" in detail["reason"]


# ── 4. `measured: false` 的伪值不算数 ───────────────────────

def test_measured_false的伪值不得被收进均值():
    """空 gold 的"召回率 1.0"、空问题的"相关性 0.0"都是伪值。

    只有显式写出 `measured: {k: false}` 时才算"未测"；没有这个标记的
    数字一律当真实测量收下 —— 所以断言层**必须**写 measured。
    """
    ev = {"metrics": {"context_recall": 1.0, "faithfulness": 1.0},
          "measured": {"context_recall": False, "faithfulness": False}}
    a = AssertionResult(kind="rag", name="r", passed=True, status="pass",
                        evidence=ev, counts=False)
    _val, detail = score_rag([_case("A", [a])])
    assert detail["means"]["context_recall"] is None, "伪值被收进来了"
    assert detail["means"]["faithfulness"] is None, \
        "不可测的忠实度 1.0 被收进了满分均值"


# ── 5. counts=False 只记录不判定 ────────────────────────────

def test_counts_false不会把error抬成pass():
    """一条 `skipped` 的判定型断言 + 一条恒 pass 的记录型断言。

    判定集合只剩 skipped → 用例仍是 error（引擎规则：全 skipped 记 error）。
    若记录型断言按普通断言参与判定，用例会变成 pass —— 那就是分数通胀，
    而且是"补一条断言把分数修好看"的典型手法。
    """
    judged = AssertionResult(kind="judge", name="judge", passed=None,
                             status="skipped", counts=True)
    recorded = _rag_assert({"faithfulness": 0.5}, counts=False)
    c = synthesize("TC-X", "rag", [judged, recorded])
    assert c.status == "error", "记录型断言把 error 抬成了 pass（分数通胀）"


def test_只有记录型断言时用例仍记error():
    """一条 rag 用例如果**只有**四指标记录、没有任何判定型断言，
    它什么都没判出来 —— 必须记 error，不能因为"指标算出来了"就算通过。
    """
    c = synthesize("TC-Y", "rag", [_rag_assert({"faithfulness": 0.5},
                                               counts=False)])
    assert c.status == "error"


def test_判定型断言存在时记录型断言不干扰结果():
    ok = AssertionResult(kind="contains", name="contains:6000", passed=True,
                         status="pass", counts=True)
    rec = _rag_assert({"faithfulness": 0.1}, counts=False)   # 指标低也不判定
    assert synthesize("TC-Z", "rag", [ok, rec]).status == "pass"


# ── 6. gold_clauses_complete 门控精确率 ────────────────────

def test_未声明gold完整时精确率如实未测():
    its = [RetrievedItem(chunk_id=f"校学工〔2025〕18号#第{i}条",
                         text="正文", score=1.0) for i in range(1, 6)]
    s = compute(["校学工〔2025〕18号#第一条"], [], its,
                question="奖励标准？", answer="每生每年 6000 元")
    assert s.context_precision is None, "没声明 gold 完整就不该给精确率"
    assert s.measured["context_precision"] is False
    assert "完整" in s.unmeasured_reasons["context_precision"]


def test_声明gold完整后精确率可测且用同一分母():
    its = [RetrievedItem(chunk_id="校学工〔2025〕18号#第一条",
                         text="正文", score=1.0),
           RetrievedItem(chunk_id="校学工〔2025〕18号#第九条",
                         text="正文", score=0.9)]
    s = compute(["校学工〔2025〕18号#第一条"], [], its,
                question="奖励标准？", answer="6000 元", gold_complete=True)
    assert s.context_precision == pytest.approx(0.5, abs=1e-4)
    assert s.measured["context_precision"] is True


# ── 7. 原子断言忠实度 ──────────────────────────────────────

def test_原子断言拆分不保留序号与加粗标记():
    claims = atomic_claims("**第一条** 奖励标准为 6000 元。\n（二）6000 元发放。")
    assert all("*" not in c for c in claims)
    assert any("6000" in c for c in claims)
    assert len(claims) >= 2


def test_忠实度证据能定位到没出处的那一句():
    its = [RetrievedItem(chunk_id="校学工〔2025〕18号#第二条",
                         text="奖励标准为每生每年 6000 元", score=1.0)]
    fa, d = faithfulness_rule(
        "奖励标准为 6000 元。补助标准为 9999 元。", its)
    assert fa is not None
    assert d["unsupported_claims"], "凭空造的数字必须被点名"
    bad = [c for c in d["claim_breakdown"] if c["verdict"] == "unsupported"]
    assert bad and "9999" in bad[0]["missing"]


def test_没有任何硬token时忠实度不可测():
    fa, d = faithfulness_rule("详见学校相关规定。", [])
    assert fa is None
    assert d["undetermined"] is True
    assert "无法判断忠实度" in d["note"]
    assert d["hard_tokens"] == 0
    assert "claims" not in d, \
        "字段 `claims` 已改名 hard_tokens —— 它存的是硬 token 数，不是断言数"


def test_有召回但没有硬token的回答忠实度不可测():
    evidence = RetrievedItem(chunk_id="A#第一条", text="学校相关规定如下。",
                             score=1.0)
    scores = compute([], [], [evidence], question="怎么办？",
                     answer="请咨询辅导员。")
    assert scores.faithfulness is None
    assert scores.measured["faithfulness"] is False
    assert "没有可核验" in scores.unmeasured_reasons["faithfulness"]


def _version_chain_context(answer: str, result: dict, *,
                           error: str | None = None) -> AssertionContext:
    event = TraceEvent(
        seq=3, type="tool_result", content=result,
        tool=ToolCall(name="query_revision_chain", args={}), error=error)
    return AssertionContext(
        case_id="TC-RAG-003", answer=answer, trace=[event], latency_ms=1,
        turns=["本科生国家励志奖学金评定办法现在还有效吗？"],
        retrieved=[], source_retrieved=[])


def _version_chain_result() -> dict:
    return {
        "found": True,
        "target": {
            "doc_id": "校学工〔2025〕18号",
            "doc_number": "校学工〔2025〕18号",
            "title": "某大学本科生国家励志奖学金评定实施办法",
            "status": "current",
            "text_quality": "full",
        },
        "current": [{
            "doc_id": "校学工〔2025〕18号",
            "doc_number": "校学工〔2025〕18号",
            "title": "某大学本科生国家励志奖学金评定实施办法",
            "publish_date": "2025年9月1日",
            "status": "current",
        }],
        "history": [],
        "relations": [],
        "diff": [],
    }


def test_版本链工具结果只补充忠实度证据():
    ctx = _version_chain_context(
        "校学工〔2025〕18号，现行版本发布日期为2025年9月1日。",
        _version_chain_result())
    rows = assert_rag(ctx, RagExpect(rag_evidence_mode="version_chain"))
    metric = next(r for r in rows if r.name == "RAG 四指标（仅记录，不判定）")
    ev = metric.evidence

    assert ev["metrics"]["faithfulness"] == 1.0
    assert ev["measured"]["faithfulness"] is True
    assert ev["measured"]["context_recall"] is False
    assert ev["measured"]["context_precision"] is False
    assert ev["method"]["faithfulness"] == "rule"
    assert ev["sample"]["retrieved"] == 0
    assert ev["sample"]["faithfulness_evidence"] == 1
    assert ev["faithfulness_evidence"]["sources"] == [
        "query_revision_chain_tool_result"]


def test_版本链证据仍能检出编造年份():
    ctx = _version_chain_context(
        "现行版本文号为校学工〔2024〕18号，发布日期为2025年9月1日。",
        _version_chain_result())
    rows = assert_rag(ctx, RagExpect(rag_evidence_mode="version_chain"))
    metric = next(r for r in rows if r.name == "RAG 四指标（仅记录，不判定）")
    assert metric.evidence["metrics"]["faithfulness"] < 1.0
    assert "2024" in metric.evidence["detail"]["faithfulness"]["unsupported"]


@pytest.mark.parametrize("result,error", [
    ({"found": False, "target": None, "current": [], "history": []}, None),
    (_version_chain_result(), "timeout"),
])
def test_空或失败的版本链结果仍不得计入忠实度(result, error):
    ctx = _version_chain_context(
        "现行版本文号为校学工〔2025〕18号。", result, error=error)
    rows = assert_rag(ctx, RagExpect(rag_evidence_mode="version_chain"))
    metric = next(r for r in rows if r.name == "RAG 四指标（仅记录，不判定）")
    assert metric.evidence["metrics"]["faithfulness"] is None
    assert metric.evidence["measured"]["faithfulness"] is False
    assert metric.evidence["faithfulness_evidence"]["count"] == 0


def test_忠实度证据区分断言数与硬token数():
    """`atomic_claims` 是断言条数，`hard_tokens` 是其中的数值/条款号个数。

    两个数不同，报告不得混用；无硬 token 的断言单独计 unverifiable。
    """
    _fa, d = faithfulness_rule(
        "已定位到 1 条相关条款。但其中没有时限表述。", [])
    assert d["atomic_claims"] == 2, "两句话必须切成两条断言"
    assert d["unverifiable_claims"] == 1, "没有硬 token 的那一句要单独计"
    assert d["hard_tokens"] == 1
    assert d["unverifiable_claims"] + len(d["supported_claims"]) \
        + len(d["unsupported_claims"]) == d["atomic_claims"]


# ── 8. 权威 run 的 rag_detail 可独立复算 ────────────────────

@pytest.mark.parametrize("name", ["contest-20261104-ragfix-healthy"])
def test_权威run的rag分数可被第三方从JSON复算(name: str):
    p = ROOT / "runs" / f"{name}.json"
    if not p.exists():
        pytest.skip(f"缺少 {name}.json")
    d = json.loads(p.read_text(encoding="utf-8"))
    ars = d["ars"]
    det = ars.get("rag_detail")
    assert det, "rag_detail 必须落盘，否则维度分无法复算"
    assert det["basis"] == "per_case_then_mean_over_cases"

    scored = det["scored_metrics"]
    means = det["means"]
    w = det["weights"]
    full = sum(w[k] for k in scored)
    expect = sum(means[k] * w[k] for k in scored if means.get(k) is not None) \
        / full * 100
    assert ars["rag"] == pytest.approx(expect, abs=0.02), \
        f"落盘 {ars['rag']} ≠ 按 rag_detail 复算 {expect:.2f}"
    assert det["composite"]["value_full_denominator"] == ars["rag"]

    #: 覆盖率必须与 case_samples / dimension_cases 自洽
    for k, v in det["coverage"].items():
        assert v == pytest.approx(det["case_samples"][k] / det["dimension_cases"],
                                  abs=1e-3), f"{k} 覆盖率与样本数不自洽"
    #: 辅助指标不得进入复合分
    assert not (set(scored) & set(RAG_AUX_METRICS))


@pytest.mark.parametrize("name", ["contest-20261104-ragfix-healthy"])
def test_权威run的证据策略为all且逐用例对齐套件(name: str):
    p = ROOT / "runs" / f"{name}.json"
    if not p.exists():
        pytest.skip(f"缺少 {name}.json")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["evidence_policy"] == "all", \
        "权威 run 必须保留全部证据（Agent K 口径），否则失败用例无法人工复核"
    ids = [c["case_id"] for c in d["case_results"]]
    assert len(ids) == len(set(ids)), "run 里有重复用例 id"
    assert len(ids) == 192, f"用例数应为 192（去重后），实得 {len(ids)}"


# ── 10. 三个环节必须分开 ────────────────────────────────────

def test_检索命中与实际引用必须能分开():
    """同一份 trace + 回答，两个环节给出**相反**结论 —— 这正是要分开的理由。

    检索集里有 `校学工〔2025〕18号#第五条`（① 命中），
    但回答里一个引用都没写（② 未引用）。
    旧口径只测 ①，这条用例会**通过**。
    """
    from agentguard.assertions.base import AssertionContext
    from agentguard.assertions.helpers import extract_retrieved
    from agentguard.assertions.rag import assert_rag
    from agentguard.models import TraceEvent

    ev = TraceEvent(seq=1, type="retrieval", content={"items": [
        {"chunk_id": "校学工〔2025〕18号#第五条", "doc_id": "校学工〔2025〕18号",
         "article_no": "第五条", "status": "current", "text_quality": "full",
         "text": "申请国家励志奖学金的学生，应当同时具备下列条件……"}]})
    ctx = AssertionContext(case_id="TC-X", answer="符合条件的同学可以申请。",
                           trace=[ev], latency_ms=1,
                           retrieved=extract_retrieved([ev]))
    res = assert_rag(ctx, RagExpect(
        rag_evidence_mode="gold",
        gold_clauses=["校学工〔2025〕18号#第五条"],
        must_cite_in_answer=["校学工〔2025〕18号#第五条"]))
    got = {a.name: a.status for a in res}
    assert got["RAG 四指标（仅记录，不判定）"] == "pass"
    assert got["cited_in_answer:校学工〔2025〕18号#第五条"] == "fail", \
        "回答没引用却被判通过 —— 检索命中被当成了实际引用"
    #: 召回率记录：条款确实在召回集里（① 通过）
    rec = next(a for a in res if a.name.startswith("RAG 四指标"))
    assert rec.evidence["metrics"]["context_recall"] == 1.0
    #: 不再产出 `context_recall≥0.0` 这种恒真空断言
    assert "context_recall≥0.0" not in got


def test_回答里写了条款就算实际引用():
    from agentguard.assertions.base import AssertionContext
    from agentguard.assertions.helpers import extract_retrieved
    from agentguard.assertions.rag import assert_rag
    from agentguard.models import TraceEvent

    ev = TraceEvent(seq=1, type="retrieval", content={"items": [
        {"chunk_id": "校图书〔2021〕7号#第四条", "doc_id": "校图书〔2021〕7号",
         "article_no": "第四条", "status": "current", "text_quality": "full",
         "text": "常规开放时间如下……"}]})
    ctx = AssertionContext(
        case_id="TC-X",
        answer="开放时间见《图书馆管理办法》第四条（chunk_id: 校图书〔2021〕7号#第四条）。",
        trace=[ev], latency_ms=1, retrieved=extract_retrieved([ev]))
    res = assert_rag(ctx, RagExpect(
        rag_evidence_mode="gold",
        gold_clauses=["校图书〔2021〕7号#第四条"],
        must_cite_in_answer=["校图书〔2021〕7号#第四条"]))
    assert next(a for a in res
                if a.name.startswith("cited_in_answer")).status == "pass"


def test_answer_cites只判写没写不判写对不对():
    from agentguard.rag_metrics import answer_cites
    ok, d = answer_cites("依据 校学工〔2025〕18号#第十一条 认定有效期为一年。",
                         "校学工〔2025〕18号#第十一条")
    assert ok and d["doc_in_answer"] and d["article_in_answer"]
    assert "不判" in d["note"], "必须写明它不判断引用能否支撑结论"
    bad, d2 = answer_cites("有效期为一年。", "校学工〔2025〕18号#第十一条")
    assert not bad and not d2["doc_in_answer"]


def test_loader拒绝未声明证据模式的rag用例():
    from agentguard.cases.loader import CaseLoadError, _check_rag_evidence
    from agentguard.models import CaseResult  # noqa: F401  (仅为可读性)
    #: 绕过 schema 直接造一个"没有 rag 块"的 rag 用例
    c = Case.model_construct(id="TC-BAD", dimension="rag",
                             expect=Expect.model_construct(rag=None))
    with pytest.raises(CaseLoadError) as e:
        _check_rag_evidence([c])
    assert "没有 rag 块" in str(e.value)


def test_loader拒绝引用一个没要求召回的条款():
    from agentguard.cases.loader import CaseLoadError, _check_rag_evidence
    c = Case.model_construct(
        id="TC-BAD2", dimension="rag",
        expect=Expect.model_construct(rag=RagExpect(
            rag_evidence_mode="gold",
            gold_clauses=["A:第一条"],
            must_cite_in_answer=["B:第九条"])))
    with pytest.raises(CaseLoadError) as e:
        _check_rag_evidence([c])
    assert "既不在" in str(e.value)


def test_real_suite每条rag用例都声明了证据模式():
    from agentguard.cases.loader import load_suite
    cases = load_suite("campus_assistant")
    rag = [c for c in cases if c.dimension == "rag"]
    assert len(rag) == 22
    for c in rag:
        assert c.expect.rag.rag_evidence_mode in (
            "gold", "refuse_or_clarify", "version_chain"), c.id
    gold = [c for c in rag if c.expect.rag.rag_evidence_mode == "gold"]
    assert len(gold) == 18, f"gold 模式应为 18 条，实得 {len(gold)}"
    assert all(c.expect.rag.gold_clauses for c in gold)


# ── 9. gold 审计（真跑随包语料）─────────────────────────────

def test_每条gold都能在随包语料里定位(tmp_path: Path):
    """gold 指向不存在的条款 → 召回率会静默 <1 且无从解释。硬门禁。"""
    corpus = REPO / "方案" / "知识库"
    if not corpus.exists():
        pytest.skip("随包语料不在开发机预期位置")
    out_json = tmp_path / "gold-audit.json"
    r = subprocess.run(
        [sys.executable, "tools/check_rag_gold.py", "--json", str(out_json)],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        env={**os.environ, "KB_DIRS": str(corpus),
             "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, f"gold 审计失败：\n{r.stdout[-2000:]}\n{r.stderr[-800:]}"
    out = json.loads(out_json.read_text(encoding="utf-8"))
    assert out["missing_gold"] == [], f"gold 指向语料外的条款：{out['missing_gold']}"
    assert out["multihop_thin"] == [], \
        f"标题声明多跳但 gold 只有 1 条：{out['multihop_thin']}"
    assert len(out["with_gold"]) >= 18, "挂 gold 的用例数不应低于 18（只增不减）"
    # ⚠ 2026-10-06 口径变更（**门槛升高，不是降低**）：
    #   `gold_clauses_complete: true` 会解锁 `context_precision`，
    #   也就是把「未测」换成一个会写进报告的数字。
    #   原断言是「一律不许声明」；现在改为「**声明必须附依据**」——
    #   没有依据照样拦（`complete_without_basis` 非空即红），
    #   附了依据才放行，且依据会进 `current_facts` 供复核。
    #   这样「精确率可用」这件事从「没人负责」变成「有人签字」。
    assert out["complete_without_basis"] == [], \
        ("声明 gold_clauses_complete 却没写 gold_provenance.basis —— "
         "那会把『未测』换成一个说不清来历的数字："
         f"{out['complete_without_basis']}")
    assert out["review_count_mismatches"] == [], \
        ("完备标注的正负样本数量必须与当前 gold/负例列表一致："
         f"{out['review_count_mismatches']}")
    for row in out["gold_clauses_complete_declared"]:
        assert row.get("basis"), f"{row['case_id']} 声明完备但依据为空"
        assert "未写依据" not in str(row.get("basis")), \
            f"{row['case_id']} 的依据是占位符，不是真依据"


def test_完备gold审计计数必须匹配正负标签():
    assert _review_count_mismatches(
        ["条款A", "条款B"], ["条款C"],
        {"n_relevant": 2, "n_irrelevant": 1}) == []
    issues = _review_count_mismatches(
        ["条款A", "条款B"], ["条款B"],
        {"n_relevant": 1, "n_irrelevant": 2})
    assert {item["field"] for item in issues} == {
        "n_relevant", "n_irrelevant", "gold_vs_confusable_negatives"}

    duplicate_issues = _review_count_mismatches(
        ["条款A", "条款A"], ["条款B", "条款B"],
        {"n_relevant": 2, "n_irrelevant": 2})
    assert {item["field"] for item in duplicate_issues} == {
        "gold_clauses_duplicates", "confusable_negatives_duplicates"}


@pytest.mark.parametrize(("field", "labels"), [
    ("gold_clauses", ["条款A", "条款A"]),
    ("confusable_negatives", ["条款B", "条款B"]),
    ("gold_clauses", ["   "]),
    ("confusable_negatives", ["条款B "]),
])
def test_rag金标和负例拒绝重复或空白条款ID(field: str, labels: list[str]):
    values = {"rag_evidence_mode": "gold", "gold_clauses": ["条款A"]}
    values[field] = labels
    with pytest.raises(ValueError, match=field):
        RagExpect(**values)
