from __future__ import annotations

import os

import pytest

from agentguard.adapters.http_agent import HttpAgentAdapter
from agentguard.process_usage import process_metrics


def test_process_metrics_samples_current_process():
    sample = process_metrics(os.getpid())
    if sample is None:
        pytest.skip("当前平台没有可用的目标进程采样接口")
    assert sample["rss_bytes"] > 0
    assert sample["cpu_seconds"] >= 0
    assert sample["identity"] is not None
    assert sample["source"]


def test_http_adapter_resource_sampling_is_opt_in():
    adapter = HttpAgentAdapter({"base_url": "http://127.0.0.1:18101"})
    assert adapter.resource_usage_scope == "unavailable"
    assert adapter.process_usage() is None


def test_http_adapter_samples_only_explicit_target_pid():
    adapter = HttpAgentAdapter({"base_url": "http://127.0.0.1:18101",
                                "target_pid": os.getpid()})
    if adapter.process_usage() is None:
        pytest.skip("当前平台没有可用的目标进程采样接口")
    assert adapter.resource_usage_scope == "target_process"


def test_http_adapter_rejects_invalid_target_pid():
    for invalid in (True, 0, -1, "12x", "1.5"):
        with pytest.raises(ValueError, match="target_pid"):
            HttpAgentAdapter({"target_pid": invalid})


def test_http_adapter_does_not_measure_a_recycled_pid(monkeypatch):
    samples = iter([
        {"rss_bytes": 100, "cpu_seconds": 1.0, "identity": 111},
        {"rss_bytes": 150, "cpu_seconds": 2.0, "identity": 222},
    ])
    monkeypatch.setattr(
        "agentguard.adapters.http_agent.process_metrics",
        lambda _pid: next(samples))
    adapter = HttpAgentAdapter({"target_pid": 1234})
    assert adapter.process_usage() == (100, 1.0)
    assert adapter.process_usage() is None
