#!/usr/bin/env python3
"""预览或补录云南大学学科竞赛管理系统的历史公告。"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.activity_sources import (  # noqa: E402
    COMPETITION_NOTICE_INDEX_URL,
    _ensure_unique_activity_ids,
    _merge_source_descriptors,
    _save_catalog,
    fetch_competition_notice_archive,
)


def _read_catalog(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"目录文件不存在：{path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法安全读取现有目录：{type(exc).__name__}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("现有目录格式不完整，已停止以免覆盖数据。")
    return payload


_ARCHIVE_ENRICHABLE_FIELDS = (
    "summary", "published_at", "source_name", "start_date", "end_date",
    "time_text", "time_slots", "signup_start_date", "signup_deadline",
    "audience", "registration_method", "registration_status",
    "registration_status_note", "activity_details", "format", "level",
    "category", "interests", "tags",
)


def _has_value(value: Any) -> bool:
    return value not in (None, "", [], {})


def _enrich_existing_record(previous: dict[str, Any],
                            fresh: dict[str, Any],
                            fetched_at: str | None) -> tuple[dict[str, Any], list[str]]:
    """Fill gaps from a freshly parsed official notice without erasing curated data."""
    merged = dict(previous)
    changed: list[str] = []
    for field in _ARCHIVE_ENRICHABLE_FIELDS:
        old_value = previous.get(field)
        fresh_value = fresh.get(field)
        if not _has_value(fresh_value):
            continue
        if field == "registration_status":
            if old_value in (None, "", "unknown") and fresh_value in ("open", "closed"):
                merged[field] = fresh_value
                changed.append(field)
                fresh_note = fresh.get("registration_status_note")
                if _has_value(fresh_note):
                    merged["registration_status_note"] = fresh_note
                    if "registration_status_note" not in changed:
                        changed.append("registration_status_note")
        elif not _has_value(old_value):
            merged[field] = fresh_value
            changed.append(field)

    old_activity_status = previous.get("activity_status")
    fresh_activity_status = fresh.get("activity_status")
    if (old_activity_status in (None, "", "unknown")
            and fresh_activity_status in ("planned", "ongoing", "ended")):
        merged["activity_status"] = fresh_activity_status
        changed.append("activity_status")

    if changed:
        basis = dict(previous.get("data_basis") or {})
        basis["competition_archive_enrichment"] = {
            "fetched_at": fetched_at,
            "fields": sorted(set(changed)),
            "rule": "Filled blank fields and replaced unknown statuses only when the official notice supports a concrete value.",
        }
        merged["data_basis"] = basis
    return merged, sorted(set(changed))


def _apply_archive(path: Path, archive: dict[str, Any]) -> dict[str, Any]:
    catalog = _read_catalog(path)
    items = catalog["items"]
    source_positions = {
        str(item.get("source_id")): index for index, item in enumerate(items)
        if isinstance(item, dict) and item.get("source_id")
    }
    additions = []
    updated = 0
    filled_fields: Counter[str] = Counter()
    for item in archive["items"]:
        source_id = str(item.get("source_id") or "")
        if not source_id:
            continue
        if source_id in source_positions:
            index = source_positions[source_id]
            merged, fields = _enrich_existing_record(
                items[index], item, archive.get("fetched_at")
            )
            if fields:
                items[index] = merged
                updated += 1
                filled_fields.update(fields)
            continue
        additions.append(item)
        source_positions[source_id] = len(items) + len(additions) - 1

    catalog["items"] = _ensure_unique_activity_ids([*items, *additions])
    catalog["sources"] = _merge_source_descriptors(
        catalog.get("sources") or [], archive.get("sources") or []
    )
    catalog["competition_notice_archive"] = {
        "source_url": COMPETITION_NOTICE_INDEX_URL,
        "fetched_at": archive.get("fetched_at"),
        "index_stats": archive.get("index_stats", {}),
        "parsed_count": len(archive.get("items") or []),
        "added_count": len(additions),
        "updated_count": updated,
        "filled_fields": dict(sorted(filled_fields.items())),
    }
    _save_catalog(path, catalog)
    return {"added": len(additions), "total": len(catalog["items"]),
            "sources": len(catalog["sources"]), "updated": updated,
            "filled_fields": dict(sorted(filled_fields.items()))}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="预览或补录竞赛管理系统的历史公开公告"
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="将预览到的历史公告按source_id去重后写入本地目录",
    )
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "data" / "campus_activities.json",
        help="目录 JSON 路径",
    )
    args = parser.parse_args()
    try:
        archive = fetch_competition_notice_archive()
        existing = _read_catalog(args.output.resolve())
        existing_ids = {
            str(item.get("source_id")) for item in existing["items"]
            if isinstance(item, dict) and item.get("source_id")
        }
        existing_by_id = {
            str(item.get("source_id")): item for item in existing["items"]
            if isinstance(item, dict) and item.get("source_id")
        }
        new_source_ids = [str(item.get("source_id") or "")
                          for item in archive.get("items", [])]
        duplicate_source_ids = len(new_source_ids) - len(set(new_source_ids))
        would_add = sum(1 for source_id in new_source_ids
                        if source_id and source_id not in existing_ids)
        would_fill_fields: Counter[str] = Counter()
        would_update = 0
        for fresh in archive.get("items", []):
            previous = existing_by_id.get(str(fresh.get("source_id") or ""))
            if previous is None:
                continue
            _merged, fields = _enrich_existing_record(
                previous, fresh, archive.get("fetched_at")
            )
            if fields:
                would_update += 1
                would_fill_fields.update(fields)
        if args.apply:
            stats = archive.get("index_stats", {})
            if (archive.get("warnings")
                    or not archive.get("items")
                    or stats.get("indexed_notices") != stats.get("selected_notices")
                    or stats.get("selected_notices") != len(archive.get("items") or [])
                    or duplicate_source_ids):
                raise ValueError("索引、详情解析或来源ID去重未通过完整性检查，未写入目录。")
        applied = _apply_archive(args.output.resolve(), archive) if args.apply else None
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=True, indent=2))
        return 2

    items = archive.get("items") or []
    dates = sorted(item["published_at"] for item in items if item.get("published_at"))
    statuses: dict[str, int] = {}
    for item in items:
        status = str(item.get("activity_status") or "unknown")
        statuses[status] = statuses.get(status, 0) + 1
    fields = (
        "start_date", "end_date", "time_text", "signup_start_date",
        "signup_deadline", "audience", "registration_method",
        "activity_details",
    )
    field_coverage = {
        field: sum(1 for item in items if item.get(field)) for field in fields
    }
    unknown_examples = [
        {"title": item.get("title"), "published_at": item.get("published_at"),
         "details": [detail.get("value", "")[:220]
                     for detail in item.get("activity_details", [])[:3]]}
        for item in items if item.get("activity_status") == "unknown"
    ][:6]
    print(json.dumps({
        "status": "applied" if args.apply else "dry_run",
        "output": str(args.output.resolve()) if args.apply else None,
        "index_stats": archive.get("index_stats", {}),
        "parsed_items": len(items),
        "publication_range": [dates[0], dates[-1]] if dates else None,
        "activity_statuses": statuses,
        "field_coverage": field_coverage,
        "already_present": len(items) - would_add,
        "would_add": would_add,
        "would_update": would_update,
        "would_fill_fields": dict(sorted(would_fill_fields.items())),
        "duplicate_source_ids": duplicate_source_ids,
        "warnings": archive.get("warnings", []),
        "applied": applied,
        "samples": [{"title": item.get("title"),
                     "published_at": item.get("published_at"),
                     "start_date": item.get("start_date"),
                     "end_date": item.get("end_date"),
                     "activity_status": item.get("activity_status"),
                     "registration_status": item.get("registration_status"),
                     "source_url": item.get("source_url")}
                    for item in items[:10]],
        "unknown_examples": unknown_examples,
    }, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
