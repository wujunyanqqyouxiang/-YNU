"""Helpers for planning sourced campus activities against a user-entered timetable."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo


SHANGHAI = ZoneInfo("Asia/Shanghai")
_CLOCK_RANGE_RE = re.compile(
    r"(?<!\d)(\d{1,2})[:：](\d{2})\s*(?:-|–|—|~|～|至|到)\s*"
    r"(\d{1,2})[:：](\d{2})(?!\d)"
)
_DAY_RE = re.compile(r"(?:星期|周)([一二三四五六日天])")
_DAY_INDEX = {"一": 0, "二": 1, "三": 2, "四": 3,
              "五": 4, "六": 5, "日": 6, "天": 6}


def _clock_range(text: str) -> tuple[time, time] | None:
    matches = list(_CLOCK_RANGE_RE.finditer(text or ""))
    if len(matches) != 1:
        return None
    match = matches[0]
    h1, m1, h2, m2 = (int(value) for value in match.groups())
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    start, end = time(h1, m1), time(h2, m2)
    return (start, end) if start < end else None


def parse_weekly_schedule(value: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Read explicit weekly weekday/time ranges; never infer a class period."""
    slots: list[dict[str, Any]] = []
    notes: list[str] = []
    for segment in re.split(r"[\n;；]+", value or ""):
        segment = segment.strip()
        if not segment:
            continue
        days = list(_DAY_RE.finditer(segment))
        ranges = list(_CLOCK_RANGE_RE.finditer(segment))
        if not days or not ranges:
            notes.append("有未识别的课表片段；请按“周一 09:00-10:30”格式填写。")
            continue
        day_values = list(dict.fromkeys(_DAY_INDEX[m.group(1)] for m in days))
        if len(days) >= 2:
            connector = segment[days[0].end():days[1].start()]
            if re.search(r"(?:到|至|[-—–])", connector):
                first, last = _DAY_INDEX[days[0].group(1)], _DAY_INDEX[days[1].group(1)]
                expanded: list[int] = []
                current = first
                while True:
                    expanded.append(current)
                    if current == last:
                        break
                    current = (current + 1) % 7
                day_values = expanded
        for match in ranges:
            h1, m1, h2, m2 = (int(value) for value in match.groups())
            if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
                notes.append(f"课表时段格式无效：{match.group(0)}")
                continue
            start, end = time(h1, m1), time(h2, m2)
            if start >= end:
                notes.append(f"课表结束时间需晚于开始时间：{match.group(0)}")
                continue
            for weekday in day_values:
                slots.append({"weekday": weekday, "start": start, "end": end})
    return slots, notes


def _as_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except (TypeError, ValueError):
        return None


def _activity_dates(row: dict[str, Any], start: date, end: date) -> list[date]:
    occurrences = row.get("occurrence_dates") or []
    parsed = [d for d in (_as_date(value) for value in occurrences)
              if d is not None and start <= d <= end]
    if parsed:
        return sorted(set(parsed))
    event_start, event_end = _as_date(row.get("start_date")), _as_date(row.get("end_date"))
    if event_start and event_end and event_start == event_end and start <= event_start <= end:
        return [event_start]
    return []


def _ics_escape(value: str) -> str:
    return (str(value).replace("\\", "\\\\").replace("\r\n", "\\n")
            .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))


def _fold_ics_line(line: str) -> list[str]:
    """Fold UTF-8 lines to the RFC 5545 octet limit without splitting a character."""
    out: list[str] = []
    current = ""
    size = 0
    for char in line:
        encoded_size = len(char.encode("utf-8"))
        if size + encoded_size > 72 and current:
            out.append(current)
            current, size = " ", 1
        current += char
        size += encoded_size
    out.append(current)
    return out


