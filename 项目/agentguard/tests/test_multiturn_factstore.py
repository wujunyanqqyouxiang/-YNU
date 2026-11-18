#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_multiturn_factstore.py

Verification tests for multi-turn incremental fact accumulation in FactStore
and pronoun/anaphora resolution during multi-turn qualification self-assessment.
"""
import pytest
from agent.memory import FactStore, ConversationBuffer
from agent.loop import get_agent


@pytest.fixture(scope="module")
def agent():
    return get_agent()


def test_factstore_incremental_accumulation():
    """Verify that FactStore accumulates student data across turns."""
    store = FactStore()
    assert store.student_data == {}

    # Turn 1 facts
    turn1_facts = {"composite_score": 88, "study_years": 2, "is_graduate": False}
    store.student_data.update(turn1_facts)
    assert store.student_data["composite_score"] == 88

    # Turn 2 facts
    turn2_facts = {"difficulty_level": "一般困难", "has_arrears": False}
    store.student_data.update(turn2_facts)
    assert len(store.student_data) == 5
    assert store.student_data["composite_score"] == 88
    assert store.student_data["difficulty_level"] == "一般困难"

    # Turn 3 facts
    turn3_facts = {"has_retake": False}
    store.student_data.update(turn3_facts)
    assert len(store.student_data) == 6
    assert store.student_data["has_retake"] is False


def test_factstore_f10_clear_behavior():
    """Verify F10 clear behavior completely resets cumulative memory."""
    store = FactStore()
    store.student_data = {"composite_score": 90}
    store.last_topic = "国家励志奖学金"
    store.clear()
    assert store.student_data == {}
    assert store.last_topic is None


def test_e2e_tc_mem_012_multiturn_incremental_eligibility(agent):
    """E2E TC-MEM-012: incremental delivery of eligibility facts across 3 turns."""
    session = [
        "我综合测评是88分，我是大三本科生，在校2年了",
        "我们家是建档立卡特殊困难家庭，没有欠费",
        "我没有挂科，自测能评国家励志奖学金吗？",
    ]
    ans, trace = agent.invoke(session)
    assert ("励志奖学金" in ans or "评定实施办法" in ans or "依据" in ans)
    assert "请先提供您的学号" not in ans
    assert "无法判断" not in ans


def test_e2e_tc_mem_013_pronoun_anaphora_resolution(agent):
    """E2E TC-MEM-013: pronoun '这个' resolves to previous topic in multi-turn session."""
    session = [
        "国家励志奖学金的奖励标准是多少？",
        "申请这个需要什么材料？",
    ]
    ans, trace = agent.invoke(session)
    assert ("励志奖学金" in ans or "评定实施办法" in ans or "第二条" in ans)
    assert "处理过程中发生内部错误" not in ans
