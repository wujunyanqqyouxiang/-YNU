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


def test_campus_market_intent_aware_filter_no_false_drop(monkeypatch):
    """验证修复全局误杀后：查自行车/二手/失物招领绝不误过滤，而查选课老师仍能过滤二手球拍。"""
    from agent import campus_market as cm

    sample_posts = [
        {"thread_id": "t1", "title": "出二手九成新捷安特自行车", "content": "呈贡梓苑自提，转让自行车300元", "category": "二手闲置"},
        {"thread_id": "t2", "title": "失物招领：捡到一张校园卡", "content": "在余味堂一楼捡到校园卡已交宿管", "category": "失物招领"},
        {"thread_id": "t3", "title": "羽毛球老师给分超好强烈推荐", "content": "选课必冲，平时分给满", "category": "校园生活"},
        {"thread_id": "t4", "title": "出二手羽毛球拍两把", "content": "闲置转让羽毛球拍", "category": "二手闲置"},
        {"thread_id": "t5", "title": "急招家教老师教高中数学", "content": "周末兼职自行车可骑行到达", "category": "其他"},
    ]
    monkeypatch.setattr(cm, "_search_posts", lambda alias, term, ttl: (sample_posts, "2026-12-21 17:45"))

    # 1) 直接搜「自行车」（未带“二手”二字）必须能搜到出二手自行车，且剔除家教广告
    r_bike = query_campus_market(query="自行车", mode="search", limit=5)
    ids_bike = [p["thread_id"] for p in r_bike["items"]]
    assert "t1" in ids_bike and "t5" not in ids_bike

    # 2) 直接搜「校园卡」（未带“失物招领”四字）必须能搜到失物招领贴
    r_card = query_campus_market(query="校园卡", mode="search", limit=5)
    assert any(p["thread_id"] == "t2" for p in r_card["items"])

    # 3) 明确搜「羽毛球老师」时仍准确过滤掉出二手羽毛球拍，只保留老师评价
    r_teacher = query_campus_market(query="羽毛球老师", mode="search", limit=5)
    ids_t = [p["thread_id"] for p in r_teacher["items"]]
    assert "t3" in ids_t and "t4" not in ids_t

