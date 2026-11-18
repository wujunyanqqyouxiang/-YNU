from types import SimpleNamespace

from agentguard.cli import _resolve_baseline
from agentguard.cli import _baseline_incompatibility


def test_explicit_empty_compare_option_disables_configured_baseline():
    platform = {"output": {"baseline_run": "runs/healthy-before.json"}}

    assert _resolve_baseline(platform, "") is None


def test_missing_configured_baseline_returns_none():
    assert _resolve_baseline({"output": {"baseline_run": ""}}, None) is None


def _run(sut_source: str, *, runtime_data: str = "runtime-a"):
    return SimpleNamespace(
        suite="campus_assistant",
        case_results=[SimpleNamespace(case_id="TC-1")],
        config_snapshot={
            "seed": 7,
            "adapter": {"adapter": "local"},
            "assertions_cfg": {"threshold": 0.5},
            "template_ctx": {"today": "2026-11-04"},
            "agent_llm": {"enabled": False},
        },
        judge_report={"available": False},
        provenance={
            "agentguard_source_sha256": "agentguard-a",
            "sut_config_sha256": "sut-config-a",
            "config_sha256": "config-a",
            "suite_sha256": "suite-a",
            "corpus_sha256": "corpus-a",
            "runtime_data_readonly_after_sha256": runtime_data,
            "sut_source_sha256": sut_source,
        },
    )


def test_compatible_repair_baseline_requires_only_sut_source_to_change():
    assert _baseline_incompatibility(_run("sut-old"), _run("sut-new")) == []


def test_incompatible_baselines_are_rejected():
    assert "被测对象源码未变化" in _baseline_incompatibility(
        _run("same"), _run("same"))
    assert "只读运行数据不同" in _baseline_incompatibility(
        _run("sut-old"), _run("sut-new", runtime_data="runtime-b"))
