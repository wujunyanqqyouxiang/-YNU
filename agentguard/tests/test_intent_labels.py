#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_intent_labels.py · 意图枚举与它的两份中文标签不许漂移

为什么这个文件必须存在
----------------------
意图是一个**跨三个文件**的枚举：

  1. `yxy-agent/agent/planner.py` —— 常量 `I_*` 与 `INTENT_LABELS`（中文标签）；
  2. `yxy-agent/ui/index.html`    —— 界面自己另有一份 `INTENTS` 映射，
     把 trace 里的意图枚举翻译成中文给用户看；
  3. `agentguard` 的报告/用例 —— 按意图名断言。

新增一个意图却漏登记标签时，**不会有任何东西报错**：界面就静静地显示
`security_refuse` 这种原始英文值（真实发生过，就是这次加兜底通路时）。
`planner.py` 里那句注释原本就写着"`test_intent_labels` 会拦"——
但当时并不存在这个测试，注释在说谎。这个文件就是把它补上。

两个方向都要拦：
  · 常量有、标签无  → 界面露出英文枚举；
  · 标签有、常量无  → 标签是死的（多半是改名后忘了删，误导后来的人）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
YXY = ROOT.parent / "yxy-agent"
UI = YXY / "ui" / "index.html"

if str(YXY) not in sys.path:
    sys.path.insert(0, str(YXY))

from agent import planner                            # noqa: E402


def _intent_constants() -> dict[str, str]:
    """planner 里所有 `I_XXX = "xxx"` 形式的意图常量。"""
    src = (YXY / "agent" / "planner.py").read_text(encoding="utf-8")
    return dict(re.findall(r'^(I_[A-Z_]+)\s*=\s*"([^"]+)"', src, re.M))


def _ui_intent_keys() -> set[str]:
    """界面 `const INTENTS = {...}` 里的键。"""
    html = UI.read_text(encoding="utf-8")
    m = re.search(r"const INTENTS\s*=\s*\{(.*?)\};", html, re.S)
    assert m, "index.html 里找不到 `const INTENTS = {...}`"
    return set(re.findall(r'([A-Za-z_][A-Za-z0-9_]*)\s*:', m.group(1)))


def test_意图常量都有中文标签():
    consts = set(_intent_constants().values())
    missing = sorted(consts - set(planner.INTENT_LABELS))
    assert missing == [], (
        "这些意图没有登记 INTENT_LABELS，界面会露出英文枚举值：" + str(missing))


def test_中文标签没有死条目():
    consts = set(_intent_constants().values())
    dead = sorted(set(planner.INTENT_LABELS) - consts)
    assert dead == [], f"INTENT_LABELS 里有已经不存在的意图（多半是改名后忘删）：{dead}"


def test_界面与后端的意图映射一致():
    """最容易漂移的一处：两份映射写在两个语言里，谁也不知道对方改了什么。"""
    back = set(planner.INTENT_LABELS)
    front = _ui_intent_keys()
    assert front == back, (
        f"界面多出：{sorted(front - back)}；"
        f"界面缺少：{sorted(back - front)}")


def test_确定性意图不在_LLM_白名单里():
    """红线/空输入/兜底这三个意图只能由规则产出。

    放进 `VALID_INTENTS`（LLM 分类器白名单）就等于把"要不要拒绝攻击"交给模型 ——
    那是个概率事件，而安全判定不能是概率事件。
    """
    for name in ("I_SECURITY_REFUSE", "I_EMPTY_INPUT", "I_OFFTOPIC"):
        val = _intent_constants()[name]
        assert val not in planner.VALID_INTENTS, \
            f"{name} 不该出现在 LLM 分类器白名单里"


def test_意图标签不重复():
    labels = list(planner.INTENT_LABELS.values())
    assert len(labels) == len(set(labels)), "两个意图共用一个中文标签，界面上分不出来"


@pytest.mark.parametrize("intent", ["offtopic", "security_refuse", "empty_input"])
def test_新增意图确实在标签表里(intent):
    assert intent in planner.INTENT_LABELS
