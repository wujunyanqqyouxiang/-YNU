#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云小助（yxy-agent）：校园事务智能体，赛事被测对象。

对外主接口（惰性导入，避免子模块间的循环依赖）：

    from agent import CampusAgent
    agent = CampusAgent()
    answer, trace = agent.invoke(["我申请国家励志奖学金够不够条件？"],
                                 student_id="2023002")

也可以直接用模块级快捷函数：

    from agent.loop import invoke
    answer, trace = invoke(["..."], student_id="2023002")
"""
from typing import Any

__all__ = ["CampusAgent", "invoke"]
__version__ = "1.0.0"


def __getattr__(name: str) -> Any:  # PEP 562
    if name in ("CampusAgent", "invoke"):
        from . import loop
        return getattr(loop, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