def build_ics(events: list[dict[str, Any]]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//YunXiaoZhu//Activity Planner//ZH",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:云小助校园活动计划"]
    for event in events:
        event_date = date.fromisoformat(event["date"])
        local_start = datetime.combine(event_date, event["start_time"], tzinfo=SHANGHAI)
        local_end = datetime.combine(event_date, event["end_time"], tzinfo=SHANGHAI)
        start_utc = local_start.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        end_utc = local_end.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        uid_seed = f"{event.get('source_url', '')}|{event.get('title', '')}|{event['date']}"
        uid = hashlib.sha256(uid_seed.encode("utf-8")).hexdigest()[:24] + "@yunxiaozhu"
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{now}",
                      f"DTSTART:{start_utc}", f"DTEND:{end_utc}",
                      f"SUMMARY:{_ics_escape(event.get('title', '校园活动'))}"])
        if event.get("location"):
            lines.append(f"LOCATION:{_ics_escape(event['location'])}")
        description = [f"报名状态：{event.get('registration_label', '原文未提及')}"]
        if event.get("signup_deadline"):
            description.append(f"报名截止：{event['signup_deadline']}")
        if event.get("source_url"):
            description.append(f"原文：{event['source_url']}")
            lines.append(f"URL:{event['source_url']}")
        lines.append(f"DESCRIPTION:{_ics_escape(chr(10).join(description))}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(part for line in lines for part in _fold_ics_line(line)) + "\r\n"


def build_activity_plan(result: dict[str, Any], *, start_date: date,
                        course_schedule: str) -> dict[str, Any]:
    end_date = start_date.fromordinal(start_date.toordinal() + 6)
    slots, schedule_notes = parse_weekly_schedule(course_schedule)
    candidates: list[dict[str, Any]] = []
    export_events: list[dict[str, Any]] = []
    registration_labels = {
        "open": "报名中", "closed": "已截止", "not_required": "无需报名",
        "unknown": "原文未明确", "planned": "未开放报名",
    }
    for raw in result.get("items") or []:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "校园活动")
        dates = _activity_dates(raw, start_date, end_date)
        clock = _clock_range(str(raw.get("time_text") or ""))
        conflicts: list[str] = []
        safe_dates: list[date] = []
        if not slots:
            status = "未核课表" if not (course_schedule or "").strip() else "课表格式未识别"
        elif not dates or not clock:
            status = "待核对时间"
        else:
            start_clock, end_clock = clock
            for event_date in dates:
                collision = any(
                    slot["weekday"] == event_date.weekday()
                    and start_clock < slot["end"] and end_clock > slot["start"]
                    for slot in slots
                )
                if collision:
                    conflicts.append(event_date.isoformat())
                else:
                    safe_dates.append(event_date)
            if conflicts and safe_dates:
                status = "部分时段冲突"
            elif conflicts:
                status = "与课表冲突"
            else:
                status = "时段不冲突"

        registration_status = str(raw.get("registration_status") or "unknown")
        registration_label = registration_labels.get(registration_status, "原文未明确")
        location = (raw.get("location") or raw.get("campus")
                    or ("线上" if raw.get("format") == "线上" else "原文未提供"))
        event_start, event_end = _as_date(raw.get("start_date")), _as_date(raw.get("end_date"))
        if dates:
            date_label = "、".join(value.isoformat() for value in dates)
        elif event_start and event_end and event_start != event_end:
            date_label = f"{event_start.isoformat()} 至 {event_end.isoformat()}（原文未列具体场次）"
        elif event_start:
            date_label = event_start.isoformat()
        else:
            date_label = "活动日期或具体场次未明确"
        time_label = str(raw.get("time_text") or "原文未提供具体时刻")
        deadline = raw.get("signup_deadline") or "原文未提及"
        candidate = {
            "title": title,
            "date_label": date_label,
            "time_label": time_label,
            "location": str(location),
            "campus": raw.get("campus"),
            "registration_label": registration_label,
            "signup_deadline": deadline,
            "status": status,
            "conflict_dates": conflicts,
            "source_name": raw.get("source_name") or "活动来源",
            "source_url": raw.get("source_url"),
            "verified_at": raw.get("verified_at"),
            "summary": raw.get("summary") or "",
        }
        if slots and clock and safe_dates and registration_status != "closed":
            for event_date in safe_dates:
                export_events.append({
                    "title": title, "date": event_date.isoformat(),
                    "start_time": clock[0], "end_time": clock[1],
                    "location": raw.get("location") or raw.get("campus"),
                    "source_url": raw.get("source_url"),
                    "registration_label": registration_label,
                    "signup_deadline": raw.get("signup_deadline"),
                })
        candidates.append(candidate)

    candidates.sort(key=lambda item: (item["date_label"], item["time_label"], item["title"]))
    export_events.sort(key=lambda item: (item["date"], item["start_time"], item["title"]))
    notices = []
    for notice in (result.get("filters") or {}).get("notices") or []:
        if str(notice).startswith("筛选字段覆盖不完整（活动日期"):
            notices.append(
                "活动目录的日期字段覆盖不完整；未标注日期的记录无法纳入这一周的筛选，"
                "因此结果不代表该周所有校园活动。"
            )
        else:
            notices.append(str(notice))
    if not course_schedule.strip():
        notices.append("未填写每周课表时段，当前只列出活动候选，不判断是否与课程冲突，也不生成日历文件。")
    elif not slots:
        notices.extend(schedule_notes or ["没有识别到可比较的课表时段；请按“周一 09:00-10:30”填写。"])
    else:
        notices.extend(schedule_notes)
    if any(item["registration_label"] == "已截止" for item in candidates):
        notices.append("目录标注报名已截止的活动会显示出来供核对，但不会加入日历导出。")
    for item in candidates:
        if item["status"] == "待核对时间":
            item["comparison_note"] = "原文没有可用于比对的单日场次和完整起止时刻；请打开来源确认。"
        elif item["status"] == "与课表冲突":
            item["comparison_note"] = "与已填写的课程时段重叠。"
        elif item["status"] == "部分时段冲突":
            item["comparison_note"] = "部分场次与课程重叠；日历只导出未冲突场次。"
        elif item["status"] == "时段不冲突":
            item["comparison_note"] = "按已填写的每周课表，未发现时间重叠。"
            if item["registration_label"] == "已截止":
                item["comparison_note"] += "目录标注报名已截止，不加入日历导出。"
        elif item["status"] == "未核课表":
            item["comparison_note"] = "需要填写每周课程时间后才能检查冲突。"
        else:
            item["comparison_note"] = "课表时段格式未识别；请按“周一 09:00-10:30”填写。"
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "items": candidates,
        "count": len(candidates),
        "conflict_count": sum(item["status"] == "与课表冲突" for item in candidates),
        "partial_conflict_count": sum(item["status"] == "部分时段冲突" for item in candidates),
        "review_count": sum(item["status"] in {"待核对时间", "未核课表", "课表格式未识别"}
                             for item in candidates),
        "export_count": len(export_events),
        "calendar_ics": build_ics(export_events) if export_events else "",
        "notices": list(dict.fromkeys(note for note in notices if note)),
        "catalog_synced_at": result.get("catalog_synced_at"),
        "sync_status": result.get("sync_status"),
    }
