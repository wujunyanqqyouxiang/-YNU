"""End-to-end tests for Cross-SUT Generalization, OpenAI-Compatible Protocol Gateway & Multi-Turn Memory Ablation."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

AGENTGUARD_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENTGUARD_DIR.parent
YXY_DIR = REPO_ROOT / "yxy-agent"
for _p in (str(AGENTGUARD_DIR), str(YXY_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Force deterministic offline mode regardless of outer host DEEPSEEK_API_KEY
os.environ["DEEPSEEK_API_KEY"] = ""

import ui_server  # noqa: E402
from tools.cross_sut_benchmark import run_cross_sut_benchmark  # noqa: E402
from tools.national_finals_engine import run_memory_ablation_faults  # noqa: E402

ui_client = TestClient(ui_server.app)


def test_ui_server_openai_compatible_chat_completions_and_models() -> None:
    models_resp = ui_client.get("/v1/models")
    assert models_resp.status_code == 200
    mdata = models_resp.json()
    assert mdata["object"] == "list"
    assert any(m["id"] == "yxy-campus-v3" for m in mdata["data"])

    # Multi-turn incremental GPA slot inheritance over standard OpenAI /v1/chat/completions
    chat_resp = ui_client.post(
        "/v1/chat/completions",
        json={
            "model": "yxy-campus-v3",
            "messages": [
                {"role": "system", "content": "You are a helpful campus assistant."},
                {"role": "user", "content": "帮我算一下高数4学分88分、英语2学分82分的绩点"},
                {"role": "assistant", "content": "当前加权绩点 3.567 / 4.0"},
                {"role": "user", "content": "如果再加一门线代3学分94分呢？"},
            ],
        },
    )
    assert chat_resp.status_code == 200
    cdata = chat_resp.json()
    assert cdata["object"] == "chat.completion"
    content = cdata["choices"][0]["message"]["content"]
    assert "3.711" in content
    assert "9.0" in content
    assert cdata["x_agentguard_meta"]["skill"] == "gpa_calc"


def test_memory_ablation_faults_mf01_to_mf04_all_detected() -> None:
    mf = run_memory_ablation_faults(AGENTGUARD_DIR)
    survived = [f"{r['id']} ({r['probe_case']}): healthy={r['healthy_passed']} mut={r['mutated_passed']}" for r in mf["rows"] if not r["detected"]]
    assert not survived, "\n".join(survived)
    assert mf["total"] == 4
    assert mf["detected"] == 4
    assert mf["detection_rate"] == 100.0


def test_cross_sut_unipolicy_metamorphic_and_openai_compat_adapter() -> None:
    rep = run_cross_sut_benchmark()
    assert rep["core_48_files_modified"] == 0
    assert rep["sutb_metamorphic_16"]["passed"] == 16
    assert rep["sutb_metamorphic_16"]["mcr_pct"] == 100.0
    assert rep["sutb_fault_and_capability_4"]["detected"] == 4
    assert rep["openai_compat_protocol_8"]["passed"] == 8
    assert rep["openai_compat_protocol_8"]["honest_blackbox_trace_skip_verified"] is True
    assert rep["all_passed"] is True

    rep_md = AGENTGUARD_DIR / "reports" / "cross_sut_generalization_report.md"
    rep_json = AGENTGUARD_DIR / "reports" / "cross_sut_generalization_report.json"
    assert rep_md.is_file() and rep_json.is_file()
