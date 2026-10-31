#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge/client.py · LLM 客户端（OpenAI 兼容 → DeepSeek）

硬约束 4：Key 只从环境变量读，绝不硬编码。
保险 2：temperature = 0。
保险 1：强制结构化输出 {score, reason, evidence}。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any

try:
    from openai import OpenAI
except Exception:                                               # noqa: BLE001
    OpenAI = None                                               # type: ignore[assignment]


class LLMNotAvailable(Exception):
    """LLM 不可用（无 Key / 未装 SDK / 初始化失败）。"""


class LLMClient:
    """极简 OpenAI 兼容客户端。"""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        c = cfg or {}
        self.base_url = str(c.get("base_url", "https://api.deepseek.com"))
        self.model = str(c.get("model", "deepseek-chat"))
        self.api_key_env = str(c.get("api_key_env", "DEEPSEEK_API_KEY"))
        self.temperature = float(c.get("temperature", 0.0))
        self.max_tokens = int(c.get("max_tokens", 800))
        self.timeout_s = float(c.get("timeout_s", 60))
        self.enabled = bool(c.get("enabled", True))
        self._client = None
        self.last_error: str | None = None

    # ── 可用性 ────────────────────────────────────────────────
    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "").strip()

    def is_ready(self) -> bool:
        if not self.enabled:
            self.last_error = "judge.enabled=false"
            return False
        if OpenAI is None:
            self.last_error = "未安装 openai SDK"
            return False
        if not self.api_key:
            self.last_error = f"环境变量 {self.api_key_env} 未设置"
            return False
        return True

    def _ensure(self):
        if self._client is None:
            self._client = OpenAI(api_key=self.api_key, base_url=self.base_url,
                                  timeout=self.timeout_s)
        return self._client

    # ── 调用 ──────────────────────────────────────────────────
    def chat(self, system: str, user: str, *,
             temperature: float | None = None) -> str:
        if not self.is_ready():
            raise LLMNotAvailable(self.last_error or "LLM 不可用")
        try:
            resp = self._ensure().chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=self.max_tokens,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:                                  # noqa: BLE001
            self.last_error = f"{type(e).__name__}: {e}"
            raise LLMNotAvailable(self.last_error) from e


# ── 保险 5：缓存键 ──────────────────────────────────────────────

def stable_hash(obj: Any) -> str:
    """对 dict/list 做稳定哈希（key 排序，中文不转义）。"""
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


# ── 保险 1：结构化输出解析 ───────────────────────────────────────

_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)


def parse_judge_json(text: str) -> dict[str, Any] | None:
    """从 LLM 输出里解析 {score, reason, evidence}。

    容忍：```json 围栏、前后多余文字、score 写成字符串。
    不容忍：缺 score → 返回 None（由调用方记 error，不静默给分）。
    """
    if not text:
        return None
    raw = text.strip()
    m = _JSON_FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    # 找第一个 {...}
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start:end + 1]
    for candidate in (raw, text):
        try:
            data = json.loads(candidate)
        except Exception:                                       # noqa: BLE001
            continue
        if isinstance(data, dict) and "score" in data:
            try:
                data["score"] = int(round(float(data["score"])))
            except Exception:                                   # noqa: BLE001
                return None
            data.setdefault("reason", "")
            data.setdefault("evidence", "")
            return data
    return None
