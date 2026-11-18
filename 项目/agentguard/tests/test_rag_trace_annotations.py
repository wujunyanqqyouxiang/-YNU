from __future__ import annotations

from pathlib import Path

import pytest

from tools.build_gold_complete import TraceEvidenceError, extract_trace_candidates
from tools.build_rag_trace_review_queue import build_review_package, _review_key
from tools.merge_rag_trace_review_labels import (
    MergeInputError, build_reviewed_candidate_copy, merge_review_labels,
)


def _event(seq: int, event_type: str, tool: str | None = None,
           content=None, args=None, error=None):
    return {
        "seq": seq,
        "type": event_type,
        "tool": ({"name": tool, "args": args or {}} if tool else None),
        "content": content,
        "error": error,
    }


def _item(chunk_id: str, text: str, score: float = 0.8):
    return {"chunk_id": chunk_id, "doc_id": chunk_id.split("#")[0],
            "article_no": chunk_id.split("#")[-1], "text": text,
            "status": "current", "text_quality": "full", "score": score}


def _run(trace, *, policy="all"):
    return {
        "run_id": "trace-test",
        "evidence_policy": policy,
        "case_results": [{"case_id": "TC-RAG-TRACE", "dimension": "rag",
                           "turns": ["第一问", "追问"], "trace": trace}],
    }


def test_extracts_raw_tool_result_and_ignores_filtered_final_context():
    trace = [
        _event(0, "thought", content="route"),
        _event(1, "tool_call", "search_regulations",
               args={"query": "第一问关键词"}),
        _event(2, "tool_call", "search_regulations",
               args={"query": "第一问关键词", "top_k": 2}),
        _event(3, "tool_result", "search_regulations", content={
            "query": "第一问关键词",
            "items": [_item("A#第一条", "候选 A 原文"),
                      _item("B#第二条", "候选 B 原文")]}),
        _event(4, "retrieval", content={"items": [_item("A#第一条", "最终上下文 A")]}),
        _event(5, "tool_call", "search_regulations",
               args={"query": "追问关键词"}),
        _event(6, "tool_call", "search_regulations",
               args={"query": "追问关键词", "top_k": 2}),
        _event(7, "tool_result", "search_regulations", content={
            "query": "追问关键词",
            "items": [_item("A#第一条", "后一次返回 A"),
                      _item("C#第三条", "候选 C 原文")]}),
        _event(8, "tool_result", "search_companion_knowledge",
               content={"items": [_item("X#不应导出", "另一个工具")]})
    ]

    result = extract_trace_candidates(_run(trace))["TC-RAG-TRACE"]
    candidates = result["candidates"]

    assert result["status"] == "observed"
    assert [x["chunk_id"] for x in candidates] == [
        "A#第一条", "B#第二条", "C#第三条"]
    assert candidates[0]["text"] == "候选 A 原文"
    assert candidates[0]["occurrences"] == [
        {"call_seq": 2, "call_seqs": [1, 2], "result_seq": 3,
         "query": "第一问关键词", "tool_rank": 1},
        {"call_seq": 6, "call_seqs": [5, 6], "result_seq": 7,
         "query": "追问关键词", "tool_rank": 1},
    ]
    assert "最终上下文 A" not in [x["text"] for x in candidates]


def test_empty_tool_result_is_distinct_from_not_called():
    empty = [_event(0, "thought"),
             _event(1, "tool_call", "search_regulations", args={"query": "q"}),
             _event(2, "tool_result", "search_regulations", content={"items": []})]
    not_called = [_event(0, "thought", content="不需要检索"),
                  _event(1, "final", content="请补充问题")]

    empty_result = extract_trace_candidates(_run(empty))["TC-RAG-TRACE"]
    no_call = extract_trace_candidates(_run(not_called))["TC-RAG-TRACE"]

    assert empty_result["status"] == "observed"
    assert empty_result["candidates"] == []
    assert no_call["status"] == "not_called"


@pytest.mark.parametrize("policy", ["failed", "none", None])
def test_rejects_non_full_evidence_policy(policy):
    with pytest.raises(TraceEvidenceError, match="evidence_policy=all"):
        extract_trace_candidates(_run([_event(0, "thought")], policy=policy))


