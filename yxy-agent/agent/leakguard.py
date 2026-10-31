#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""泄漏护栏：把「真实院校标识」挡在检索与回答之外。

为什么需要它
------------
知识库-脱敏/ 的文件名与少量正文中仍残留真实标识（语料侧问题，不在本模块职责内）。
智能体的回答必须干净，所以这里做**架构级**拦截：命中即整份文档不进索引。

为什么模式表放在 yxy-agent/ 之外
--------------------------------
模式表本身就是"真实标识的词表"。若把它写进 yxy-agent/，等于把标识搬进了交付物。
因此模式表从外部文件或环境变量读取：
    configs/agent.yaml → kb.leak_guard.patterns_file: "../tools/leak_patterns.txt"
    或环境变量        → YXY_LEAK_PATTERNS="词1,词2,..."
文件缺失时只保留**结构化模式**（.edu.cn 域名 / http 链接）——这类模式不含具体标识。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# 结构化模式：与具体院校无关，可安全内置
STRUCTURAL_PATTERNS: list[tuple[str, str]] = [
    ("url", r"https?://[^\s，。；、）)】\"']+"),
    ("edu_domain", r"[a-z0-9][a-z0-9.-]*\.edu\.cn"),
    ("edu_domain_any", r"[a-z0-9][a-z0-9.-]*\.(?:edu|ac)\.[a-z]{2,6}"),
]

_TOKEN_SPLIT = re.compile(r"[\s,，、;；\n]+")


class LeakGuard:
    """文档级泄漏拦截。命中任一模式即认为该文档不可用于作答。"""

    def __init__(self, patterns_file: str | Path | None = None,
                 extra_patterns: list[str] | None = None) -> None:
        self.words: list[str] = []
        env = os.environ.get("YXY_LEAK_PATTERNS", "").strip()
        if env:
            self.words.extend(w for w in _TOKEN_SPLIT.split(env) if w)
        if patterns_file:
            p = Path(patterns_file)
            if p.exists():
                for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        self.words.append(line)
        if extra_patterns:
            self.words.extend(extra_patterns)
        # 去重且保持顺序
        self.words = list(dict.fromkeys(self.words))
        self._compiled = [
            (name, re.compile(pat, re.IGNORECASE)) for name, pat in STRUCTURAL_PATTERNS
        ]
        self.stats: dict[str, int] = {}

    @property
    def patterns_loaded(self) -> int:
        return len(self.words) + len(self._compiled)

    def hits(self, text: str) -> list[str]:
        """返回命中的模式名列表（去重）。"""
        if not text:
            return []
        found: list[str] = []
        for w in self.words:
            if w in text:
                found.append(f"word:{w}")
        for name, rx in self._compiled:
            if rx.search(text):
                found.append(name)
        return list(dict.fromkeys(found))

    def check_doc(self, *, title: str, body: str, unit: str, doc_number: str) -> list[str]:
        """文档级检查：标题 + 单位 + 文号 + 正文。"""
        blob = "\n".join([title or "", unit or "", doc_number or "", body or ""])
        h = self.hits(blob)
        for item in h:
            self.stats[item] = self.stats.get(item, 0) + 1
        return h
