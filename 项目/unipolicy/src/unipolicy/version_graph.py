# -*- coding: utf-8 -*-
"""轻量版本图。

输入：
  1. 语料渲染阶段自动抽取的「98-版本沿革线索.md」（现行文件/现行文号 → 被废止文件/被废止文号）
  2. 各文档正文中「原《X》（文号）同时废止」表述
  3. 同名制度（去掉年份后缀后同核）+ 不同年份 → 较新替代较旧

输出：
  doc.version_status ∈ {current, superseded, unknown}
  doc.supersedes / doc.superseded_by（doc_id 列表）
  virtual_docs：被废止但正文未获取的「占位文档」（title_only + superseded），
                使历史版本查询也能得到确定答复，而不是"找不到"。
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from .schema import (
    DocMeta, VS_CURRENT, VS_SUPERSEDED, VS_UNKNOWN,
    QUALITY_TITLE_ONLY, _sha,
)

ROW_RE = re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$")
WENHAO_YEAR = re.compile(r"[〔\[【]\s*((?:19|20)\d{2})\s*[〕\]】]")
WENHAO_ANY = re.compile(r"[〔\[【]\s*(?:19|20)\d{2}\s*[〕\]】]\s*第?\s*\d+\s*号")
ABOLISH_IN_BODY = re.compile(
    r"[《<]([^《》<>]{4,60})[》>]\s*[（(]\s*([^（）()]{0,24}[〔\[【]\s*(?:19|20)\d{2}\s*[〕\]】]\s*第?\s*\d+\s*号)\s*[）)]?\s*(?:同时)?(废止|停止执行|不再执行)"
)
YEAR_IN_TITLE = re.compile(r"((?:19|20)\d{2})")

# 明显无效的"被废止文件"表述（线索表抽取时标题被截断产生的碎片）
GARBLED = re.compile(r"^[\s（(试行）)）]*$")


def _norm(s: str | None) -> str:
    return re.sub(r"[\s\-—_（）()《》<>\"“”·、，,。；;：:]*", "", (s or "")).lower()


def _core_title(t: str) -> str:
    """去掉标题中的年份/年度标记，得到"制度核名"，用于识别同一制度的多个年度版本。"""
    s = _norm(t)
    s = re.sub(r"(?:19|20)\d{2}(?:年|年度|-)?", "", s)
    s = re.sub(r"(第)?[一二三四五六七八九十]+(届|期)", "", s)
    return s


def _year_of(doc: DocMeta) -> int:
    """年度性文件（招生章程、招生计划…）以标题年份为准。

    不能优先用 publish_date：这类文件常被转载，页面上的发布日期是转载日期
    （如《2006年本科招生章程》的挂网日期是 2015-07-18），会把版本顺序算错。
    """
    m = YEAR_IN_TITLE.search(doc.title or "")
    if m:
        return int(m.group(1))
    if doc.document_number:
        m = WENHAO_YEAR.search(doc.document_number)
        if m:
            return int(m.group(1))
    if doc.publish_date:
        m = re.match(r"^(\d{4})", doc.publish_date)
        if m:
            return int(m.group(1))
    return 0


class VersionGraph:
    def __init__(self, docs: list[DocMeta], clues_path: Path | None = None,
                 bodies: dict[str, str] | None = None):
        self.docs = list(docs)
        self.by_id = {d.doc_id: d for d in self.docs}
        self._bodies = bodies or {}
        self.edges: list[dict] = []
        self.virtual: list[DocMeta] = []
        self._title_index: dict[str, list[DocMeta]] = defaultdict(list)
        self._core_index: dict[str, list[DocMeta]] = defaultdict(list)
        for d in self.docs:
            self._title_index[_norm(d.title)].append(d)
            self._core_index[_core_title(d.title)].append(d)
        self._load_clues(clues_path)
        self._scan_bodies()
        self._heuristic_core_title()
        self._propagate()

    # ---------- 匹配 ----------
    def _title_candidates(self, title: str) -> list[DocMeta]:
        t = _norm(title)
        if not t:
            return []
        cands = self._title_index.get(t)
        if not cands and len(t) >= 8:
            cands = [d for d in self.docs if _norm(d.title).startswith(t)]
        if not cands and len(t) >= 4:
            # 包含匹配：取"标题长度最接近"的一份，避免命中学院级同名细则
            cands = [d for d in self.docs if t in _norm(d.title)]
            if cands:
                return [min(cands, key=lambda d: (abs(len(_norm(d.title)) - len(t)), -_year_of(d)))]
        if not cands:
            ct = _core_title(title)
            if len(ct) >= 4:
                cands = [d for d in self.docs if ct in _core_title(d.title)]
                if cands:
                    return [min(cands, key=lambda d: (abs(len(_core_title(d.title)) - len(ct)), -_year_of(d)))]
        return cands or []

    def _match(self, title: str, number: str) -> DocMeta | None:
        """文号精确 → 标题匹配。

        若给定了文号但库内无此文号，则标题匹配只接受「本身没有文号」的文档 ——
        否则会把同名的另一份文件当成目标（线索表标题常被截断，极易误配）。
        """
        n = _norm(number) if number and number != "未找到" else ""
        if n:
            by_num = [d for d in self.docs if d.document_number and _norm(d.document_number) == n]
            if by_num:
                return max(by_num, key=lambda d: (d.body_chars, _year_of(d)))
            cands = [d for d in self._title_candidates(title) if not d.document_number]
            return max(cands, key=lambda d: (_year_of(d), d.body_chars)) if cands else None
        cands = self._title_candidates(title)
        return max(cands, key=lambda d: (_year_of(d), d.body_chars)) if cands else None

    def _usable_old_title(self, t: str) -> bool:
        t = (t or "").strip()
        if not t or t == "未找到" or GARBLED.match(t):
            return False
        return len(re.sub(r"[^\u4e00-\u9fa5A-Za-z]", "", t)) >= 4

    def _virtual_doc(self, title: str, number: str, newer: DocMeta, reason: str) -> DocMeta:
        """被废止但正文未获取 → 建立占位文档（title_only + superseded）"""
        key = "V" + _sha(_norm(title) + "|" + _norm(number), 8)
        num_n = _norm(number) if number and number != "未找到" else ""
        if num_n:
            for v in self.virtual:
                if v.document_number and _norm(v.document_number) == num_n:
                    return v
        for v in self.virtual:
            if v.doc_id == key:
                return v
        year = None
        m = WENHAO_YEAR.search(number or "")
        if m:
            year = m.group(1)
        else:
            m = YEAR_IN_TITLE.search(title or "")
            year = m.group(1) if m else None
        v = DocMeta(
            doc_id=key, title=title.strip(), department=(newer.department or "未标注") + "（推定）",
            document_type="制度", document_number=(number or None) if number != "未找到" else None,
            publish_date=year, effective_date=None, source_url=None,
            quality_level=QUALITY_TITLE_ONLY, version_status=VS_SUPERSEDED,
            superseded_by=[newer.doc_id], group=newer.group,
            source_path=f"virtual/{key}", body_chars=0, doc_key=key,
        )
        v.title = f"{title.strip()}（已被《{newer.title}》废止，原文未获取）"
        self.virtual.append(v)
        self.edges.append({"from": newer.doc_id, "to": key, "reason": f"{reason}｜占位：正文未获取"})
        return v

    # ---------- 1. 线索表 ----------
    def _load_clues(self, path: Path | None) -> None:
        if not path or not path.exists():
            return
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            if not line.startswith("|"):
                continue
            m = ROW_RE.match(line)
            if not m:
                continue
            unit, cur_t, cur_n, old_t, old_n, verb = [g.strip() for g in m.groups()]
            if cur_t.startswith("---") or cur_t in ("现行文件",):
                continue
            cur = self._match(cur_t, cur_n)
            if not cur:
                continue
            if not self._usable_old_title(old_t):
                continue
            if _norm(cur_t) == _norm(old_t) and _norm(cur_n) == _norm(old_n):
                continue     # 自指，跳过
            old = self._match(old_t, old_n)
            if not old:
                old = self._virtual_doc(old_t, old_n, cur, "线索表")
            if old.doc_id != cur.doc_id:
                self._link(cur, old, f"线索表：{verb}")

    # ---------- 2. 正文废止表述 ----------
    def _scan_bodies(self) -> None:
        for doc_id, body in (self._bodies or {}).items():
            d = self.by_id.get(doc_id)
            if not d or not body:
                continue
            for m in ABOLISH_IN_BODY.finditer(body):
                if not self._usable_old_title(m.group(1)):
                    continue
                old = self._match(m.group(1), m.group(2))
                if not old:
                    old = self._virtual_doc(m.group(1), m.group(2), d, "正文表述")
                if old.doc_id != d.doc_id:
                    self._link(d, old, f"正文表述：{m.group(3)}")

    # ---------- 3. 同核标题 + 不同年份 ----------
    def _heuristic_core_title(self) -> None:
        for core, group in self._core_index.items():
            if len(group) < 2 or len(core) < 6:
                continue
            years = [_year_of(d) for d in group]
            if len(set(years)) < 2 or 0 in years:
                continue
            ordered = sorted(group, key=_year_of)
            for older, newer in zip(ordered, ordered[1:]):
                if _year_of(newer) <= _year_of(older):
                    continue
                # 同一份文件的不同载体（通知 vs 办法正文）文号相同，不得判为新旧版本
                if older.document_number and newer.document_number \
                        and _norm(older.document_number) == _norm(newer.document_number):
                    continue
                self._link(newer, older, "启发式：同名制度较新年度版本替代较旧年度版本")

    # ---------- 边 ----------
    def _link(self, newer: DocMeta, older: DocMeta, reason: str) -> None:
        if newer.doc_id == older.doc_id:
            return
        # 同一份文件（文号相同）的不同载体不得判为新旧版本
        if newer.document_number and older.document_number \
                and _norm(newer.document_number) == _norm(older.document_number):
            return
        if any(e["from"] == newer.doc_id and e["to"] == older.doc_id for e in self.edges):
            return
        if any(e["from"] == older.doc_id and e["to"] == newer.doc_id for e in self.edges):
            return
        self.edges.append({"from": newer.doc_id, "to": older.doc_id, "reason": reason})
        if older.doc_id not in newer.supersedes:
            newer.supersedes.append(older.doc_id)
        if newer.doc_id not in older.superseded_by:
            older.superseded_by.append(newer.doc_id)

    def _propagate(self) -> None:
        all_docs = self.docs + self.virtual
        superseded_ids = {e["to"] for e in self.edges}
        for d in all_docs:
            if d.superseded_by:
                d.version_status = VS_SUPERSEDED
            elif d.supersedes and d.doc_id not in superseded_ids:
                d.version_status = VS_CURRENT
            else:
                d.version_status = VS_UNKNOWN

    @classmethod
    def from_docs(cls, docs: list[DocMeta]) -> "VersionGraph":
        """用「已带好 supersedes / superseded_by / version_status」的文档重建索引。

        用于加载已构建索引的场景：不再重新推导边（推导需要正文，索引里没有），
        只保留沿革查询能力。
        """
        obj = cls.__new__(cls)
        obj.docs = [d for d in docs if not d.source_path.startswith("virtual/")]
        obj.by_id = {d.doc_id: d for d in docs}
        obj._bodies = {}
        obj.virtual = [d for d in docs if d.source_path.startswith("virtual/")]
        obj.edges = []
        for d in docs:
            for t in d.supersedes:
                obj.edges.append({"from": d.doc_id, "to": t, "reason": "索引载入"})
        obj._title_index = defaultdict(list)
        obj._core_index = defaultdict(list)
        for d in docs:
            obj._title_index[_norm(d.title)].append(d)
            obj._core_index[_core_title(d.title)].append(d)
        return obj

    # ---------- 对外 ----------
    def all_docs(self) -> list[DocMeta]:
        return self.docs + self.virtual

    def chain(self, title: str | None = None, doc_id: str | None = None) -> dict:
        pool = self.all_docs()
        by_id = {d.doc_id: d for d in pool}
        start = by_id.get(doc_id) if doc_id else self._match(title or "", "")
        if not start:
            return {"found": False, "query": title or doc_id}
        nodes, frontier = {start.doc_id}, [start.doc_id]
        while frontier:
            cur = by_id.get(frontier.pop())
            if not cur:
                continue
            for nxt in list(cur.superseded_by) + list(cur.supersedes):
                if nxt in by_id and nxt not in nodes:
                    nodes.add(nxt)
                    frontier.append(nxt)
        chain = sorted((by_id[i] for i in nodes), key=_year_of)
        return {
            "found": True,
            "query_doc": self._brief(start),
            "current": [self._brief(d) for d in chain if d.version_status != VS_SUPERSEDED],
            "history": [self._brief(d) for d in chain if d.version_status == VS_SUPERSEDED],
            "all": [self._brief(d) for d in chain],
            "edges": [e for e in self.edges if e["from"] in nodes or e["to"] in nodes],
        }

    @staticmethod
    def _brief(d: DocMeta) -> dict:
        return {
            "doc_id": d.doc_id, "title": d.title,
            "document_number": d.document_number, "publish_date": d.publish_date,
            "version_status": d.version_status, "quality_level": d.quality_level,
            "department": d.department, "body_chars": d.body_chars,
        }

    def stats(self) -> dict:
        pool = self.all_docs()
        return {
            "docs": len(pool), "real_docs": len(self.docs), "virtual_docs": len(self.virtual),
            "edges": len(self.edges),
            "current": sum(1 for d in pool if d.version_status == VS_CURRENT),
            "superseded": sum(1 for d in pool if d.version_status == VS_SUPERSEDED),
            "unknown": sum(1 for d in pool if d.version_status == VS_UNKNOWN),
        }
