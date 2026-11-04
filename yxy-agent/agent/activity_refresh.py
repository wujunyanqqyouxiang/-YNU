"""Non-blocking periodic refresh of the public campus-activity catalog.

The request path remains able to refresh on demand. This worker reuses that same
loader while the API/UI service is alive, so users do not have to be the first
ones to ask about activities after the catalog TTL expires.
"""
from __future__ import annotations

import math
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .activity_sources import FAILURE_COOLDOWN_SECONDS, load_catalog_with_refresh


def _parse_synced_at(payload: dict[str, Any]) -> datetime | None:
    raw = payload.get("synced_at")
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def seconds_until_refresh(
        payload: dict[str, Any], refresh_hours: float, *,
        now: datetime | None = None) -> float:
    """Return the remaining catalog TTL; missing/bad timestamps are due now."""
    try:
        hours = float(refresh_hours)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(hours) or hours <= 0:
        return 0.0
    synced_at = _parse_synced_at(payload)
    if synced_at is None:
        return 0.0
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    age = max(0.0, (current.astimezone(timezone.utc) - synced_at).total_seconds())
    return max(0.0, hours * 3600.0 - age)


class ActivityRefreshWorker:
    """One stoppable daemon thread that refreshes an activity catalog by TTL."""

    def __init__(
            self, path: Path, *, refresh_hours: float = 6.0,
            refresh_fn: Callable[..., tuple[dict[str, Any], str, str | None]] | None = None,
            retry_seconds: float = FAILURE_COOLDOWN_SECONDS,
            minimum_interval_seconds: float = 1.0) -> None:
        self.path = Path(path)
        self.refresh_hours = float(refresh_hours)
        if not math.isfinite(self.refresh_hours) or self.refresh_hours <= 0:
            raise ValueError("后台刷新 refresh_hours 必须是有限的正数")
        self.retry_seconds = max(1.0, float(retry_seconds))
        self.minimum_interval_seconds = max(0.1, float(minimum_interval_seconds))
        self._refresh_fn = refresh_fn or load_catalog_with_refresh
        self._stop_event = threading.Event()
        self._state_lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = {
            "enabled": True,
            "running": False,
            "status": "stopped",
            "last_check_at": None,
            "catalog_synced_at": None,
            "next_check_at": None,
            "last_error": None,
        }

    def start(self) -> bool:
        """Start once; return False if this worker is already running."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._state.update(running=True, status="starting", next_check_at=None)
            self._thread = threading.Thread(
                target=self._run,
                name="yxy-campus-activity-refresh",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 2.0) -> bool:
        """Wake a sleeping worker and wait briefly; never block shutdown on I/O."""
        self._stop_event.set()
        with self._state_lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, float(timeout)))
        with self._state_lock:
            running = bool(thread and thread.is_alive())
            self._state["running"] = running
            if not running:
                self._state["next_check_at"] = None
            return not running

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            state = dict(self._state)
            state["running"] = bool(self._thread and self._thread.is_alive())
            return state

    def _run(self) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    payload, status, error = self._refresh_fn(
                        self.path, refresh_hours=self.refresh_hours)
                    if not isinstance(payload, dict):
                        raise TypeError("活动目录加载器没有返回对象")
                    status = str(status)
                    error = str(error) if error else None
                except Exception as exc:  # Keep the service alive if refresh fails.
                    payload = {}
                    status = "failed"
                    error = f"{type(exc).__name__}: {exc}"

                now = datetime.now(timezone.utc)
                if status in {"failed", "cooldown"}:
                    delay = self.retry_seconds
                    if status == "cooldown" and not error:
                        with self._state_lock:
                            error = self._state.get("last_error")
                else:
                    delay = seconds_until_refresh(
                        payload, self.refresh_hours, now=now)
                    if delay <= 0:
                        delay = self.minimum_interval_seconds
                delay = max(self.minimum_interval_seconds, delay)
                with self._state_lock:
                    self._state.update({
                        "running": True,
                        "status": status,
                        "last_check_at": now.isoformat(),
                        "catalog_synced_at": payload.get("synced_at"),
                        "next_check_at": datetime.fromtimestamp(
                            now.timestamp() + delay, tz=timezone.utc).isoformat(),
                        "last_error": error,
                    })
                if self._stop_event.wait(delay):
                    break
        finally:
            with self._state_lock:
                self._state["running"] = False
                self._state["next_check_at"] = None
