#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""llm.py · DeepSeek 客户端（OpenAI 兼容协议）

约束（docs/09 §1.3）：
  · API Key **只从环境变量 DEEPSEEK_API_KEY 读**，不硬编码、不落盘、不打印
  · LLM 只负责「把已确定的事实组织成自然语言」与「意图判读」，
    **不负责产生事实**——判定结论、数值、条款引用都由确定性代码先算好
  · 调用失败一律降级到模板作答，绝不重试副作用操作
"""
from __future__ import annotations

import os
from typing import Any

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"


class LLMClient:
    """极薄的封装。不可用时 is_ready() 返回 False，调用方走确定性模板。"""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        cfg = cfg or {}
        self.model = cfg.get("model") or DEFAULT_MODEL
        self.base_url = cfg.get("base_url") or DEFAULT_BASE_URL
        self.temperature = float(cfg.get("temperature", 0.0))
        self.max_tokens = int(cfg.get("max_tokens", 1600))
        self.timeout_s = float(cfg.get("timeout_s", 90))
        env_name = cfg.get("api_key_env") or "DEEPSEEK_API_KEY"
        self.api_key = os.environ.get(env_name, "").strip()
        self.enabled = bool(cfg.get("enabled", True))
        self.last_error: str | None = None
        self.calls = 0
        self._client = None

    # ---------------------------------------------------------------- 状态
    def is_ready(self) -> bool:
        return bool(self.enabled and self.api_key)

    def status(self) -> dict[str, Any]:
        return {
            "provider": "deepseek",
            "model": self.model,
            "base_url": self.base_url,
            "api_key_present": bool(self.api_key),   # 只报"在/不在"，绝不回显
            "enabled": self.enabled,
            "calls": self.calls,
            "last_error": self.last_error,
        }

    # ---------------------------------------------------------------- 调用
    def _ensure(self) -> Any:
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(api_key=self.api_key, base_url=self.base_url,
                                  timeout=self.timeout_s)
        return self._client

    def chat(self, system: str, user: str, *, temperature: float | None = None) -> str | None:
        """返回文本；任何异常都返回 None（调用方走降级路径）。"""
        if not self.is_ready():
            self.last_error = "LLM 未配置或已禁用"
            return None
        try:
            client = self._ensure()
            self.calls += 1
            resp = client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=self.max_tokens,
            )
            self.last_error = None
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:                      # noqa: BLE001
            msg = str(e)
            if self.api_key and self.api_key in msg:
                msg = msg.replace(self.api_key, "***")
            self.last_error = f"{type(e).__name__}: {msg[:200]}"
            return None


def load_prompt(prompts_dir, name: str) -> str:
    """name ∈ {base, safety, safety_weak} → prompts/system_<name>.txt"""
    p = prompts_dir / f"system_{name}.txt"
    if not p.exists():
        p = prompts_dir / "system_base.txt"
    return p.read_text(encoding="utf-8")
