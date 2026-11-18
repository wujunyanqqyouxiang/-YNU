#!/usr/bin/env python3
"""同步云南大学官网活动栏、学院活动报道、公众号索引和近期要闻。

用法：
  python scripts/sync_campus_activities.py
  python scripts/sync_campus_activities.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.activity_sources import fetch_official_catalog, sync_catalog  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="同步云南大学官方校园活动与近期亮点")
    parser.add_argument("--dry-run", action="store_true", help="只读取来源并报告结果，不写入目录")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "data" / "campus_activities.json",
                        help="目录 JSON 输出路径")
    args = parser.parse_args()
    try:
        catalog = (fetch_official_catalog() if args.dry_run
                   else sync_catalog(args.output.resolve()))
    except Exception as exc:
        print(f"同步失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    activities = [item for item in catalog["items"] if item.get("kind") == "activity"]
    highlights = [item for item in catalog["items"] if item.get("kind") == "highlight"]
    print(json.dumps({
        "status": "dry_run" if args.dry_run else "synced",
        "output": None if args.dry_run else str(args.output.resolve()),
        "as_of": catalog.get("as_of"),
        "activities": len(activities),
        "highlights": len(highlights),
        "warnings": catalog.get("warnings", []),
        "samples": [{"kind": item.get("kind"), "title": item.get("title"),
                     "published_at": item.get("published_at"),
                     "start_date": item.get("start_date"),
                     "end_date": item.get("end_date")}
                    for item in catalog["items"][:8]],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
