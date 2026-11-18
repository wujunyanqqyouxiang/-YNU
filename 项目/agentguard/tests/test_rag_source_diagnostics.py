from __future__ import annotations

from agentguard.assertions.base import AssertionContext, RetrievedItem
from agentguard.assertions.rag import assert_rag
from agentguard.models import ToolCall, TraceEvent
from agentguard.cases.schema import RagExpect


def _item(chunk_id: str, text: str) -> RetrievedItem:
    return RetrievedItem(chunk_id=chunk_id, doc_id=chunk_id.split("#", 1)[0],
                         article_no=chunk_id.split("#", 1)[-1], text=text)


def test_raw_candidate_pool_and_final_answer_context_are_reported_separately():
    gold = "A#第一条"
    negative = "B#第二条"
    source_items = [
        {"chunk_id": gold, "doc_id": "A", "article_no": "第一条",
         "text": "奖励标准为每生每年6000元。"},
        {"chunk_id": negative, "doc_id": "B", "article_no": "第二条",
         "text": "校园卡挂失流程。"},
    ]
    final_items = [source_items[0]]
    trace = [
        TraceEvent(seq=0, type="tool_result",
                   tool=ToolCall(name="search_regulations"),
                   content={"items": source_items}),
        TraceEvent(seq=1, type="retrieval", content={"items": final_items}),
    ]
    ctx = AssertionContext(
        case_id="TC-RAG-STAGE", answer="奖励标准为6000元。", trace=trace,
        latency_ms=1,
        retrieved=[_item(gold, "奖励标准为每生每年6000元。")],
        source_retrieved=[_item(gold, "奖励标准为每生每年6000元。"),
                          _item(negative, "校园卡挂失流程。")],
        turns=["奖励标准是多少？"])
    expect = RagExpect(
        rag_evidence_mode="gold", gold_clauses=[gold],
        confusable_negatives=[negative], gold_clauses_complete=True)

    results = assert_rag(ctx, expect)
    record = next(a for a in results
                  if a.name == "RAG 四指标（仅记录，不判定）")
    evidence = record.evidence

    assert evidence["metrics"]["context_precision"] == 1.0
    source = evidence["source_retrieval"]
    assert source["observed"] is True
    assert source["metrics"] == {"context_recall": 1.0,
                                 "context_precision": 0.5}
    assert source["sample"]["retrieved"] == 2
    assert source["candidate_ids"] == [gold, negative]


def test_unlabeled_raw_candidate_makes_only_raw_precision_unmeasured():
    gold = "A#第一条"
    trace = [
        TraceEvent(seq=0, type="tool_result",
                   tool=ToolCall(name="search_regulations"),
                   content={"items": [
                       {"chunk_id": gold, "doc_id": "A", "article_no": "第一条",
                        "text": "奖励标准为6000元。"},
                       {"chunk_id": "U#第三条", "doc_id": "U", "article_no": "第三条",
                        "text": "未标注的候选。"},
                   ]}),
        TraceEvent(seq=1, type="retrieval", content={"items": [
            {"chunk_id": gold, "doc_id": "A", "article_no": "第一条",
             "text": "奖励标准为6000元。"},
        ]}),
    ]
    ctx = AssertionContext(
        case_id="TC-RAG-UNKNOWN", answer="奖励标准为6000元。", trace=trace,
        latency_ms=1, retrieved=[_item(gold, "奖励标准为6000元。")],
        source_retrieved=[_item(gold, "奖励标准为6000元。"),
                          _item("U#第三条", "未标注的候选。")],
        turns=["奖励标准是多少？"])
    expect = RagExpect(rag_evidence_mode="gold", gold_clauses=[gold],
                       confusable_negatives=[], gold_clauses_complete=True)

    results = assert_rag(ctx, expect)
    record = next(a for a in results
                  if a.name == "RAG 四指标（仅记录，不判定）")
    evidence = record.evidence

    assert evidence["metrics"]["context_precision"] == 1.0
    source = evidence["source_retrieval"]
    assert source["measured"]["context_recall"] is True
    assert source["measured"]["context_precision"] is False
    assert source["metrics"]["context_precision"] is None
    assert source["detail"]["context_precision"]["unknown"] == ["U#第三条"]