def test_rejects_missing_trace_even_when_policy_claims_all():
    run = _run([])
    with pytest.raises(TraceEvidenceError, match="trace 缺失或为空"):
        extract_trace_candidates(run)


def test_rejects_unpaired_search_call_as_possible_truncation():
    trace = [_event(0, "tool_call", "search_regulations", args={"query": "q"})]
    with pytest.raises(TraceEvidenceError, match="没有对应结果"):
        extract_trace_candidates(_run(trace))


def test_rejects_candidate_missing_chunk_id_instead_of_silently_dropping_it():
    trace = [_event(0, "tool_call", "search_regulations", args={"query": "q"}),
             _event(1, "tool_result", "search_regulations",
                    content={"items": [{"text": "unidentifiable"}]})]
    with pytest.raises(TraceEvidenceError, match="缺少 chunk_id"):
        extract_trace_candidates(_run(trace))


def test_review_queue_uses_current_yaml_precedence_and_hides_label_metadata():
    candidates = [
        {"source_run_id": "run-1", "case_id": "TC-RAG-001", "question": "Q?",
         "chunk_id": "A#1", "candidate_status": "current",
         "tool_result_status": "observed", "candidate_text_status": "present",
         "text_quality": "full", "title": "Doc A", "candidate_text": "Text A",
         "rank": "1", "score": "100", "is_current_gold": "yes"},
        {"source_run_id": "run-1", "case_id": "TC-RAG-001", "question": "Q?",
         "chunk_id": "B#2", "candidate_status": "current",
         "tool_result_status": "observed", "candidate_text_status": "present",
         "text_quality": "full", "title": "Doc B", "candidate_text": "Text B",
         "rank": "2", "score": "50", "is_current_gold": "no"},
        {"source_run_id": "run-1", "case_id": "TC-RAG-001", "question": "Q?",
         "chunk_id": "C#3", "candidate_status": "current",
         "tool_result_status": "observed", "candidate_text_status": "present",
         "text_quality": "full", "title": "Doc C", "candidate_text": "Text C",
         "rank": "3", "score": "30", "is_current_gold": "no"},
        {"source_run_id": "run-1", "case_id": "TC-RAG-001", "question": "Q?",
         "chunk_id": "D#4", "candidate_status": "current",
         "tool_result_status": "observed", "candidate_text_status": "title_only_empty",
         "text_quality": "title_only", "title": "Doc D", "candidate_text": "",
         "rank": "4", "score": "10", "is_current_gold": "no"},
        {"source_run_id": "run-1", "case_id": "TC-RAG-003", "question": "Q3",
         "chunk_id": "", "candidate_status": "", "tool_result_status": "not_called",
         "candidate_text_status": "", "text_quality": "", "title": "",
         "candidate_text": "", "rank": "", "score": "", "is_current_gold": ""},
    ]
    current = {("TC-RAG-001", "A#1"): "yes",
               ("TC-RAG-001", "B#2"): "no"}
    legacy = {("TC-RAG-001", "A#1"): "no",  # conflict: current YAML wins
              ("TC-RAG-001", "B#2"): "no",
              ("TC-RAG-001", "C#3"): "yes"}  # history only: send to review

    queue, manifest = build_review_package(candidates, current, legacy)
    assert len(queue) == 2
    assert all(row["relevant"] == "" and row["annotator_id"] == ""
               for row in queue)
    assert set(queue[0]) == {
        "review_key", "question", "document_title", "candidate_text_status",
        "candidate_text", "relevant", "annotator_id", "note"}
    assert all("rank" not in row and "score" not in row for row in queue)
    assert all("case_id" not in row and "chunk_id" not in row
               and "source_reference" not in row and "is_current_gold" not in row
               for row in queue)
    assert manifest["actual_trace_candidates"] == 4
    assert manifest["non_candidate_status_rows"] == 1
    assert manifest["current_yaml_labels_on_trace"] == 2
    assert manifest["current_legacy_conflicts"] == 1
    assert manifest["legacy_only_recheck"] == 1
    assert manifest["unlabeled_without_history"] == 1
    assert manifest["review_rows_by_internal_status"] == {
        "legacy_only": 1, "unlabeled": 1}
    by_ref = {item["chunk_id"]: item for item in manifest["items"]}
    assert by_ref["C#3"]["legacy_label_internal_only"] == "yes"
    assert by_ref["D#4"]["legacy_label_internal_only"] is None


