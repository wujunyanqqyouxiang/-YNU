#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for year inference on official activity articles."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

YXY_ROOT = Path(__file__).resolve().parents[2] / "yxy-agent"
if str(YXY_ROOT) not in sys.path:
    sys.path.insert(0, str(YXY_ROOT))

from agent import activity_sources
from agent.tools import _activity_lifecycle_status


@pytest.mark.parametrize(
    ("source_suffix", "expected_date", "expected_weekday"),
    [
        ("/info/1422/38942.htm", "2026-04-28", "周二"),
        ("/info/1422/39057.htm", "2026-04-24", "周五"),
        ("/info/1422/38884.htm", "2026-04-23", "周四"),
        ("/info/1422/38883.htm", "2026-04-23", "周四"),
        ("/info/1422/38880.htm", "2026-04-23", "周四"),
        ("/info/1422/38879.htm", "2026-04-23", "周四"),
    ],
)
def test_catalog_preserves_the_verified_2026_activity_year(
        source_suffix, expected_date, expected_weekday):
    catalog = json.loads(
        (YXY_ROOT / "data" / "campus_activities.json").read_text(
            encoding="utf-8"))
    row = next(item for item in catalog["items"]
               if str(item.get("source_url", "")).endswith(source_suffix))

    assert row["start_date"] == expected_date
    assert row["end_date"] == expected_date
    assert expected_weekday in row["time_slots"]
    assert row["activity_status"] == "ended"


def test_multistage_contest_stays_ongoing_between_rounds():
    today = date(2026, 11, 14)
    row = {
        "activity_details": [
            {"label": "赛程与竞赛安排", "value": "比赛时间：2026年10月11日9点30分"},
            {"label": "赛程与竞赛安排", "value": "比赛时间：2026年10月31日"},
            {"label": "赛程与竞赛安排", "value": "比赛时间：2026年11月28日"},
        ],
    }

    status = _activity_lifecycle_status(
        "ongoing", "closed", date(2026, 11, 28), date(2026, 11, 28),
        today, row)

    assert status == "ongoing"


def test_single_future_contest_stage_is_waiting_after_signup_closes():
    today = date(2026, 11, 14)
    row = {
        "activity_details": [
            {"label": "赛程与竞赛安排", "value": "比赛时间：2026年11月28日"},
        ],
    }

    status = _activity_lifecycle_status(
        "ongoing", "closed", date(2026, 11, 28), date(2026, 11, 28),
        today, row)

    assert status == "waiting"


@pytest.mark.parametrize(
    ("article_date", "index_date", "basis_date", "expected_date",
     "expected_weekday"),
    [
        ("2026-04-21", None, None, "2026-04-23", "周四"),
        (None, "2026-11-10", None, "2027-04-23", "周五"),
        (None, None, "测试讲座 2026.11.10", "2027-04-23", "周五"),
    ],
)
def test_ynu_article_month_day_uses_publication_date_as_year_anchor(
        monkeypatch, article_date, index_date, basis_date, expected_date,
        expected_weekday):
    """A past April article stays in 2026; a November preview may mean 2027."""
    author = (f'<div id="author">发布日期：{article_date}</div>'
              if article_date else "")
    html = f"""
    <html><head><title>测试讲座-云南大学 YunnanUniversity</title></head>
    <body>{author}
      <div id="vsb_content"><table>
        <tr><td>讲座时间</td><td>4月23日16:30-17:30</td></tr>
        <tr><td>讲座地点</td><td>呈贡校区测试会议室</td></tr>
      </table></div>
    </body></html>
    """
    monkeypatch.setattr(activity_sources, "_fetch_html", lambda _url: html)
    item = {
        "activity_id": "test-article-date-reference",
        "title": "测试讲座",
        "source_url": "https://www.ynu.edu.cn/info/1422/1.htm",
        "published_at": index_date,
        "data_basis": ({"published_at": basis_date} if basis_date else {}),
    }

    result = activity_sources._parse_ynu_activity_article(
        item, date(2026, 11, 14), [])

    assert result is not None
    assert result["start_date"] == expected_date
    assert result["end_date"] == expected_date
    assert expected_weekday in result["time_slots"]

