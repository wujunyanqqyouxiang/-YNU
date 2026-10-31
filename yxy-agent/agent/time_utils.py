"""Shared clock semantics for Yunnan University activity data."""
from datetime import date, datetime, timedelta, timezone

SHANGHAI_TIMEZONE = timezone(timedelta(hours=8), "Asia/Shanghai")


def shanghai_today() -> date:
    """Return the current calendar date in China Standard Time (UTC+08:00)."""
    return datetime.now(SHANGHAI_TIMEZONE).date()