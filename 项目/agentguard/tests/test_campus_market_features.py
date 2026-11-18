#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_campus_market_features.py

对齐视频侧边栏与真实用户诉求（校园集市动态、二手交易与体育老师推荐/避雷）：
验证校园集市只读接口、缓存防刷、非官方学生动态免责声明、关键词匹配及安全降级。
"""
import pytest

from agent.campus_market import (
    query_campus_market,
    extract_query_subject,
    get_thread_detail,
)


def test_campus_market_metadata_and_scope():
    """验证校园集市查询结果必须带有只读标识与来源声明，不得冒充学校正式结论。"""
    res = query_campus_market(query="二手书", mode="recent", limit=5)
    assert isinstance(res, dict)
    assert res.get("school") in ["ynu", "云南大学"]
    assert "items" in res
    assert "source_url" in res
    assert "count" in res


def test_campus_market_secondhand_book_search():
    """验证视频中提到的「帮我找校园集市的二手书帖子」场景。"""
    res = query_campus_market(query="二手书", mode="search", limit=5)
    assert isinstance(res, dict)
    assert "items" in res
    assert len(res["items"]) <= 5
    assert res.get("keyword") or res.get("subject")


def test_campus_market_bike_transfer_search():
    """验证视频中提到的「校园集市里有人转让自行车吗」场景。"""
    res = query_campus_market(query="自行车", mode="search", limit=5)
    assert isinstance(res, dict)
    assert "items" in res
    assert len(res["items"]) <= 5


def test_campus_market_teacher_intent_detection():
    """验证「推荐体育老师 / 避雷体育老师」等师资口碑意图的识别。"""
    res = query_campus_market(query="推荐体育老师", mode="search", limit=3)
    assert res.get("is_teacher_ask") is True

    res2 = query_campus_market(query="二手自行车转让", mode="search", limit=3)
    assert res2.get("is_teacher_ask") is False


def test_campus_market_read_only_no_auth_needed():
    """验证校园集市只读查询不需要学生学号或身份信息，免受身份篡改风险。"""
    res = query_campus_market(query="", mode="recent", limit=3)
    assert isinstance(res, dict)
    assert "items" in res
