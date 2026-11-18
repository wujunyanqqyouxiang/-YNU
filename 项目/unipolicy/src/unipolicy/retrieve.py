# -*- coding: utf-8 -*-
"""检索编排：查询预处理 → 混合检索 → 版本过滤 → 重排 → 候选证据。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .index import HybridIndex, tokenize
from .schema import Chunk, DocMeta, Evidence, VS_SUPERSEDED

CURRENT_HINT = re.compile(r"(现行|现在|目前|当前|今年|最新|有效|最新规定|现在的规定|还有效吗|是否有效)")
HIST_HINT = re.compile(r"(以前|以前是|原来|原版|旧版|老规定|历史|曾经|当年|当年是|当时|过去|修订前|废止前)")
YEAR_RE = re.compile(r"((?:19|20)\d{2})\s*年")
WENHAO_RE = re.compile(r"[\u4e00-\u9fa5A-Za-z]{0,8}[〔\[【]\s*((?:19|20)\d{2})\s*[〕\]】]\s*第?\s*\d+\s*号")
BOOK_TITLE_RE = re.compile(r"[《<]([^《》<>]{3,40})[》>]")
MULTI_HINT = re.compile(r"(分别|各自|以及|和|与|同时|对比|比较|两者|两个|多个|哪些)")


@dataclass
class QueryPlan:
    raw: str
    tokens: list[str]
    temporal: str = "current"          # current | historical | any
    target_year: Optional[str] = None
    wenhao: Optional[str] = None
    title_hint: Optional[str] = None
    wants_multi_doc: bool = False
    notes: list[str] = field(default_factory=list)


def plan_query(q: str) -> QueryPlan:
    p = QueryPlan(raw=q, tokens=tokenize(q))
    m = YEAR_RE.search(q)
    if m:
        p.temporal = "historical"
        p.target_year = m.group(1)
        p.notes.append(f"识别到明确年份 {m.group(1)}，检索对应历史版本")
    elif HIST_HINT.search(q):
        p.temporal = "historical"
        p.notes.append("识别到历史版本意图，放开已废止文件")
    elif CURRENT_HINT.search(q):
        p.temporal = "current"
        p.notes.append("识别到现行政策意图，仅保留未被替代的文件")
    else:
        p.temporal = "current"
        p.notes.append("默认按现行政策检索")
    w = WENHAO_RE.search(q)
    if w:
        p.wenhao = w.group(0).strip()
        p.notes.append(f"识别到文号 {p.wenhao}，命中文档加权")
    t = BOOK_TITLE_RE.search(q)
    if t:
        p.title_hint = t.group(1).strip()
        p.notes.append(f"识别到文件标题《{p.title_hint}》，标题命中加权")
    p.wants_multi_doc = bool(MULTI_HINT.search(q))
    return p


def _norm(s: str | None) -> str:
    return re.sub(r"[\s\-—_（）()《》<>\"“”·、，,。；;：:]*", "", (s or "")).lower()


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else ({s} if s else set())


# 通用词：在政策语料里几乎篇篇都有，不能用来判断"是否真的命中查询"
# 语言层面的通用词（与具体院校无关，可硬编码）
STOP_WORDS = [
    "的", "了", "是", "在", "有", "和", "与", "及", "就", "不", "都", "也", "很", "到", "说",
    "要", "会", "着", "这", "那", "我", "你", "他", "其", "对", "为", "以", "由", "从", "把",
    "什么", "怎么", "怎样", "如何", "哪些", "哪个", "多少", "几", "吗", "呢", "吧", "请", "请问",
    # 高校域的通用词（不含任何具体院校标识）
    "学校", "大学", "高校", "本科生", "研究生", "学生", "学院", "我校", "本校", "在校",
    "需要", "要求", "条件", "规定", "办法", "制度", "标准", "情况", "问题", "时间", "可以",
    "能否", "是否", "有没有", "哪里", "多久", "关于", "根据", "按照", "进行", "相关",
    "一下", "请问一下", "我想", "知道", "了解", "咨询", "问问",
]

# 院校/机构层面的高频词（校名、部门名…）不在源码里硬编码，
# 而是从语料自动学习 —— 见 HybridIndex.auto_stopwords。
# 这样源码零院校标识，换一所学校也不需要改代码。


def content_fragments(query: str, auto_stop: set[str] | None = None) -> list[str]:
    """把查询切成「有区分度的连续片段」，过滤掉通用词。

    例："<校名>本科生转专业需要什么条件" → ["转专业"]
        "游泳馆的开放时间和收费标准是怎么规定的" → ["游泳馆", "开放时间", "收费"]

    auto_stop 来自语料统计（见 HybridIndex.auto_stopwords），用于滤掉校名、部门名等
    在本语料中篇篇都出现、因而毫无区分度的词。
    """
    q = _norm(query)
    q = re.sub(r"[？?。.,，、；;：:\s]+", "", q)
    words = list(STOP_WORDS) + list(auto_stop or ())
    # 必须按长度降序匹配，否则"本科生"会先被"本科"切坏，留下"生转专业"
    for w in sorted(set(words), key=len, reverse=True):
        if w:
            q = q.replace(w, "\u0001")
    frags = [f for f in q.split("\u0001") if len(f) >= 2]
    return frags or ([q] if len(q) >= 2 else [])


def fragment_stats(frags: list[str], text: str, max_span: int = 8,
                   hit_ratio: float = 0.75) -> tuple[float, float, float]:
    """返回 (字符覆盖率, 片段命中率)，均 0~1。

    - 字符覆盖率：查询片段有多少字符被"连续匹配"覆盖 —— 用于排序
    - 片段命中率：多少个查询片段**基本被匹配**（覆盖 ≥ hit_ratio）—— 用于"是否真的对应"的判定

    比 bigram 重合可靠得多：它要求查询里的词**连续**出现，因此不会出现
    "跨词 bigram 偶然命中"造成的误判。

    hit_ratio 很关键：查"学生公寓住宿费标准"时，只命中"住宿费"三个字不算对上 ——
    那只是碰巧共用了同一个通用词。
    """
    if not frags or not text:
        return 0.0, 0.0, 0.0
    total = covered = hits = 0
    main = 0.0
    for fr in frags:
        total += len(fr)
        fr_covered = 0
        longest = 0
        i = 0
        while i < len(fr):
            best = 0
            upper = min(max_span, len(fr) - i)
            for L in range(upper, 1, -1):
                if fr[i:i + L] in text:
                    best = L
                    break
            if best:
                fr_covered += best
                longest = max(longest, best)
                i += best
            else:
                i += 1
        covered += fr_covered
        if fr:
            # "最长连续匹配"：只有连续出现才算真正对上，
            # "图书馆…开放"这种分散命中不算命中"图书馆开放"。
            main = max(main, longest / len(fr))
            if fr_covered / len(fr) >= hit_ratio:
                hits += 1
    return ((covered / total if total else 0.0),
            (hits / len(frags)),
            main)


def fragment_coverage(frags: list[str], text: str, max_span: int = 8) -> float:
    return fragment_stats(frags, text, max_span)[0]


def title_match_bonus(doc_title: str, query: str, frags: list[str] | None = None) -> float:
    """查询直接点名/点中某份文件时，该文件必须被顶上来。

    返回加成系数增量（不是权重）：0 ~ 1.3
    """
    t, q = _norm(doc_title), _norm(query)
    if not t or not q:
        return 0.0
    if t in q:
        return 1.2
    frags = frags if frags is not None else content_fragments(query)
    if frags:
        # 标题是否真的指向这份文件：长度 ≥3 的关键片段必须**连续**出现。
        # 只要求"部分字命中"会让《…本科招生专业学费标准》冒充《…本科招生章程》。
        long_frags = [f for f in frags if len(f) >= 3]
        if long_frags:
            hit_long = [f for f in long_frags if fragment_coverage([f], t) >= 0.8]
            if len(hit_long) == len(long_frags):
                return 1.2
            if not hit_long:
                # 查询的关键限定词标题里完全没有 → 这份文件不是用户在问的东西，
                # 应当降权（例：问"本科招生章程"却召回"艺术类招生章程"）。
                return -0.45
            return 0.3
        cov = fragment_coverage(frags, t)
        if cov >= 0.66:
            return 0.7
        if cov >= 0.4:
            return 0.3
    tb, qb = _bigrams(t), _bigrams(q)
    if not tb:
        return 0.0
    ov = len(tb & qb) / len(tb)
    if ov >= 0.75:
        return 1.0
    if ov >= 0.55:
        return 0.55
    return 0.0


def _year(d: DocMeta) -> int:
    """与 version_graph._year_of 保持一致：年度性文件以标题年份为准。"""
    m = YEAR_RE.search(d.title or "")
    if m:
        return int(m.group(1))
    if d.document_number:
        m = re.search(r"[〔\[【]\s*((?:19|20)\d{2})\s*[〕\]】]", d.document_number)
        if m:
            return int(m.group(1))
    if d.publish_date:
        m = re.match(r"^(\d{4})", d.publish_date)
        if m:
            return int(m.group(1))
    return 0


def retrieve(index: HybridIndex, plan: QueryPlan, cfg: dict, chunk_scores_out: dict) -> tuple[list[Evidence], dict]:
    r = cfg["retrieval"]
    min_score = r["min_score"]

    cand_idx, scores, meta = index.search(plan.tokens)
    docs = index.docs
    chunks = index.chunks

    # ---- 版本过滤 ----
    vstats = {"mode": plan.temporal, "target_year": plan.target_year,
              "before": len(cand_idx), "dropped_superseded": 0, "dropped_year": 0,
              "included_superseded_on_purpose": False}
    kept: list[tuple[int, float]] = []
    for i, s in zip(cand_idx, scores):
        d = docs[index.doc_of_chunk[i]]
        if plan.temporal == "current" and d.version_status == VS_SUPERSEDED:
            vstats["dropped_superseded"] += 1
            continue
        if plan.temporal == "historical" and plan.target_year:
            y = _year(d)
            if y and str(y) != plan.target_year:
                vstats["dropped_year"] += 1
                continue
        if plan.temporal == "historical" and d.version_status == VS_SUPERSEDED and not plan.target_year:
            vstats["included_superseded_on_purpose"] = True
        kept.append((i, s))

    # ---- 重排 ----
    penalty = r["rerank_quality_penalty"]
    frags = content_fragments(plan.raw, set(r.get("school_terms") or []))
    # 先算「查询片段在 chunk 中的连续命中覆盖率」：这是判断"是否真的对应"的关键信号
    coverage: dict[int, float] = {}
    frag_hit: dict[int, float] = {}
    main_cover: dict[int, float] = {}
    for i, _ in kept:
        coverage[i], frag_hit[i], main_cover[i] = fragment_stats(frags, chunks[i].text)

    reranked = []
    for i, s in kept:
        d = docs[index.doc_of_chunk[i]]
        c = chunks[i]
        bonus = 0.0
        if plan.wenhao and d.document_number and _norm(d.document_number) == _norm(plan.wenhao):
            bonus += r["rerank_number_bonus"]
        if plan.title_hint and _norm(plan.title_hint) in _norm(d.title):
            bonus += r["rerank_title_bonus"]
        if plan.title_hint and _norm(plan.title_hint) == _norm(d.title):
            bonus += r["rerank_title_bonus"]
        bonus += title_match_bonus(d.title, plan.raw, frags)
        # 片段覆盖率直接参与排序：查"转专业"就该让写着"转专业"的条款排在前面
        bonus += 0.9 * coverage.get(i, 0.0)
        rs = s * (1.0 + bonus) * (1.0 - float(penalty.get(d.quality_level, 0.0)))
        if plan.temporal == "historical" and d.version_status == VS_SUPERSEDED:
            rs *= 1.05           # 明确问历史版本时，旧版本反而更该被召回
        reranked.append((i, rs))

    reranked.sort(key=lambda x: -x[1])
    reranked = [(i, rs) for i, rs in reranked if rs >= min_score]

    gate = {"fragments": frags,
            "coverage_top": round(coverage.get(reranked[0][0], 0.0), 3) if reranked else 0.0}
    vstats["after"] = len(reranked)

    # ---- 组装 Evidence ----
    ev: list[Evidence] = []
    for i, rs in reranked[:12]:
        d = docs[index.doc_of_chunk[i]]
        c = chunks[i]
        raw = index._last_raw.get(i, (0.0, 0.0))
        chunk_scores_out[c.chunk_id] = round(float(rs), 4)
        ev.append(Evidence(
            chunk_id=c.chunk_id, doc_id=d.doc_id, title=d.title,
            document_number=d.document_number, department=d.department,
            publish_date=d.publish_date,
            article_no=c.article_no, quality_level=d.quality_level,
            version_status=d.version_status, score=round(float(rs), 4),
            text=c.text[:1200], source_url=d.source_url,
            bm25_raw=round(raw[0], 3), dense_raw=round(raw[1], 3),
            coverage=round(coverage.get(i, 0.0), 3),
            frag_hit=round(frag_hit.get(i, 0.0), 3),
            main_cover=round(main_cover.get(i, 0.0), 3),
        ))
    meta["reranked"] = len(reranked)
    return ev, {**vstats, "gate": gate,
                "raw_meta": {k: v for k, v in meta.items() if k != "bm25_top"}}