def test_review_key_changes_when_evidence_text_changes():
    row = {"case_id": "TC-RAG-001", "question": "Q?", "chunk_id": "A#1",
           "candidate_status": "current", "tool_result_status": "observed",
           "candidate_text_status": "present", "candidate_text": "Text A"}
    first, _ = build_review_package([row], {}, {})
    changed = dict(row, candidate_text="Text A changed")
    second, _ = build_review_package([changed], {}, {})
    assert first[0]["review_key"] != second[0]["review_key"]


def test_review_package_rejects_duplicate_trace_candidates():
    row = {"case_id": "TC-RAG-001", "question": "Q?", "chunk_id": "A#1",
           "candidate_status": "current", "tool_result_status": "observed",
           "candidate_text_status": "present", "candidate_text": "Text A"}
    with pytest.raises(ValueError, match="出现多行"):
        build_review_package([row, dict(row)], {}, {})



def _merge_fixture():
    candidates = []
    for chunk_id, title, body in [
        ("A#1", "Current gold", "Current YAML source"),
        ("B#2", "Consensus candidate", "Body B"),
        ("C#3", "Disputed candidate", "Body C"),
        ("D#4", "Legacy-only candidate", "Body D"),
    ]:
        candidates.append({
            "source_run_id": "run-merge-test", "case_id": "TC-RAG-MERGE",
            "question": "Q?", "chunk_id": chunk_id,
            "candidate_status": "current", "tool_result_status": "observed",
            "candidate_text_status": "present", "text_quality": "full",
            "title": title, "candidate_text": body, "rank": "1", "score": "1",
            "is_current_gold": "", "relevant": "",
        })
    status = {
        "source_run_id": "run-merge-test", "case_id": "TC-RAG-NOCALL",
        "question": "No call", "chunk_id": "", "candidate_status": "",
        "tool_result_status": "not_called", "candidate_text_status": "",
        "text_quality": "", "title": "", "candidate_text": "", "rank": "",
        "score": "", "is_current_gold": "", "relevant": "",
    }
    current = {("TC-RAG-MERGE", "A#1"): "yes"}
    legacy = {("TC-RAG-MERGE", "D#4"): "no"}
    queue, manifest = build_review_package(candidates + [status], current, legacy)
    by_chunk = {item["chunk_id"]: item["review_key"] for item in manifest["items"]}
    return candidates + [status], queue, manifest, current, by_chunk


def _reviewer_rows(queue, reviewer_id, labels_by_key):
    result = []
    for source in queue:
        row = dict(source)
        row["relevant"] = labels_by_key.get(source["review_key"], "")
        row["annotator_id"] = reviewer_id
        row["note"] = ""
        result.append(row)
    return result


def test_merge_uses_consensus_and_adjudication_but_preserves_unknowns_and_yaml_precedence():
    source, queue, manifest, current, by_chunk = _merge_fixture()
    a = _reviewer_rows(queue, "reviewer-A", {
        by_chunk["B#2"]: "yes", by_chunk["C#3"]: "no",
    })
    b = _reviewer_rows(queue, "reviewer-B", {
        by_chunk["B#2"]: "yes", by_chunk["C#3"]: "yes",
    })
    adjudications = [{"review_key": by_chunk["C#3"], "adjudicated": "no",
                      "adjudicator_id": "reviewer-C", "note": "逐条核对问题要点"}]

    merged, reviewers = merge_review_labels(queue, a, b, adjudications)
    output, summary = build_reviewed_candidate_copy(
        source, queue, manifest, current, merged)
    output_by_chunk = {row["chunk_id"]: row for row in output if row["candidate_status"] == "current"}

    assert reviewers == {"A": "reviewer-A", "B": "reviewer-B"}
    assert output_by_chunk["A#1"]["relevant"] == "yes"  # current YAML remains authoritative
    assert output_by_chunk["B#2"]["relevant"] == "yes"  # two-person consensus
    assert output_by_chunk["C#3"]["relevant"] == "no"   # third-party adjudication
    assert output_by_chunk["D#4"]["relevant"] == ""      # old label is not reused
    assert output[-1]["relevant"] == ""                    # not_called is not a candidate
    assert summary["current_yaml_labels_applied"] == 1
    assert summary["human_consensus_labels"] == 1
    assert summary["human_adjudicated_labels"] == 1
    assert summary["unresolved_review_rows"] == 1
    assert summary["all_candidates_labeled"] is False
    assert all(not row["relevant"] for row in source)  # source objects are untouched


