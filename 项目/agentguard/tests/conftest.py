#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""conftest.py · 让 pytest 从 agentguard/ 根目录导入包"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # agentguard/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--allow-live-llm",
        action="store_true",
        default=False,
        help="保留模型 API 密钥供集成用例使用；可能向外部模型发送测试问句并消耗额度",
    )


def pytest_configure(config) -> None:
    # The local SUT's YAML enables DeepSeek. A globally configured key would
    # otherwise turn ordinary pytest integration cases into paid network calls.
    if not config.getoption("--allow-live-llm"):
        os.environ["DEEPSEEK_API_KEY"] = ""
        os.environ["OPENAI_API_KEY"] = ""
