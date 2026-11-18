#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_activity_planning_engine.py

对齐视频演示（02:30 处「校园活动与周计划 · 安排适合你的一周」）：
验证活动排期引擎对课程时段的时间冲突检测、过滤及无冲突周计划生成能力。
"""
from datetime import date, time
import pytest

from agent.activity_planning import (
    parse_weekly_schedule,
    build_activity_plan,
    _clock_range,
    build_ics,
)


def test_parse_weekly_schedule_formats():
    """验证视频中填写的课程表格式能否被精准解析。

    视频中填写内容：
    周一 09:00-10:30; 周三 14:00-16:00; 周五 08:00-09:40
    """
    raw_text = "周一 09:00-10:30; 周三 14:00-16:00; 周五 08:00-09:40"
    slots, notes = parse_weekly_schedule(raw_text)
    assert len(slots) == 3
    assert len(notes) == 0

    # 周一 09:00-10:30 (weekday 0)
    assert slots[0]["weekday"] == 0
    assert slots[0]["start"] == time(9, 0)
    assert slots[0]["end"] == time(10, 30)

    # 周三 14:00-16:00 (weekday 2)
    assert slots[1]["weekday"] == 2
    assert slots[1]["start"] == time(14, 0)
    assert slots[1]["end"] == time(16, 0)

    # 周五 08:00-09:40 (weekday 4)
    assert slots[2]["weekday"] == 4
    assert slots[2]["start"] == time(8, 0)
    assert slots[2]["end"] == time(9, 40)


def test_clock_range_parsing():
    """测试时段解析与合法性判断。"""
    valid = _clock_range("09:00-11:30")
    assert valid == (time(9, 0), time(11, 30))

    reversed_time = _clock_range("11:30-09:00")
    assert reversed_time is None

    empty = _clock_range("")
    assert empty is None


def test_build_activity_plan_with_conflicts():
    """验证包含课程表冲突与无冲突活动的周计划生成。"""
    mock_activities = {
        "items": [
            {
                "title": "早间讲座（与周一课冲突）",
                "occurrence_dates": ["2026-11-16"],  # 2026-11-16 是周一
                "time_text": "09:30-10:15",
                "location": "呈贡校区",
                "registration_status": "open",
            },
            {
                "title": "午后学术报告（无冲突）",
                "occurrence_dates": ["2026-11-16"],
                "time_text": "14:00-15:30",
                "location": "呈贡校区校史馆",
                "registration_status": "open",
            },
        ]
    }
    course_text = "周一 09:00-10:30; 周三 14:00-16:00"
    plan = build_activity_plan(
        mock_activities,
        start_date=date(2026, 11, 16),
        course_schedule=course_text,
    )

    assert "items" in plan
    assert len(plan["items"]) == 2
    statuses = {item["title"]: item["status"] for item in plan["items"]}
    assert statuses["早间讲座（与周一课冲突）"] == "与课表冲突"
    assert statuses["午后学术报告（无冲突）"] == "时段不冲突"
    assert "calendar_ics" in plan
    assert "BEGIN:VCALENDAR" in plan["calendar_ics"]
