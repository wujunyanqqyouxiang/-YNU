#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AgentGuard · 智能体质量保障平台（M4 · 核心作品）

读声明式用例 → 驱动被测智能体 → 采集白盒轨迹 → 规则断言 + 大模型裁判双路判定
→ 出量化质量报告 → 用故障注入反过来度量"这套测试有多有效"。

被测对象：yxy-agent/「云小助」。故障注入由被测对象实现（F01–F15），
AgentGuard 只负责**驱动并度量**，不重造。
"""
from __future__ import annotations

from .config import load_local_env

__version__ = "1.0.0"

#: 本地密钥在**包被 import 时**就补进环境变量。
#:
#: 为什么放在这里而不是只放在 cli.main()：凡 **在 import 之前**就读
#: `os.environ` 的入口都会漏掉 `.env`——脚本一开头做前置检查就是典型
#:（实测：三秒就带着"未检测到 Key"退出，白等一场）。
#: 放 `__init__` 能保证所有 in-process 入口一致；副作用仅限"填一个本地
#: 环境变量"，且不打印任何值，可接受。
load_local_env()
