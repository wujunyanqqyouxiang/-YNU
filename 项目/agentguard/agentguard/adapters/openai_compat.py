#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/openai_compat.py · 通用 OpenAI 兼容适配器（M1 扩展性证明）

用途：证明适配器层不是为 yxy-agent 硬编码的——任何 OpenAI 兼容的
对话接口都能接进来（Dify / Coze / 自研网关）。

**能力边界要说清楚**：通用接口通常只返回 `(answer)`，没有白盒 trace。
因此轨迹类断言（tool_calls / rag / no_side_effect）在此适配器下
**无法执行**，会自动标记 skipped——这是诚实降级，不是"通过"。

同理，`faults` 也只在被测对象自己支持时才有意义；通用接口不接受该参数，
故本适配器下的变异测试也会被标记为不适用。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from .base import AdapterResult, BaseAdapter


class OpenAICompatAdapter(BaseAdapter):
    """OpenAI 兼容 /chat/completions 适配器。"""

    name = "openai_compat"
    resource_usage_scope = "unavailable"
    #: 该适配器不支持的能力（诚实降级，报告里要展示）
    unsupported = ("trace", "faults")

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        super().__init__(cfg)
        c = self.cfg or {}
        self.base_url = str(c.get("base_url", "")).rstrip("/")
        self.model = str(c.get("model", ""))
        self.api_key_env = str(c.get("api_key_env", "OPENAI_API_KEY"))
        self.timeout_s = float(c.get("timeout_s", 60))

    def invoke(self, session: list[str], *,
               faults: dict[str, Any] | None = None,
               student_id: str | None = None) -> AdapterResult:
        if not self.base_url or not self.model:
            return AdapterResult(error="openai_compat 适配器未配置 base_url / model")
        key = os.environ.get(self.api_key_env, "")
        if not key:
            return AdapterResult(error=f"环境变量 {self.api_key_env} 未设置")
        messages = [{"role": "user", "content": t} for t in session]
        payload = {"model": self.model, "messages": messages, "temperature": 0}
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8",
                     "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return AdapterResult(error=f"HTTP {e.code}")
        except Exception as e:                                  # noqa: BLE001
            return AdapterResult(error=f"{type(e).__name__}: {e}")
        try:
            answer = data["choices"][0]["message"]["content"]
        except Exception:                                       # noqa: BLE001
            return AdapterResult(error=f"响应结构异常：{str(data)[:200]}")
        # 无白盒 trace；faults 不被本适配器支持
        meta: dict[str, Any] = {"trace_supported": False}
        if faults:
            meta["faults_ignored"] = sorted(faults.keys())
        return AdapterResult(answer=answer or "", trace=[], meta=meta)

    def health(self) -> dict[str, Any]:
        return {"adapter": self.name, "ok": bool(self.base_url and self.model),
                "trace_supported": False,
                "api_key_set": bool(os.environ.get(self.api_key_env, ""))}
