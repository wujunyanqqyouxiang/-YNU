#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""conftest.py · 让 pytest 从 agentguard/ 根目录导入包"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # agentguard/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
