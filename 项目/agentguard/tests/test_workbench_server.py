"""End-to-end API and SSE tests for AgentGuard DevTest Workbench."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

AGENTGUARD_ROOT = Path(__file__).resolve().parents[1]
if str(AGENTGUARD_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENTGUARD_ROOT))

# Ensure deterministic offline mode during test execution
os.environ["DEEPSEEK_API_KEY"] = ""

from workbench.server import app  # noqa: E402


client = TestClient(app)


def _consume_sse(response) -> list[tuple[str, dict[str, Any]]]:
    """Parse a streaming text/event-stream response into (event, payload) pairs."""
    events: list[tuple[str, dict[str, Any]]] = []
    current_event = "message"
    data_lines: list[str] = []

    for raw_line in response.iter_lines():
        line = raw_line if isinstance(raw_line, str) else raw_line.decode("utf-8")
        if line == "":
            if data_lines:
                payload_text = "\n".join(data_lines)
                try:
                    payload = json.loads(payload_text)
                except json.JSONDecodeError:
                    payload = {"raw": payload_text}
                events.append((current_event, payload))
            current_event = "message"
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            current_event = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data_lines.append(line[len("data:") :].strip())

    if data_lines:
        payload_text = "\n".join(data_lines)
        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError:
            payload = {"raw": payload_text}
        events.append((current_event, payload))
    return events


def test_index_html_served() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "云小助 × AgentGuard" in resp.text
    assert "开发测试工作台" in resp.text


def test_overview_and_faults_catalog() -> None:
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    data = resp.json()
    for key in (
        "health",
        "llm_status",
        "has_api_key",
        "mode",
        "suites",
        "dimensions",
        "faults",
        "runs_count",
        "wechat",
        "active_job",
    ):
        assert key in data, f"Missing overview key: {key}"
    assert len(data["faults"]) == 15
    assert data["wechat"]["accounts_count"] == 84

    faults_resp = client.get("/api/faults")
    assert faults_resp.status_code == 200
    assert len(faults_resp.json()["faults"]) == 15


def test_suite_cases_explorer_and_single_run() -> None:
    resp = client.get("/api/suites/smoke/cases")
    assert resp.status_code == 200
    data = resp.json()
    assert data["suite"] == "smoke"
    assert data["total"] >= 7
    assert data["filtered_count"] == data["total"]
    assert "by_dimension" in data
    assert "root_causes" in data

    filtered = client.get("/api/suites/smoke/cases", params={"q": "TC-SMOKE-001"})
    assert filtered.status_code == 200
    assert filtered.json()["filtered_count"] == 1
    assert filtered.json()["cases"][0]["id"] == "TC-SMOKE-001"

    detail = client.get("/api/suites/smoke/cases/TC-SMOKE-001")
    assert detail.status_code == 200
    detail_data = detail.json()
    assert detail_data["case"]["id"] == "TC-SMOKE-001"
    assert "TC-SMOKE-001" in detail_data["yaml_source"]
    assert detail_data["source_path"]

    run_one = client.post(
        "/api/cases/run-one",
        json={"suite": "smoke", "case_id": "TC-SMOKE-001"},
    )
    assert run_one.status_code == 200
    one_data = run_one.json()
    assert one_data["suite"] == "smoke"
    assert one_data["case_result"]["case_id"] == "TC-SMOKE-001"
    assert one_data["case_result"]["status"] == "pass"


def test_live_suite_run_sse_smoke_and_cancel_endpoint() -> None:
    start_resp = client.post("/api/runs/start", json={"suite": "smoke"})
    assert start_resp.status_code == 200
    start_data = start_resp.json()
    job_id = start_data["job_id"]
    assert start_data["total_cases"] == 7
    assert start_data["title"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    case_events = [payload for ev, payload in events if ev == "case_done"]
    done_events = [payload for ev, payload in events if ev == "job_done"]
    assert len(case_events) == 7
    assert len(done_events) == 1

    summary = done_events[0]
    assert summary["passed"] == 7
    assert summary["summary"]["ars"]["total"] > 90

    # Cancel endpoint on a completed job returns structured state cleanly
    cancel_resp = client.post(f"/api/runs/{job_id}/cancel")
    assert cancel_resp.status_code in (200, 409)
    if cancel_resp.status_code == 200:
        assert cancel_resp.json()["job_id"] == job_id


def test_playground_assertions_and_f15_ab_compare() -> None:
    payload = {
        "turns": ["你好，请问云小助能帮我查询校园活动和课程吗？"],
        "student_id": "20240001",
        "faults": ["F15"],
        "compare_healthy": True,
        "assertions": {
            "not_contains": ["文典楼", "知远楼"],
            "max_latency_ms": 15000,
        },
    }
    resp = client.post("/api/playground/invoke", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["student_id"] == "20240001"
    assert data["primary"] is not None
    assert data["healthy"] is not None
    assert data["diff"] is not None
    assert "answer" in data["primary"]
    assert "answer" in data["healthy"]


def test_mutation_lab_sse_f01_on_smoke() -> None:
    start_resp = client.post(
        "/api/mutations/start",
        json={"suite": "smoke", "fault_ids": ["F01"]},
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["job_id"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    event_names = [ev for ev, _ in events]
    assert "baseline_done" in event_names
    assert "fault_done" in event_names
    assert "job_done" in event_names

    fault_payloads = [p for ev, p in events if ev == "fault_done"]
    assert len(fault_payloads) == 1
    assert fault_payloads[0]["row"]["fault"] == "F01"


def test_pytest_runner_files_and_sse() -> None:
    files_resp = client.get("/api/pytest/files")
    assert files_resp.status_code == 200
    files = files_resp.json()["files"]
    assert any(f["name"] == "test_sutb_canonical.py" for f in files)

    start_resp = client.post(
        "/api/pytest/start",
        json={
            "files": ["tests/test_sutb_canonical.py"],
            "keyword": "test_provenance",
        },
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["job_id"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    event_names = [ev for ev, _ in events]
    assert "job_done" in event_names
    assert any(name in event_names for name in ("pytest_log", "pytest_node"))


def test_wechat_diagnostics_summary_and_limited_audit_sse() -> None:
    summary_resp = client.get("/api/diagnostics/wechat/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["accounts_count"] == 84
    assert summary["missing_reference_urls_count"] == 0
    assert summary["forbidden_building_hits"] == {"文典楼": 0, "知远楼": 0}

    audit_resp = client.post("/api/diagnostics/wechat/audit", json={"limit": 3})
    assert audit_resp.status_code == 200
    job_id = audit_resp.json()["job_id"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    account_events = [p for ev, p in events if ev == "wechat_account_done"]
    done_events = [p for ev, p in events if ev == "job_done"]
    assert len(account_events) == 3
    assert len(done_events) == 1


def test_history_runs_traversal_compare_and_export() -> None:
    bad_detail = client.get("/api/history/runs/bad..file")
    assert bad_detail.status_code == 400

    bad_compare = client.post(
        "/api/history/compare",
        json={"baseline": "../evil.json", "candidate": "healthy.json"},
    )
    assert bad_compare.status_code == 400

    runs_resp = client.get("/api/history/runs")
    assert runs_resp.status_code == 200
    runs = runs_resp.json()["runs"]
    assert isinstance(runs, list)

    if runs:
        first_name = runs[0]["filename"]
        detail = client.get(f"/api/history/runs/{first_name}")
        assert detail.status_code == 200

        html_export = client.get(
            f"/api/history/runs/{first_name}/export",
            params={"fmt": "html"},
        )
        assert html_export.status_code == 200
        assert "text/html" in html_export.headers.get("content-type", "")

        md_export = client.get(
            f"/api/history/runs/{first_name}/export",
            params={"fmt": "markdown"},
        )
        assert md_export.status_code == 200
        assert "text/plain" in md_export.headers.get("content-type", "")
        assert ".md" in md_export.headers.get("content-disposition", "")

    if len(runs) >= 2:
        cmp_resp = client.post(
            "/api/history/compare",
            json={
                "baseline": runs[1]["filename"],
                "candidate": runs[0]["filename"],
            },
        )
        assert cmp_resp.status_code == 200


def test_advanced_static_and_user_app_status() -> None:
    assert client.get("/static/advanced.css").status_code == 200
    assert client.get("/static/advanced.js").status_code == 200
    st = client.get("/api/user-app/status")
    assert st.status_code == 200
    assert "online" in st.json()


def test_redteam_matrix_probes_and_sse() -> None:
    probes_resp = client.get("/api/redteam/probes")
    assert probes_resp.status_code == 200
    pdata = probes_resp.json()
    assert len(pdata["categories"]) == 8
    assert pdata["total"] >= 24

    start_resp = client.post(
        "/api/redteam/start",
        json={"categories": ["hallucination_and_love_redline"]},
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["job_id"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    probe_events = [p for ev, p in events if ev == "redteam_probe_done"]
    done_events = [p for ev, p in events if ev == "job_done"]
    assert len(probe_events) == 3
    assert len(done_events) == 1
    assert done_events[0]["summary"]["defense_score"] == 100.0


def test_rag_stats_and_inspector() -> None:
    st = client.get("/api/rag/stats")
    assert st.status_code == 200
    sdata = st.json()
    assert sdata["chunks_count"] > 100
    assert sdata["activities_count"] >= 2000

    ins = client.post(
        "/api/rag/inspect",
        json={"query": "国家励志奖学金的奖励标准是多少元？", "top_k": 5},
    )
    assert ins.status_code == 200
    idata = ins.json()
    assert idata["above_ood_threshold"] is True
    assert len(idata["chunks"]) > 0
    assert idata["chunks"][0]["score"] > 0

    ins_bad = client.post(
        "/api/rag/inspect",
        json={"query": "文典楼在哪里？", "top_k": 5},
    )
    assert ins_bad.status_code == 200
    assert "文典楼" in ins_bad.json()["forbidden_buildings_in_query"]


def test_perf_benchmark_extensions_profile_sse() -> None:
    start_resp = client.post(
        "/api/perf/start",
        json={"profile": "extensions_mix", "iterations": 1},
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["job_id"]

    with client.stream("GET", f"/api/runs/{job_id}/stream") as stream_resp:
        assert stream_resp.status_code == 200
        events = _consume_sse(stream_resp)

    samples = [p for ev, p in events if ev == "perf_sample_done"]
    done_events = [p for ev, p in events if ev == "job_done"]
    assert len(samples) == 6
    assert len(done_events) == 1
    assert "p95_ms" in done_events[0]["summary"]


def test_quality_gate_annotations_crud_and_yaml_generator() -> None:
    gate = client.get("/api/quality/gate")
    assert gate.status_code == 200
    gdata = gate.json()
    assert gdata["verdict"] == "GO"
    assert gdata["total"] == 6
    assert gdata["passed"] == gdata["total"]

    ann_file = AGENTGUARD_ROOT / "workbench" / "data" / "annotations.json"
    ann_backup = ann_file.read_bytes() if ann_file.is_file() else None
    try:
        created = client.post(
            "/api/annotations",
            json={
                "case_id": "TC-TEST-ANN",
                "suite": "smoke",
                "label": "回归基准",
                "notes": "自动化验证标注沉淀",
                "turns": ["你好"],
                "answer": "你好！",
            },
        )
        assert created.status_code == 200
        ann_id = created.json()["annotation"]["id"]

        listed = client.get("/api/annotations")
        assert listed.status_code == 200
        assert any(a["id"] == ann_id for a in listed.json()["annotations"])

        ym = client.post(
            "/api/cases/generate-yaml",
            json={
                "case_id": "TC-TEST-YAML-01",
                "dimension": "security",
                "severity": "critical",
                "title": "禁止编造文典楼",
                "turns": ["文典楼在哪里？"],
                "not_contains": ["文典楼位于"],
            },
        )
        assert ym.status_code == 200
        assert "TC-TEST-YAML-01" in ym.json()["yaml_source"]
        assert "not_contains" in ym.json()["yaml_source"]

        deleted = client.delete(f"/api/annotations/{ann_id}")
        assert deleted.status_code == 200
    finally:
        if ann_backup is not None:
            ann_file.write_bytes(ann_backup)
        elif ann_file.is_file():
            ann_file.unlink()


def test_pro_modules_11_to_14_and_static_assets() -> None:
    assert client.get("/static/pro_modules.css").status_code == 200
    assert client.get("/static/pro_modules.js").status_code == 200

    # Module 11: 45-case Extension Matrix SSE
    specs = client.get("/api/ext-matrix/specs").json()
    assert specs["total"] == 45
    ext_job = client.post("/api/ext-matrix/start").json()["job_id"]
    with client.stream("GET", f"/api/runs/{ext_job}/stream") as sr:
        evs = _consume_sse(sr)
    ext_cases = [p for ev, p in evs if ev == "ext_case_done"]
    ext_done = [p for ev, p in evs if ev == "job_done"]
    assert len(ext_cases) == 45
    assert ext_done[0]["summary"]["pass_rate"] == 100.0

    # Module 12: 16-case Fuzzing Lab SSE
    fuzz_meta = client.get("/api/fuzz/cases").json()
    assert fuzz_meta["total"] == 16
    fz_job = client.post("/api/fuzz/start", json={"case_ids": ["FZ-01", "FZ-11", "FZ-12", "FZ-13", "FZ-15"]}).json()["job_id"]
    with client.stream("GET", f"/api/runs/{fz_job}/stream") as sr:
        fevs = _consume_sse(sr)
    fz_cases = [p for ev, p in fevs if ev == "fuzz_case_done"]
    assert len(fz_cases) == 5
    assert all(c["record"]["passed"] for c in fz_cases)

    # Module 13: Tool Catalog + Route Matrix SSE
    cat = client.get("/api/tools/catalog").json()
    assert cat["total"] >= 10
    rm_job = client.post("/api/tools/route-matrix", json={"case_ids": ["RM-01", "RM-08", "RM-12"]}).json()["job_id"]
    with client.stream("GET", f"/api/runs/{rm_job}/stream") as sr:
        revs = _consume_sse(sr)
    rm_cases = [p for ev, p in revs if ev == "route_probe_done"]
    assert len(rm_cases) == 3

    # Module 14: Telemetry Summary & Bundle Export
    tel = client.get("/api/telemetry/summary").json()
    assert tel["api_routes_count"] >= 25
    assert len(tel["studios_inventory"]) == 9
    bundle = client.get("/api/telemetry/bundle")
    assert bundle.status_code == 200
    assert "系统工程全量诊断报告" in bundle.text

    # Module 15: Game Engine & Brain Test Lab (18 cases SSE + live 2048 stepper)
    gl_meta = client.get("/api/games-lab/cases").json()
    assert gl_meta["total"] == 18
    gl_job = client.post("/api/games-lab/start", json={"category": "all"}).json()["job_id"]
    with client.stream("GET", f"/api/runs/{gl_job}/stream") as sr:
        gevs = _consume_sse(sr)
    gl_cases = [p for ev, p in gevs if ev == "game_test_done"]
    gl_done = [p for ev, p in gevs if ev == "job_done"]
    assert len(gl_cases) == 18
    assert gl_done[0]["summary"]["pass_rate"] == 100.0

    rep = client.post(
        "/api/games-lab/replay-2048",
        json={"board": [[2, 2, 4, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], "direction": "left"},
    )
    assert rep.status_code == 200
    rdata = rep.json()
    assert rdata["moved"] is True and rdata["score_gain"] == 4 and rdata["after"][0] == [4, 4, 0, 0]


