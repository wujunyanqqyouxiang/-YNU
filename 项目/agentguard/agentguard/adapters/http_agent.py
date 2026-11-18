#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/http_agent.py · 走 yxy-agent 的 FastAPI（默认 127.0.0.1:8100）

用途：验证**服务层**行为（路由 / Pydantic 校验 / 异常处理），
与 local 适配器形成互补——local 测业务逻辑，http 测服务契约。

注意：中文 body 必须显式 `ensure_ascii=False` 并编码为 UTF-8。
（Git Bash 的 curl 会按 cp936 编码中文，导致 "error parsing the body"，
  那是测试工具的问题，不是服务的 bug。）
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from .base import AdapterResult, BaseAdapter, normalize_trace
from ..process_usage import process_metrics


class HttpAgentAdapter(BaseAdapter):
    """HTTP 适配器：POST {base_url}{endpoint}。"""

    name = "http"
    resource_usage_scope = "unavailable"

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        super().__init__(cfg)
        c = self.cfg or {}
        self.base_url = str(c.get("base_url", "http://127.0.0.1:8100")).rstrip("/")
        self.endpoint = str(c.get("endpoint", "/v1/invoke"))
        self.timeout_s = float(c.get("timeout_s", 120))
        self.target_pid = self._parse_target_pid(c.get("target_pid"))
        self.resource_usage_scope = (
            "target_process" if self.target_pid is not None else "unavailable")
        self._target_process_identity: Any = None

    @staticmethod
    def _parse_target_pid(value: Any) -> int | None:
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            raise ValueError("target_pid 必须是正整数进程号")
        try:
            pid = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("target_pid 必须是正整数进程号") from exc
        if pid <= 0 or str(value).strip() not in (str(pid), f"+{pid}"):
            raise ValueError("target_pid 必须是正整数进程号")
        return pid

    def process_usage(self) -> tuple[int | None, float | None] | None:
        """Sample only the explicitly configured target service process."""
        if self.target_pid is None:
            return None
        sample = process_metrics(self.target_pid)
        if not sample:
            return None
        identity = sample.get("identity")
        if self._target_process_identity is None:
            self._target_process_identity = identity
        elif (identity is not None and self._target_process_identity is not None
              and identity != self._target_process_identity):
            # The PID was recycled between before/after samples. Never compute a
            # delta across two different processes.
            return None
        rss, cpu = sample.get("rss_bytes"), sample.get("cpu_seconds")
        if rss is None or cpu is None:
            return None
        return int(rss), float(cpu)

    def invoke(self, session: list[str], *,
               faults: dict[str, Any] | None = None,
               student_id: str | None = None) -> AdapterResult:
        payload: dict[str, Any] = {"session": session}
        if student_id:
            payload["student_id"] = student_id
        if faults:
            payload["faults"] = faults
        url = f"{self.base_url}{self.endpoint}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:                                   # noqa: BLE001
                pass
            return AdapterResult(error=f"HTTP {e.code}：{detail}")
        except Exception as e:                                  # noqa: BLE001
            return AdapterResult(error=f"{type(e).__name__}: {e}")
        return AdapterResult(answer=data.get("answer", ""),
                             trace=normalize_trace(data.get("trace")),
                             meta={k: v for k, v in data.items()
                                   if k not in ("answer", "trace")})

    def health(self) -> dict[str, Any]:
        url = f"{self.base_url}/v1/healthz"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                return {"adapter": self.name, "ok": True,
                        **json.loads(resp.read().decode("utf-8"))}
        except Exception as e:                                  # noqa: BLE001
            return {"adapter": self.name, "ok": False,
                    "error": f"{type(e).__name__}: {e}", "url": url}
