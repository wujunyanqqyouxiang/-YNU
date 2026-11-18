"""Regression tests for scheduled campus-activity refresh in the API/UI service."""
from __future__ import annotations

import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

YXY_ROOT = Path(__file__).resolve().parents[2] / "yxy-agent"
if str(YXY_ROOT) not in sys.path:
    sys.path.insert(0, str(YXY_ROOT))

from agent.activity_refresh import (  # noqa: E402
    ActivityRefreshWorker,
    seconds_until_refresh,
)
import server as yxy_server  # noqa: E402


def test_seconds_until_refresh_uses_remaining_ttl_not_process_uptime():
    now = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
    payload = {"synced_at": (now - timedelta(hours=2)).isoformat()}

    assert seconds_until_refresh(payload, 6, now=now) == pytest.approx(4 * 3600)


@pytest.mark.parametrize("payload", [
    {},
    {"synced_at": "not-a-timestamp"},
])
def test_missing_or_invalid_sync_time_is_due_immediately(payload):
    assert seconds_until_refresh(payload, 6) == 0


def test_worker_starts_once_refreshes_immediately_and_stops_promptly(tmp_path):
    called = threading.Event()
    calls = 0
    payload = {"items": [], "synced_at": datetime.now(timezone.utc).isoformat()}

    def refresh(_path, *, refresh_hours):
        nonlocal calls
        calls += 1
        called.set()
        return payload, "cached", None

    worker = ActivityRefreshWorker(
        tmp_path / "campus_activities.json",
        refresh_hours=6,
        refresh_fn=refresh,
        minimum_interval_seconds=0.1,
    )
    assert worker.start() is True
    assert worker.start() is False
    assert called.wait(timeout=2)

    deadline = time.monotonic() + 2
    snapshot = worker.snapshot()
    while snapshot["status"] == "starting" and time.monotonic() < deadline:
        time.sleep(0.005)
        snapshot = worker.snapshot()
    assert snapshot["status"] == "cached"
    assert snapshot["catalog_synced_at"] == payload["synced_at"]
    assert snapshot["next_check_at"] is not None
    assert calls == 1

    started = time.monotonic()
    assert worker.stop(timeout=1)
    assert time.monotonic() - started < 1
    assert worker.snapshot()["running"] is False
    assert worker.snapshot()["next_check_at"] is None


def test_worker_records_failure_without_killing_service_and_can_stop(tmp_path):
    called = threading.Event()

    def refresh(_path, *, refresh_hours):
        called.set()
        raise OSError("official source unavailable")

    worker = ActivityRefreshWorker(
        tmp_path / "campus_activities.json",
        refresh_hours=6,
        refresh_fn=refresh,
        retry_seconds=3600,
    )
    worker.start()
    assert called.wait(timeout=2)

    deadline = time.monotonic() + 2
    snapshot = worker.snapshot()
    while snapshot["status"] == "starting" and time.monotonic() < deadline:
        time.sleep(0.005)
        snapshot = worker.snapshot()
    assert snapshot["status"] == "failed"
    assert snapshot["last_error"].startswith("OSError:")
    assert snapshot["catalog_synced_at"] is None
    assert worker.stop(timeout=1)


def test_worker_start_is_nonblocking_during_slow_network_refresh(tmp_path):
    entered = threading.Event()
    release = threading.Event()
    payload = {"items": [], "synced_at": datetime.now(timezone.utc).isoformat()}

    def slow_refresh(_path, *, refresh_hours):
        entered.set()
        release.wait(timeout=2)
        return payload, "cached", None

    worker = ActivityRefreshWorker(
        tmp_path / "campus_activities.json",
        refresh_hours=6,
        refresh_fn=slow_refresh,
    )
    try:
        started = time.monotonic()
        worker.start()
        assert time.monotonic() - started < 0.2
        assert entered.wait(timeout=1)
        assert worker.stop(timeout=0.01) is False
    finally:
        release.set()
    assert worker.stop(timeout=1) is True


def test_worker_rejects_zero_refresh_interval_to_prevent_retry_spin(tmp_path):
    with pytest.raises(ValueError, match="refresh_hours"):
        ActivityRefreshWorker(tmp_path / "campus_activities.json", refresh_hours=0)


def test_refresh_config_can_disable_background_worker(tmp_path, monkeypatch):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "tools.yaml").write_text(
        "tools:\n"
        "  query_campus_activities:\n"
        "    auto_refresh: true\n"
        "    background_refresh_enabled: false\n"
        "    refresh_hours: 3\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(yxy_server, "ROOT", tmp_path)

    enabled, path, hours = yxy_server._activity_refresh_settings()

    assert enabled is False
    assert path == tmp_path / "data" / "campus_activities.json"
    assert hours == 3


def test_health_route_exposes_worker_state_and_lifespan_stops_it(tmp_path, monkeypatch):
    worker_instances = []

    class FakeWorker:
        def __init__(self, path, *, refresh_hours):
            self.path = path
            self.refresh_hours = refresh_hours
            self.started = False
            self.stopped = False
            worker_instances.append(self)

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True
            return True

        def snapshot(self):
            return {
                "enabled": True,
                "running": self.started and not self.stopped,
                "status": "cached",
                "last_check_at": "2026-11-04T12:00:00+00:00",
                "catalog_synced_at": "2026-11-04T11:00:00+00:00",
                "next_check_at": "2026-11-04T17:00:00+00:00",
                "last_error": None,
            }

    fake_agent = SimpleNamespace(
        index=SimpleNamespace(chunks=[1], search_cache_info=lambda: {"size": 0}),
        tools=SimpleNamespace(describe=lambda: []),
        llm=SimpleNamespace(is_ready=lambda: False, last_error="disabled"),
    )
    monkeypatch.setattr(yxy_server, "_activity_refresh_settings", lambda: (
        True, tmp_path / "campus_activities.json", 6.0))
    monkeypatch.setattr(yxy_server, "ActivityRefreshWorker", FakeWorker)
    monkeypatch.setattr(yxy_server, "get_agent", lambda: fake_agent)

    with TestClient(yxy_server.app) as client:
        response = client.get("/v1/healthz")
        assert response.status_code == 200
        refresh = response.json()["activity_refresh"]
        assert refresh["enabled"] is True
        assert refresh["running"] is True
        assert refresh["status"] == "cached"
        assert refresh["catalog_synced_at"] == "2026-11-04T11:00:00+00:00"

    assert len(worker_instances) == 1
    assert worker_instances[0].started is True
    assert worker_instances[0].stopped is True
