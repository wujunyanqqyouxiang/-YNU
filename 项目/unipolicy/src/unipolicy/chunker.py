# -*- coding: utf-8 -*-
"""条款级切分，并保持 chunk ↔ 原文的严格映射。

策略（按优先级）：
  1. 「第X条」——制度天然以条为语义单元
  2. 「第X章 / 一、」——章节块
  3. Markdown 标题
  4. 退化：固定窗口（400 字，重叠 80）

关键约束：title_only 文档**不切正文**，只产出一条"标题/文号"chunk，
正文为空 —— 从架构上杜绝"按标题编条款"。
"""
from __future__ import annotations

import re

from .schema import Chunk, DocMeta, QUALITY_TITLE_ONLY

ARTICLE_RE = re.compile(r"^\s*第\s*([一二三四五六七八九十百千零〇\d]+)\s*条")
CHAPTER_RE = re.compile(r"^\s*(第\s*[一二三四五六七八九十百千]+\s*[章节]|[（(]\s*[一二三四五六七八九十]+\s*[）)])\s*")
NUM_HEAD_RE = re.compile(r"^\s*(\d+)\s*[、.．]")
MD_HEAD_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$")

WINDOW = 400
OVERLAP = 80
MIN_CHUNK = 24


def _is_boundary(line: str) -> tuple[bool, str | None, str | None]:
    m = ARTICLE_RE.match(line)
    if m:
        return True, f"第{m.group(1)}条", None
    m = CHAPTER_RE.match(line)
    if m:
        return False, None, m.group(1).strip()
    m = NUM_HEAD_RE.match(line)
    if m and len(line) > 8:
        return True, None, None
    m = MD_HEAD_RE.match(line)
    if m:
        return False, None, m.group(1).strip()
    return False, None, None


def split_articles(body: str) -> list[tuple[int, int, str | None, str | None]]:
    """返回 [(start, end, article_no, chapter)]，坐标为 body 内的字符偏移。"""
    lines = body.split("\n")
    offsets, pos = [], 0
    for ln in lines:
        offsets.append(pos)
        pos += len(ln) + 1

    spans: list[tuple[int, int, str | None, str | None]] = []
    cur_start: int | None = None
    cur_article: str | None = None
    cur_chapter: str | None = None
    seen_any = False

    def flush(end: int):
        nonlocal cur_start, cur_article, cur_chapter
        if cur_start is not None and end - cur_start >= MIN_CHUNK:
            spans.append((cur_start, end, cur_article, cur_chapter))
        cur_start = None
        cur_article = None

    for i, ln in enumerate(lines):
        is_art, art_no, chapter = _is_boundary(ln)
        if chapter:
            cur_chapter = chapter
        if is_art:
            seen_any = True
            flush(offsets[i])
            cur_start = offsets[i]
            cur_article = art_no
    flush(len(body))

    if not seen_any or not spans:
        return []
    return spans


def window_split(body: str) -> list[tuple[int, int, None, None]]:
    spans = []
    n = len(body)
    i = 0
    while i < n:
        j = min(n, i + WINDOW)
        # 尽量在句号/换行处收尾
        tail = body.rfind("\n", i + WINDOW // 2, j)
        if tail > i + WINDOW // 2:
            j = tail
        spans.append((i, j, None, None))
        if j >= n:
            break
        i = max(i + 1, j - OVERLAP)
    return spans


def chunk_document(meta: DocMeta, body: str) -> list[Chunk]:
    if meta.quality_level == QUALITY_TITLE_ONLY:
        # 架构级防幻觉：正文一律不返回
        head = f"【{meta.title}】"
        if meta.document_number:
            head += f"（{meta.document_number}）"
        head += " —— 本文件正文未从公开来源获取，仅可确认该制度存在。"
        return [Chunk(chunk_id=f"{meta.doc_id}#0000", doc_id=meta.doc_id, seq=0,
                      text=head, char_start=0, char_end=0, article_no=None,
                      chapter=None, is_appendix=False)]

    spans = split_articles(body)
    used_window = False
    if not spans:
        spans = window_split(body)
        used_window = True

    chunks: list[Chunk] = []
    for seq, (s, e, art, chap) in enumerate(spans):
        text = body[s:e].strip()
        if len(text) < MIN_CHUNK:
            continue
        chunks.append(Chunk(
            chunk_id=f"{meta.doc_id}#{seq:04d}",
            doc_id=meta.doc_id, seq=seq, text=text,
            char_start=s, char_end=e,
            article_no=art, chapter=chap,
            is_appendix=bool(chap and re.search(r"附[录表]", chap)),
        ))
    if not chunks:
        text = body[:WINDOW].strip()
        chunks.append(Chunk(chunk_id=f"{meta.doc_id}#0000", doc_id=meta.doc_id, seq=0,
                            text=text, char_start=0, char_end=min(len(body), WINDOW)))
    return chunks