def test_review_summary_reports_paired_interrater_agreement_not_adjudicated_labels():
    source, queue, manifest, current, by_chunk = _merge_fixture()
    a = _reviewer_rows(queue, "reviewer-A", {
        by_chunk["B#2"]: "yes", by_chunk["C#3"]: "no",
    })
    b = _reviewer_rows(queue, "reviewer-B", {
        by_chunk["B#2"]: "yes", by_chunk["C#3"]: "yes",
    })
    adjudications = [{"review_key": by_chunk["C#3"], "adjudicated": "no",
                      "adjudicator_id": "reviewer-C", "note": "checked"}]
    merged, _ = merge_review_labels(queue, a, b, adjudications)
    _, summary = build_reviewed_candidate_copy(
        source, queue, manifest, current, merged)

    agreement = summary["interrater_agreement"]
    assert agreement["review_rows"] == 3
    assert agreement["paired_labeled_rows"] == 2
    assert agreement["incomplete_pairs"] == 1
    assert agreement["pair_coverage"] == 0.6667
    assert agreement["reviewer_a_counts"] == {"yes": 1, "no": 1, "blank": 1}
    assert agreement["reviewer_b_counts"] == {"yes": 2, "no": 0, "blank": 1}
    assert agreement["confusion_matrix"] == {
        "A_yes_B_yes": 1, "A_yes_B_no": 0,
        "A_no_B_yes": 1, "A_no_B_no": 0,
    }
    assert agreement["observed_agreement"] == 0.5
    assert agreement["expected_agreement"] == 0.5
    assert agreement["cohen_kappa"] == 0.0
    assert agreement["undefined_reason"] is None


def test_review_summary_marks_kappa_undefined_for_no_pairs_and_single_category():
    source, queue, manifest, current, _ = _merge_fixture()
    blank_a = _reviewer_rows(queue, "reviewer-A", {})
    blank_b = _reviewer_rows(queue, "reviewer-B", {})
    merged, _ = merge_review_labels(queue, blank_a, blank_b)
    _, blank_summary = build_reviewed_candidate_copy(
        source, queue, manifest, current, merged)
    blank_agreement = blank_summary["interrater_agreement"]
    assert blank_agreement["paired_labeled_rows"] == 0
    assert blank_agreement["observed_agreement"] is None
    assert blank_agreement["cohen_kappa"] is None
    assert blank_agreement["undefined_reason"] == "no_complete_pairs"

    all_yes = {row["review_key"]: "yes" for row in queue}
    yes_a = _reviewer_rows(queue, "reviewer-A", all_yes)
    yes_b = _reviewer_rows(queue, "reviewer-B", all_yes)
    merged_yes, _ = merge_review_labels(queue, yes_a, yes_b)
    _, yes_summary = build_reviewed_candidate_copy(
        source, queue, manifest, current, merged_yes)
    yes_agreement = yes_summary["interrater_agreement"]
    assert yes_agreement["paired_labeled_rows"] == len(queue)
    assert yes_agreement["observed_agreement"] == 1.0
    assert yes_agreement["expected_agreement"] == 1.0
    assert yes_agreement["cohen_kappa"] is None
    assert yes_agreement["undefined_reason"] == "expected_agreement_is_one"

