# -*- coding: utf-8 -*-
"""campus_downloads.py · 云南大学常用文件与模板下载中心（含毕业论文模板 / 题库 / 承诺书 / 表格）"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "downloads"
CATALOG_PATH = DATA_DIR / "catalog.json"
FILES_DIR = DATA_DIR / "files"

CATEGORY_ORDER = [
    "全部",
    "毕业论文模板",
    "题库资料",
    "承诺书与申报表",
    "作业与综测模板",
    "常用手册与目录",
]


def _human_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "在线链接"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def load_catalog() -> dict[str, Any]:
    if not CATALOG_PATH.is_file():
        return {"updated_at": "", "total": 0, "items": []}
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    items = []
    for it in raw.get("items", []):
        row = dict(it)
        fname = str(row.get("filename") or "").strip()
        fpath = (FILES_DIR / fname) if fname else None
        has_local = bool(fpath and fpath.is_file())
        size_bytes = fpath.stat().st_size if has_local else int(row.get("size_bytes") or 0)
        row["has_local_file"] = has_local
        row["size_bytes"] = size_bytes
        row["size_label"] = _human_size(size_bytes)
        row["download_url"] = f"/api/downloads/file/{row['id']}" if has_local else ""
        items.append(row)
    return {
        "updated_at": raw.get("updated_at", ""),
        "total": len(items),
        "items": items,
    }


def get_downloads_meta() -> dict[str, Any]:
    cat_data = load_catalog()
    counts: dict[str, int] = {"全部": len(cat_data["items"])}
    for it in cat_data["items"]:
        c = str(it.get("category") or "其他")
        counts[c] = counts.get(c, 0) + 1
    categories = [
        {"name": name, "count": counts.get(name, 0)}
        for name in CATEGORY_ORDER
        if name == "全部" or counts.get(name, 0) > 0
    ]
    return {
        "updated_at": cat_data["updated_at"],
        "total": cat_data["total"],
        "categories": categories,
        "thesis_repo": "https://github.com/Astro-Lee/YNU-thesis-bachelor",
        "grad_thesis_repo": "https://github.com/Astro-Lee/YNUthesis",
    }


def list_downloads(category: str = "", query: str = "") -> dict[str, Any]:
    cat_data = load_catalog()
    cat = (category or "").strip()
    q = (query or "").strip().lower()
    matched = []
    for it in cat_data["items"]:
        if cat and cat != "全部" and it.get("category") != cat:
            continue
        if q:
            hay = " ".join([
                str(it.get("title", "")),
                str(it.get("category", "")),
                str(it.get("description", "")),
                str(it.get("filename", "")),
                " ".join(str(t) for t in it.get("tags", [])),
            ]).lower()
            tokens = [tok for tok in q.replace("，", " ").replace(",", " ").split() if tok]
            if tokens and not all(tok in hay for tok in tokens):
                continue
        matched.append(it)
    return {
        "updated_at": cat_data["updated_at"],
        "total": len(matched),
        "items": matched,
    }


def get_download_file(item_id: str) -> tuple[Path, str] | None:
    target_id = (item_id or "").strip()
    if not target_id:
        return None
    cat_data = load_catalog()
    for it in cat_data["items"]:
        if it.get("id") == target_id:
            fname = str(it.get("filename") or "").strip()
            if not fname:
                return None
            # Strict path-traversal guard
            safe_name = Path(fname).name
            fpath = (FILES_DIR / safe_name).resolve()
            if fpath.parent != FILES_DIR.resolve() or not fpath.is_file():
                return None
            return fpath, safe_name
    return None
