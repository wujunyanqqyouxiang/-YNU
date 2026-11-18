# -*- coding: utf-8 -*-
"""统一数据模型。

需求要求的 metadata 字段全部在此定义：
doc_id / title / department / document_type / document_number /
publish_date / effective_date / source_url / quality_level /
version_status / supersedes / superseded_by
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

QUALITY_FULL, QUALITY_PARTIAL, QUALITY_TITLE_ONLY = "full", "partial", "title_only"
VS_CURRENT, VS_SUPERSEDED, VS_UNKNOWN = "current", "superseded", "unknown"

EVIDENCE_LEVELS = {
    "A": "知识库中存在充分证据（full 级文本，达到强匹配阈值）",
    "B": "仅存在 partial 证据（正文不完整，可信度降低）",
    "C": "仅存在 title_only 证据（只能确认制度存在，不得推断条款）",
    "D": "完全无匹配文档",
    "E": "多份文档冲突且无法确定优先级",
}


def _sha(s: str, n: int = 12) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


@dataclass
class DocMeta:
    doc_id: str
    title: str
    department: str = "未标注"
    document_type: str = "其他"
    document_number: Optional[str] = None
    publish_date: Optional[str] = None
    effective_date: Optional[str] = None
    source_url: Optional[str] = None
    quality_level: str = QUALITY_PARTIAL
    version_status: str = VS_UNKNOWN
    supersedes: list[str] = field(default_factory=list)
    superseded_by: list[str] = field(default_factory=list)
    # ---- 附加（不进入对外答案，仅供内部追溯）----
    group: str = ""
    source_path: str = ""
    body_chars: int = 0
    doc_key: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Chunk:
    chunk_id: str                 # f"{doc_id}#{seq:04d}"
    doc_id: str
    seq: int
    text: str
    char_start: int               # 在「原始正文」中的起始偏移（严格映射）
    char_end: int
    article_no: Optional[str] = None
    chapter: Optional[str] = None
    is_appendix: bool = False
    # 检索期填充
    score: float = 0.0
    bm25: float = 0.0
    dense: float = 0.0
    rerank: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Evidence:
    chunk_id: str
    doc_id: str
    title: str
    document_number: Optional[str]
    department: str
    article_no: Optional[str]
    quality_level: str
    version_status: str
    score: float
    text: str
    publish_date: Optional[str] = None
    source_url: Optional[str] = None
    bm25_raw: float = 0.0
    dense_raw: float = 0.0
    coverage: float = 1.0
    frag_hit: float = 1.0
    main_cover: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Answer:
    query: str
    evidence_level: str           # A / B / C / D / E
    answer: str
    citations: list[dict]
    selected_evidence: list[Evidence]
    retrieved_doc_ids: list[str]
    retrieval_scores: dict[str, float]
    version_filter_result: dict
    refusal_reason: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    model: str = ""
    prompt_version: str = ""
    trace: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["selected_evidence"] = [e.to_dict() for e in self.selected_evidence]
        return d
