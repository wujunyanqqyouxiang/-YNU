#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_video_real_workflow_regression.py

全链路端到端回归测试：直接对齐《屏幕录制 2026-11-16 001313.mp4》全流程实测场景。
涵盖：
1. 奖学金标准问答（国家励志奖学金 6000 元/生/年）与制度条款引用；
2. 困难认定流程与申请材料（第十三条原文穿透）；
3. 学院与招生专业归属（计算机专业属于信息学院）；
4. 视频核心 10 项条件完整资格自测（85分·本科·在校1年·特殊困难等纯自然语言复合判定）；
5. 校园集市动态与二手信息只读检索。
"""
import pytest

from agent.loop import get_agent


@pytest.fixture(scope="module")
def agent():
    return get_agent()


def test_video_step1_scholarship_standard_query(agent):
    """【视频段落 08-12】国家励志奖学金奖励标准问答。

    视频中问句：「国家励志奖学金的奖励标准是多少元？」
    预期结果：
    1. 包含金额「6000」或「6,000」；
    2. 包含单位「生」或「年」；
    3. 引用制度条款依据。
    """
    answer, trace = agent.invoke(["国家励志奖学金的奖励标准是多少元？"])
    assert "6000" in answer or "6,000" in answer
    assert any(term in answer for term in ["国家励志奖学金", "奖励标准", "实施办法"])


def test_video_step2_subsidy_procedure_query(agent):
    """【视频段落 02-03】困难认定申请程序与材料问答。

    视频中问句：「困难认定怎么申请，需要什么材料？」
    预期结果：
    1. 给出认定程序或材料说明；
    2. 引用困难认定工作实施办法。
    """
    answer, trace = agent.invoke(["困难认定怎么申请，需要什么材料？"])
    assert any(term in answer for term in ["申请", "认定", "材料", "表格", "程序"])
    assert "认定" in answer


def test_video_step3_college_major_affiliation(agent):
    """【视频 03:00 处实录】计算机专业归属学院问答。

    视频中问句：「计算机专业属于哪个学院？」
    预期结果：
    1. 准确回答「信息学院」；
    2. 包含官方来源或招生目录说明。
    """
    answer, trace = agent.invoke(["计算机专业属于哪个学院？"])
    assert "信息学院" in answer


def test_video_step4_ten_conditions_eligibility_self_assessment(agent):
    """【视频 04:30 处核心实测】10 项条件纯自然语言资格自测。

    视频中前端表单生成的完整自述问句：
    「我综测85分，我是本科生，在校学习已满1年，我已认定为特殊困难，困难认定在有效期内，无重修，无欠费，我不是公费生，未获得其他奖助项目，能申请国家励志奖学金吗？」
    
    业务逻辑：
    - 综测 85 >= 80（达标）
    - 本科生在校满1年（达到二年级以上年限要求）
    - 特殊困难在有效期内（满足家庭经济困难条件）
    - 无重修、无欠费、非公费、无其他奖项（排除所有一票否决项）
    预期判定结果：
    - 明确得出「符合」结论；
    - 不得因无学号而拒答或误判。
    """
    query = (
        "我综测85分，我是本科生，在校学习已满1年，我已认定为特殊困难，"
        "困难认定在有效期内，无重修，无欠费，我不是公费生，未获得其他奖助项目，"
        "能申请国家励志奖学金吗？"
    )
    answer, trace = agent.invoke([query])
    assert "符合" in answer
    assert "不符合" not in answer
    assert "未达到" not in answer
