# -*- coding: utf-8 -*-
"""配置加载 + 数据源切换 + 合规守卫。

合规要点：
- real 源（真实院校语料）只允许内部研发加载，路径由内部配置/环境变量提供；
- public_mode=true 时加载 real 源会直接抛错，避免真实校名/文号混入交付物；
- synthetic 源位于仓库内、内容虚构，可安全提交。

交付版 `config/default.yaml` 内不含任何院校标识：真实语料路径写成
`${UNIPOLICY_REAL_CORPUS}`，由环境变量注入。
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

import yaml

PACKAGE_ROOT = Path(__file__).resolve().parents[2]        # unipolicy/
PROJECT_ROOT = PACKAGE_ROOT.parent                        # 传智杯/
DEFAULT_CONFIG = PACKAGE_ROOT / "config" / "default.yaml"

FORBIDDEN_DIR_NAMES = {"public", "demo", "submission", "release"}


class ComplianceError(RuntimeError):
    pass


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _expand_env(node: Any) -> Any:
    """展开字符串中的 ${VAR}。用于把真实语料路径等内部信息放到环境变量里，
    使交付配置文件本身不含院校标识。"""
    if isinstance(node, dict):
        return {k: _expand_env(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_expand_env(v) for v in node]
    if isinstance(node, str):
        return re.sub(r"\$\{(\w+)\}|\$(\w+)",
                      lambda m: os.environ.get(m.group(1) or m.group(2), ""), node)
    return node


def load_config(path: str | os.PathLike | None = None) -> dict:
    base = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    if path and Path(path).resolve() != DEFAULT_CONFIG.resolve():
        over = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        cfg = _deep_merge(base, over)
    else:
        cfg = base
    cfg = _expand_env(cfg)
    # 环境变量覆盖（UNIPOLICY_CORPUS / UNIPOLICY_PUBLIC / UNIPOLICY_LLM_PROVIDER）
    if os.environ.get("UNIPOLICY_CORPUS"):
        cfg["corpus"]["active"] = os.environ["UNIPOLICY_CORPUS"]
    if os.environ.get("UNIPOLICY_PUBLIC", "").lower() in ("1", "true", "yes"):
        cfg["public_mode"] = True
    if os.environ.get("UNIPOLICY_LLM_PROVIDER"):
        cfg["llm"]["provider"] = os.environ["UNIPOLICY_LLM_PROVIDER"]
    return cfg


def config_hash(cfg: dict) -> str:
    return hashlib.sha1(
        yaml.safe_dump(cfg, sort_keys=True, allow_unicode=True).encode("utf-8")
    ).hexdigest()[:12]


class Settings:
    def __init__(self, cfg: dict | None = None, config_path: str | os.PathLike | None = None):
        self.cfg = cfg or load_config(config_path)
        self.active = self.cfg["corpus"]["active"]
        if self.active not in self.cfg["corpus"]["sources"]:
            raise ValueError(f"未知语料源: {self.active}")
        self.public_mode = bool(self.cfg.get("public_mode"))
        self._check_compliance()
        self.config_hash = config_hash(self.cfg)

    # ---------- 合规守卫 ----------
    def _check_compliance(self) -> None:
        if self.public_mode and self.active == "real":
            raise ComplianceError(
                "public_mode=true 时禁止加载 real 语料（含真实院校标识）。"
                "请改用 --corpus synthetic，或在 config 中设置 public_mode: false 进行内部研发。"
            )
        root = self.corpus_root
        lowered = {p.lower() for p in root.parts}
        if self.active == "real" and (lowered & FORBIDDEN_DIR_NAMES):
            raise ComplianceError(
                f"真实语料目录不得位于 {sorted(FORBIDDEN_DIR_NAMES)} 之下：{root}"
            )

    # ---------- 路径 ----------
    @property
    def corpus_root(self) -> Path:
        rel = self.cfg["corpus"]["sources"][self.active]["root"]
        return (PACKAGE_ROOT / rel).resolve()

    @property
    def version_clues(self) -> Path | None:
        rel = self.cfg["corpus"]["sources"][self.active].get("version_clues")
        return (self.corpus_root / rel) if rel else None

    @property
    def index_dir(self) -> Path:
        return PACKAGE_ROOT / "var" / f"index-{self.active}"

    @property
    def log_dir(self) -> Path:
        d = PACKAGE_ROOT / self.cfg["logging"]["dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def report_dir(self) -> Path:
        d = PACKAGE_ROOT / "reports"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ---------- 分段取值 ----------
    def get(self, *keys, default=None) -> Any:
        node: Any = self.cfg
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node
