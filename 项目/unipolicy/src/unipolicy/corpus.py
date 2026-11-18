# -*- coding: utf-8 -*-
"""语料加载：解析 Markdown + YAML front-matter → DocMeta + 原始正文。

同时保留「原始正文」字符串，chunk 的 char_start/char_end 即指向该字符串的偏移量，
保证 chunk 与原文之间存在严格可逆映射。
"""
from __future__ import annotations

import re
from pathlib import Path

from .schema import (
    DocMeta, QUALITY_PARTIAL, QUALITY_FULL, QUALITY_TITLE_ONLY,
    VS_CURRENT, VS_SUPERSEDED, VS_UNKNOWN, _sha,
)

NA = {"未找到", "未标注", "", "None", "null", "-"}
FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)
KV_RE = re.compile(r'^([A-Za-z_][\w]*)\s*:\s*(.*)$')
DATE_RE = re.compile(r"((?:19|20)\d{2})[-年/.](\d{1,2})[-月/.](\d{1,2})")
YEAR_RE = re.compile(r"((?:19|20)\d{2})")


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip().strip('"').strip("'").strip()
    return None if v in NA else v


def parse_front_matter(text: str) -> tuple[dict, str]:
    m = FM_RE.match(text)
    if not m:
        return {}, text
    fm: dict = {}
    for line in m.group(1).split("\n"):
        km = KV_RE.match(line.strip())
        if km:
            fm[km.group(1)] = km.group(2).strip()
    return fm, text[m.end():]


def _norm_date(v: str | None) -> str | None:
    v = _clean(v)
    if not v:
        return None
    m = DATE_RE.search(v)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = YEAR_RE.search(v)
    return m.group(1) if m else None


def _map_quality(v: str | None, body_len: int) -> str:
    v = (v or "").strip()
    if v in (QUALITY_FULL, QUALITY_PARTIAL, QUALITY_TITLE_ONLY):
        return v
    if v == "full":
        return QUALITY_FULL
    if v == "title_only":
        return QUALITY_TITLE_ONLY
    return QUALITY_FULL if body_len >= 800 else (QUALITY_PARTIAL if body_len >= 200 else QUALITY_TITLE_ONLY)


def _map_version(v: str | None) -> str:
    v = (v or "").strip()
    return v if v in (VS_CURRENT, VS_SUPERSEDED, VS_UNKNOWN) else VS_UNKNOWN


def _quality_from_len(n: int) -> str:
    return QUALITY_FULL if n >= 800 else (QUALITY_PARTIAL if n >= 200 else QUALITY_TITLE_ONLY)


def load_documents(root: Path) -> list[tuple[DocMeta, str]]:
    """返回 [(DocMeta, 原始正文)]，按路径排序，doc_id 稳定。"""
    files = sorted(
        [p for p in root.rglob("*.md")
         if not p.name.startswith("00-") and not p.name.startswith("README")
         and not p.name.startswith("97-") and not p.name.startswith("98-")],
        key=lambda p: str(p).lower(),
    )
    out: list[tuple[DocMeta, str]] = []
    for idx, p in enumerate(files, 1):
        raw = p.read_text(encoding="utf-8", errors="replace")
        fm, body = parse_front_matter(raw)
        rel = str(p.relative_to(root)).replace("\\", "/")

        title = _clean(fm.get("title")) or p.stem
        # 去掉文件名里的年份前缀，作为兜底标题
        if not fm.get("title"):
            title = re.sub(r"^\d{4}-", "", title)

        body_chars = int(fm.get("body_chars") or 0) or len(body.strip())
        quality = _map_quality(fm.get("text_quality"), body_chars)

        dept = _clean(fm.get("unit")) or (p.parent.name if p.parent != root else "未标注")
        doc_id = f"D{idx:04d}"
        pub = _norm_date(fm.get("publish_date"))
        if not pub:
            m = YEAR_RE.search(p.name)
            pub = m.group(1) if m else None

        meta = DocMeta(
            doc_id=doc_id,
            title=title,
            department=dept,
            document_type=_clean(fm.get("doc_type")) or "其他",
            document_number=_clean(fm.get("doc_number")),
            publish_date=pub,
            effective_date=_norm_date(fm.get("effective")),
            source_url=_clean(fm.get("source_url")),
            quality_level=quality,
            version_status=_map_version(fm.get("status")),
            group=_clean(fm.get("group")) or "",
            source_path=rel,
            body_chars=body_chars,
            doc_key=_sha(rel),
        )
        out.append((meta, body.strip()))
    return out
