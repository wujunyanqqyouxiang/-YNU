#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""config.py · 加载 configs/{platform,judge}.yaml"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[1]      # agentguard/
_CONFIGS = _ROOT / "configs"

#: 本地密钥文件（**绝不进仓库、绝不进交付包**）
_ENV_FILE = _ROOT / ".env"
_env_loaded = False


def load_local_env(*, override: bool = False) -> int:
    """把 `.env` 里的变量补进环境变量——**仅本地便利**，不是配置的一部分。

    为什么需要它
    ------------
    `configs/judge.yaml` 写死了「Key 只从环境变量读，绝不硬编码」，这条纪律
    必须守住（交付物要对外发布）。但纯环境变量有个现实麻烦：

      * `setx` 写进 Windows 注册表后，**只有之后新启动的进程**才拿得到；
        已经在跑的终端 / IDE / 子进程环境不会被刷新（实测就是这样）。
      * 于是每次重跑都要重新贴一次 Key——既烦，又容易把密钥粘进聊天记录。

    `.env` 的安全边界（三条都必须成立，缺一条就别用）
    ------------------------------------------------
      1. 被 `.gitignore` 排除，**打包脚本还要显式再剔除一次**；
      2. **已存在的环境变量优先**：`.env` 只补空缺（`override=False`），
         所以 CI / 服务器上的正式变量不会被本地文件意外覆盖；
      3. 不往 stdout / 日志打印任何值。

    幂等：重复调用不会重复注入（第二次返回 0）。
    """
    global _env_loaded
    if _env_loaded:
        return 0
    _env_loaded = True
    if not _ENV_FILE.exists():
        return 0
    n = 0
    for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip().strip("'\"")
        if not k:
            continue
        if override or k not in os.environ:
            os.environ[k] = v
            n += 1
    return n


def load_yaml(name: str) -> dict[str, Any]:
    load_local_env()                    # 读配置前先把本地密钥备好
    p = _CONFIGS / name
    if not p.exists():
        raise FileNotFoundError(f"配置文件不存在：{p}")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def load_platform() -> dict[str, Any]:
    return load_yaml("platform.yaml")


def load_judge_cfg() -> dict[str, Any]:
    return (load_yaml("judge.yaml") or {}).get("judge", {})


def adapter_cfg(platform: dict[str, Any], kind: str) -> dict[str, Any]:
    agent_cfg = platform.get("agent", {}) or {}
    return dict(agent_cfg.get(kind, {}) or {})
