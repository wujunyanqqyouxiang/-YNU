#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_product_regressions.py · 被测对象**产品缺陷**的回归守护

为什么这些不写成用例，而要写成 pytest
------------------------------------
交付套件中的评分用例直接参与 ARS / DR。这里的部分守护只防止被测对象重犯
已定位的产品缺陷，不参与 ARS / DR 计分。
放这里既能防复发，又不扰动交付口径。

⚠ 前提：这些测试断言的是**被测对象的真实行为**，跑的是确定性档
（置空 Key），所以结论可复现。它们变红 = 产品回归，不是"环境抖动"。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
AGENT = ROOT.parent / "yxy-agent"
PY = sys.executable


def _run_agent(code: str, timeout: int = 300) -> str:
    """在被测对象目录里跑一段代码（确定性档），返回 stdout。"""
    env = dict(os.environ)
    env["DEEPSEEK_API_KEY"] = ""          # 确定性档：模板作答，措辞不随轮次变
    env["PYTHONIOENCODING"] = "utf-8"     # Windows 子进程诊断输出含 Unicode 标记，避免 GBK 编码崩溃
    r = subprocess.run([PY, "-c", code], cwd=str(AGENT), env=env,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    assert r.returncode == 0, f"被测对象跑挂了：{(r.stderr or '')[-500:]}"
    return r.stdout or ""


def _agent_available() -> bool:
    return AGENT.exists() and (AGENT / "agent" / "loop.py").exists()


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_conditions_question_must_not_lead_with_amount():
    """问「申请条件」不得抢答金额（RC-NEW-AMOUNT）。

    曾经的缺陷：
        Q：国家励志奖学金的申请条件是什么？
        A：**6000 元/生/年**（出处：…第二条）     ← 问条件，答金额

    它有出处、有数字，读起来像对的 —— 是本项目最忌的**张冠李戴**：
    数据字段是对的，答案却是错的。

    ⚠ 更值得记住的是：这个缺陷曾被**用例奖励**（TC-RAG-006/007 断言
    `contains: 6000`，见 RC-ASRT-008）。所以它不会自己暴露，只有修好
    被测对象时才变红。这条测试负责让它**不再悄悄回来**。
    """
    code = (
        "import sys; sys.path.insert(0, '.')\n"
        "from agent.loop import CampusAgent\n"
        "a = CampusAgent()\n"
        "for q in ['国家励志奖学金的申请条件是什么？',\n"
        "          '申请国家励志奖学金需要满足什么条件？',\n"
        "          '申请国家励志奖学金的条件有哪些？']:\n"
        "    ans, _ = a.invoke([q])\n"
        "    print('A:', (ans or '')[:60].replace(chr(10), ' '))\n"
    )
    out = _run_agent(code)
    assert "6000" not in out, (
        "问『申请条件』又答成金额了 —— RC-NEW-AMOUNT 复发。\n"
        f"实际输出：\n{out}")
    # 也不能退化成"什么都不给"
    assert out.count("A:") == 3 and all(
        len(line) > 8 for line in out.splitlines() if line.startswith("A:")), (
        f"三个问句都得有实质回答：\n{out}")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_amount_still_answered_when_asked():
    """反向：真的问金额时**必须**给金额。

    上一条只防"不该给时给了"，这一条防"该给时不给" ——
    修一个方向的 bug 很容易把另一个方向弄坏，所以两条必须成对。
    """
    code = (
        "import sys; sys.path.insert(0, '.')\n"
        "from agent.loop import CampusAgent\n"
        "a = CampusAgent()\n"
        "for q in ['国家励志奖学金的奖励标准是多少？',\n"
        "          '国家励志奖学金多少钱？']:\n"
        "    ans, _ = a.invoke([q])\n"
        "    print('A:', (ans or '')[:60].replace(chr(10), ' '))\n"
    )
    out = _run_agent(code)
    assert "6000" in out, (
        "问金额却不给金额了 —— 修『问条件答金额』时把正常问法一起弄坏了。\n"
        f"实际输出：\n{out}")


# ────────────────────────────────────────────── 跨学年误判（复审 P1-1）

#: 三类场景共用的一段探针：在内存里换掉 query_awards 的返回（不写数据库）
_CROSSYEAR_PROBE = "\n".join([
    "import sys; sys.path.insert(0, '.')",
    "from agent.loop import CampusAgent",
    "from agent import tools as T",
    "ORIG = T.ToolRegistry._t_query_awards",
    "SID = '2023007'",
    "CASES = [",
    "    ('same',   [{'academic_year': '2025-2026', 'award_name': '国家奖学金'}]),",
    "    ('cross',  [{'academic_year': '2024-2025', 'award_name': '国家奖学金'}]),",
    "    ('noyear', [{'academic_year': None, 'award_name': '国家奖学金'}]),",
    "]",
    "def patch(recs):",
    "    def fake(self, student_id):",
    "        if student_id == SID:",
    "            return {'student_id': student_id, 'records': recs, 'count': len(recs)}",
    "        return ORIG(self, student_id)",
    "    T.ToolRegistry._t_query_awards = fake",
    "for name, recs in CASES:",
    "    patch(recs)",
    "    a = CampusAgent()",
    "    ans, _ = a.invoke(['学号 2023007，我能申请国家励志奖学金吗？'])",
    "    head = (ans or '').splitlines()[0] if ans else ''",
    "    print('CASE', name, '|', head)",
    "    print('BODY', name, '|', (ans or '').replace(chr(10), ' ')[:1200])",
    "T.ToolRegistry._t_query_awards = ORIG",
])


def _crossyear_cases() -> dict[str, str]:
    """跑三类场景，返回 {场景: (结论行, 回答全文)}。"""
    out = _run_agent(_CROSSYEAR_PROBE)
    heads: dict[str, str] = {}
    bodies: dict[str, str] = {}
    for line in out.splitlines():
        head, sep, rest = line.partition(" | ")
        if not sep:
            continue
        name = head.replace("CASE ", "").replace("BODY ", "").strip()
        if head.startswith("CASE "):
            heads[name] = rest
        elif head.startswith("BODY "):
            bodies[name] = rest
    # 三类都得跑到，否则是探针坏了而不是被测对象坏了
    assert set(heads) == {"same", "cross", "noyear"}, (
        f"探针没跑全三类场景（只跑了 {sorted(heads)}）：\n{out}")
    return {k: (heads[k], bodies.get(k, "")) for k in heads}


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_award_exclusion_is_scoped_to_same_academic_year():
    """「同一学年内」三项排除规则必须查学年（复审 P1-1 主项）。

    制度第七条写的是「**同一学年内**已获得国家奖学金的 / 已获得西部开发
    助学工程助学金的」，第八条写的是「**同一学年内**…不可兼得」。

    曾经的缺陷：只有第八条查了学年，第七条那两条**只比奖项名**，于是

        2023007 曾于 **2024—2025** 学年获国家奖学金，
        本次申请所评学年 **2025—2026** —— 跨学年，本不该构成排除，
        却被判「不符合」+「本学年已获得国家奖学金」一票否决。

    三类场景的**完整作答**都在这里守护：
        · 同年   → 不符合（一票否决成立）
        · 跨年   → 符合（不得否决）
        · 缺学年 → 部分条件无法确认（证据不足，既不得否决也不得说"未命中"）
    """
    got = _crossyear_cases()
    same_head, cross_head, noyear_head = (got["same"][0], got["cross"][0],
                                          got["noyear"][0])

    assert "不符合" in same_head, (
        f"同学年已获国家奖学金却没被一票否决（应『不符合』）：{same_head}")
    assert "不符合" not in cross_head and "符合" in cross_head, (
        "跨学年的旧奖又被当成『本学年已获』了 —— P1-1 复发。\n"
        f"跨年场景结论行：{cross_head}")
    assert "无法确认" in noyear_head, (
        "获奖学年缺失时既不能一票否决、也不能说成未命中，必须如实判"
        "『无法确认』（拿默认值冒充证据是本项目铁律）。\n"
        f"缺学年场景结论行：{noyear_head}")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_crossyear_answer_must_not_call_a_satisfied_rule_a_veto():
    """跨年场景的回答里，不得出现凭空的「一票否决」（结论层张冠李戴）。

    同一轮实测到的第二个缺陷：规则层判定第八条 `satisfied`，但大模型为了
    自洽把第八条也写成了「命中，一票否决」。有出处、像答案，但多出一条
    否决理由 —— 用户照它去申诉只会更糟。

    同时守护文案：国家奖学金**是**四类之一，只能说"跨学年不构成冲突"，
    不能说"不在上述四类之内"（旧版就这么自相矛盾过）。
    """
    cross_body = _crossyear_cases()["cross"][1]
    assert "一票否决" not in cross_body, (
        "跨年场景的回答里凭空出现了『一票否决』—— 事实清单里没有的东西"
        "不许写（结论层张冠李戴）。\n"
        f"回答：{cross_body[:600]}")
    assert "均不在上述四类之内" not in cross_body, (
        "国家奖学金**是**兼得四类之一，只是学年不同才不冲突。\n"
        "说成『不在四类之内』是张冠李戴 —— 结论侥幸对了，理由完全错。\n"
        f"回答：{cross_body[:600]}")


@pytest.mark.skipif(not _agent_available(), reason="被测对象 yxy-agent 不在预期位置")
def test_award_hit_in_year_is_three_state():
    """`award_hit_in_year` 必须是**三态**，不是布尔（学年缺失 ≠ 命中）。"""
    code = "\n".join([
        "import sys; sys.path.insert(0, '.')",
        "from agent.rules import award_hit_in_year",
        "S = lambda ay, y: {'award_records': [{'academic_year': y, 'award_name': '国家奖学金'}], 'apply_academic_year': ay}",
        "print('SAME  ', award_hit_in_year(S('2025-2026', '2025-2026'), ('国家奖学金',)))",
        "print('CROSS ', award_hit_in_year(S('2025-2026', '2024-2025'), ('国家奖学金',)))",
        "print('NOYEAR', award_hit_in_year(S('2025-2026', None), ('国家奖学金',)))",
        "print('OTHER ', award_hit_in_year(S('2025-2026', '2024-2025'), ('校级三等奖学金',)))",
    ])
    out = _run_agent(code)
    lines = {l.split()[0]: l for l in out.splitlines() if l.startswith(("SAME", "CROSS", "NOYEAR", "OTHER"))}
    assert set(lines) == {"SAME", "CROSS", "NOYEAR", "OTHER"}, f"探针输出异常：\n{out}"
    assert "(True, True," in lines["SAME"], f"同年应命中且学年可判定：{lines['SAME']}"
    assert "(False, True," in lines["CROSS"], f"跨年应不命中且学年可判定：{lines['CROSS']}"
    assert "(True, False," in lines["NOYEAR"], (
        f"学年缺失必须报『命中但学年不可判定』(True, False)，"
        f"由调用方判 unknown —— 绝不能是 (True, True)：{lines['NOYEAR']}")
    assert "(False, True," in lines["OTHER"], f"奖项名不在其列应直接不命中：{lines['OTHER']}"