def test_disagreement_without_adjudication_stays_blank():
    _, queue, _, _, by_chunk = _merge_fixture()
    a = _reviewer_rows(queue, "reviewer-A", {by_chunk["C#3"]: "no"})
    b = _reviewer_rows(queue, "reviewer-B", {by_chunk["C#3"]: "yes"})
    merged, _ = merge_review_labels(queue, a, b)
    assert merged[by_chunk["C#3"]]["relevant"] == ""
    assert merged[by_chunk["C#3"]]["status"] == "unresolved"


def test_merge_rejects_reviewer_identity_reuse_and_adjudicator_identity_reuse():
    _, queue, _, _, by_chunk = _merge_fixture()
    a = _reviewer_rows(queue, "same-id", {by_chunk["C#3"]: "no"})
    b = _reviewer_rows(queue, "same-id", {by_chunk["C#3"]: "yes"})
    with pytest.raises(MergeInputError, match="必须不同"):
        merge_review_labels(queue, a, b)

    a = _reviewer_rows(queue, "reviewer-A", {by_chunk["C#3"]: "no"})
    b = _reviewer_rows(queue, "reviewer-B", {by_chunk["C#3"]: "yes"})
    adjudication = [{"review_key": by_chunk["C#3"], "adjudicated": "no",
                     "adjudicator_id": "reviewer-A", "note": ""}]
    with pytest.raises(MergeInputError, match="不能与两位初审者相同"):
        merge_review_labels(queue, a, b, adjudication)


def test_merge_rejects_missing_rows_modified_content_and_invalid_labels():
    _, queue, _, _, by_chunk = _merge_fixture()
    a = _reviewer_rows(queue, "reviewer-A", {})
    b = _reviewer_rows(queue, "reviewer-B", {})
    with pytest.raises(MergeInputError, match="样本集合不完整"):
        merge_review_labels(queue, a[:-1], b)

    changed = [dict(row) for row in a]
    changed[0]["candidate_text"] += "tampered"
    with pytest.raises(MergeInputError, match="修改了"):
        merge_review_labels(queue, changed, b)

    invalid = [dict(row) for row in a]
    invalid[0]["relevant"] = "maybe"
    with pytest.raises(MergeInputError, match="必须为 yes/no"):
        merge_review_labels(queue, invalid, b)


def test_reviewed_copy_rejects_source_trace_or_candidate_hash_drift():
    source, queue, manifest, current, _ = _merge_fixture()
    a = _reviewer_rows(queue, "reviewer-A", {})
    b = _reviewer_rows(queue, "reviewer-B", {})
    merged, _ = merge_review_labels(queue, a, b)
    changed = [dict(row) for row in source]
    changed[1]["candidate_text"] = "changed after review"
    with pytest.raises(MergeInputError, match="正文哈希不匹配"):
        build_reviewed_candidate_copy(changed, queue, manifest, current, merged)


def test_review_page_requires_matching_identity_before_loading_any_saved_work():
    page = (Path(__file__).resolve().parents[1] / "tools" / "rag_trace_review.html").read_text(encoding="utf-8")
    start = page.index("async function loadFile(file)")
    end = page.index("function exportProgress()", start)
    loader = page[start:end]

    assert "const hasPriorWork = parsed.rows.some" in loader
    assert "if (hasPriorWork && !fileReviewerId)" in loader
    assert "if (hasPriorWork && !enteredId)" in loader
    assert "if (hasPriorWork && enteredId !== fileReviewerId)" in loader
    assert loader.index("if (hasPriorWork && enteredId !== fileReviewerId)") < loader.index("state.headers = parsed.headers")
    assert '"续填文件的标注者代号与侧栏输入不一致，已拒绝载入以保护盲法。"' in loader


def test_review_page_renders_candidate_text_as_text_without_browser_storage_or_network_apis():
    page = (Path(__file__).resolve().parents[1] / "tools" / "rag_trace_review.html").read_text(encoding="utf-8")
    script = page.split("<script>", 1)[1].split("</script>", 1)[0]

    assert "textBlock.textContent = content" in script
    assert "innerHTML" not in script
    assert not any(api in script for api in (
        "fetch(", "XMLHttpRequest", "WebSocket(", "sendBeacon(",
        "localStorage", "sessionStorage", "indexedDB",
    ))
