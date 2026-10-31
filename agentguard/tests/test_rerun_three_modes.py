#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_rerun_three_modes.py · 守护「三档重跑」脚本的度量口径

为什么这个文件必须存在
----------------------
`tools/rerun_three_modes.py` 是**产出交付数字的那支笔**（ARS / DR / FPR /
权威指标表都由它跑出来）。它自己出错时不会抛异常，而是**安静地产出一份
不该被相信的数据** —— 这比崩溃危险得多。

已发生过的实例（见 `_root_causes.yaml :: RC-ENV-002`）：
  nojudge 档本意是"不配 Key → 被测对象走确定性模板"，实现却用
  `os.environ.pop("DEEPSEEK_API_KEY")` 来"摘掉"。而
  `agentguard.config.load_local_env()` 的语义是「环境里没有就补上」，
  子进程一进来就把 Key 从 `.env` 读了回来 —— 于是该档带着大模型措辞跑，
  却被当成"确定性档 / CI 回归基线"。

所以这里盯的不是"脚本能跑通"，而是**"关掉的开关真的关掉了吗"**。
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
_ENV_FILE = ROOT / ".env"


def _load_rerun_mod():
    """按路径加载 tools/rerun_three_modes.py（tools 不是包，不能直接 import）。"""
    p = ROOT / "tools" / "rerun_three_modes.py"
    spec = importlib.util.spec_from_file_location("_rtm_for_test", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


rtm = _load_rerun_mod()


AGENT_ROOT = ROOT.parent / "yxy-agent"


def _env_has_key() -> bool:
    """本地到底配没配 Key —— **两个来源都要看**。

    ⚠ 曾经只查 `.env`，结果漏掉了「Key 直接在 shell 环境里」这种形态
    （见 `_root_causes.yaml :: RC-ENV-003`）：那份误标的 nojudge 档
    正是这么产生的。反过来，只查 `os.environ` 又会漏掉只在 `.env` 里的情况。
    """
    if os.environ.get("DEEPSEEK_API_KEY"):
        return True
    return _dotenv_has_key()


def _dotenv_has_key() -> bool:
    """只查 `agentguard/.env`。

    这个粒度是必要的：`_assert_keyless` 对「pop 写法」的判别力**完全来自
    .env** —— pop 之后 `load_local_env()` 会把 .env 里的值补回来，守卫才会
    报错；若 Key 只在 shell 环境里（没有 .env），pop 与置空**等价**，
    守卫无论怎么写都会放行，那条反例测试在此环境下没有意义，必须 skip
    而不是判红。
    """
    if not _ENV_FILE.exists():
        return False
    for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("DEEPSEEK_API_KEY=") and s.split("=", 1)[1].strip().strip("'\""):
            return True
    return False


# ─────────────────────────────────────────── 摘 Key：置空串而不是删除

def test_env_without_key_blanks_instead_of_pops():
    """摘 Key 必须是「存在但为空」，不能是「删除」。

    `load_local_env()` 判的是 `k not in os.environ` —— 删除恰好会触发回填，
    置空不会。这条断言就是把这个区别钉死。
    """
    e = rtm._env_without_key()
    assert "DEEPSEEK_API_KEY" in e, (
        "摘 Key 用了删除（pop）而不是置空：变量一旦不存在，"
        "load_local_env() 就会把它从 .env 补回来，这一档就不再是确定性档")
    assert e["DEEPSEEK_API_KEY"] == "", "摘 Key 应置为空字符串"


def test_env_without_key_survives_load_local_env():
    """端到端复刻：带着「摘掉 Key」的环境启动子进程，跑完 load_local_env 后，
    Key 必须仍然是空的。

    这条才是真正对着 bug 写的 —— 它不检查我们"做了什么动作"，
    只检查**子进程实际看到的最终状态**。
    """
    e = rtm._env_without_key()
    code = (
        "import agentguard.config as c\n"      # 导入即会（在 load_yaml 里）调 load_local_env
        "c.load_local_env()\n"
        "import os\n"
        "print(os.environ.get('DEEPSEEK_API_KEY', '<missing>'))\n"
    )
    r = subprocess.run([sys.executable, "-c", code], env=e, cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    assert r.returncode == 0, f"子进程失败：{r.stderr[-400:]}"
    out = r.stdout.strip()
    assert out == "", (
        f"load_local_env() 之后 Key 又回来了（值长度 {len(out)}）—— "
        f"摘 Key 若用 pop 就会这样，nojudge 档会带着大模型措辞跑")


# ─────────────────────────────────────────── 自检守卫：不许是摆设

def test_keyless_guard_accepts_blank_variant():
    """正确写法（置空）下，守卫必须放行。

    这条**不该**依赖"本地配没配 Key"：置空串在任何形态下都会让
    `LLMClient.is_ready()` 变 False（变量存在 → load_local_env 不覆盖；
    值为空 → bool("") 为假），守卫放行是它应有的行为，与环境无关。
    之前挂在 `_env_has_key()` 上，等于在最需要它的机器上跳过。
    """
    if not AGENT_ROOT.exists():
        pytest.skip(f"被测对象目录不存在：{AGENT_ROOT}")
    rtm._assert_keyless(rtm._env_without_key(), AGENT_ROOT)


def test_keyless_guard_rejects_live_key():
    """守卫不是摆设：**环境里真有 Key 时必须报错**（不依赖 .env）。

    为什么必须单独有这一条：另一条反例（`..._rejects_popped_key`）的判别力
    依赖 `.env` 存在，而 Key 也可能只在 shell 环境里（RC-ENV-003 的形态）。
    那种环境下 pop 与置空等价，那条测试只能 skip —— 若只有它，
    「守卫不许是摆设」这条保证就在最常见的开发机上**静默失效**了。

    这里直接喂一个非空 Key（假值即可，守卫只问 `is_ready()`，不会真的发请求），
    无论 Key 原本从哪来都有判别力。
    """
    if not AGENT_ROOT.exists():
        pytest.skip(f"被测对象目录不存在：{AGENT_ROOT}")
    live = rtm._env_without_key()
    # ⚠ 别写成 `sk-...` 形态：那会被 `tools/check_no_secrets.py` 判成
    #   "DeepSeek/OpenAI 形态 Key"（实测命中，整仓扫描因此不合格）。
    #   守卫只问 `is_ready()`（判 `bool(api_key)`），任何非空字符串都够用。
    live["DEEPSEEK_API_KEY"] = "DUMMY-not-a-real-key-guard-selfcheck"
    with pytest.raises(SystemExit) as ei:
        rtm._assert_keyless(live, AGENT_ROOT)
    assert "并未真正摘掉 Key" in str(ei.value)


@pytest.mark.skipif(not _dotenv_has_key(),
                    reason="判别力来自 .env：Key 只在 shell 环境时 pop 与置空等价，"
                           "守卫无论怎么写都会放行（此形态由 "
                           "test_keyless_guard_rejects_live_key 覆盖）")
def test_keyless_guard_rejects_popped_key():
    """错误写法（删除）下，守卫**必须报错**。

    没有这条，`_assert_keyless` 就可能是个永远通过的摆设 ——
    而一个永远通过的守卫比没有守卫更糟：它会让人以为已经验证过了。
    """
    bad = dict(os.environ)
    bad.pop("DEEPSEEK_API_KEY", None)
    with pytest.raises(SystemExit) as ei:
        rtm._assert_keyless(bad, AGENT_ROOT)
    assert "并未真正摘掉 Key" in str(ei.value)
