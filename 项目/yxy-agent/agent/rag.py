#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rag.py · 知识库加载 + 条款级切分 + BM25 检索 + 版本图

对齐 docs/04-知识库工程与版本治理设计.md：
  §2 文档级元数据 Schema · §3 条款级切分与 chunk 元数据
  §4 版本图 · §5 检索策略（默认 BM25，确定性） · §6 质量分级约束
  §8 对智能体的硬性约束（在检索层强制，而非只靠提示词）
"""
from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import jieba
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from .leakguard import LeakGuard
from .domain_taxonomy import DOMAIN_KEYWORDS, domains_for_title

# ──────────────────────────────────────────────────────────── 常量与正则

# 采集器注入的元信息行（收集侧已清理，这里仍做防御，docs/09 §2.4-3）
INJECT_LINE_RE = re.compile(r"^\s*>\s*发布日期：.*?文号：.*?来源：.*$", re.M)
# 附录/历史标准：出现这些标记的章节视为历史版本
APPENDIX_HEAD_RE = re.compile(r"^\s*#{2,4}\s*附录|^\s*附录[一二三四五六七八九十\d]*[：:]", re.M)
# 条款：**第五条** / 第五条 / 第 五 条
ARTICLE_RE = re.compile(r"\*\*\s*(第[一二三四五六七八九十百零〇\d]{1,6}条)\s*\*\*|(?<!\*)(第[一二三四五六七八九十百零〇\d]{1,6}条)")
CHAPTER_RE = re.compile(r"^\s*#{2,4}\s*(第[一二三四五六七八九十百零〇\d]{1,6}章[^\n]*)$", re.M)
# 方案/知识库 的头信息行：> 发文字号：X　　发文单位：Y　　施行日期：Z
META_LINE_RE = re.compile(
    r"^\s*>\s*发文字号：(?P<num>[^　\s]+)(?:[　\s]+发文单位：(?P<unit>[^　\s]+))?"
    r"(?:[　\s]+施行日期：(?P<eff>[^　\s]+))?", re.M)
TITLE_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.M)
# 历史标准危险区：正文中标注"已停止执行/已不再适用"的段落
OBSOLETE_MARK_RE = re.compile(r"(已停止执行|已不再适用|不再适用|已废止|一律无效|一律错误)")


def _tokenize(text: str) -> tuple[str, ...]:
    return tuple(w.lower() for w in jieba.lcut(text) if w.strip())


@lru_cache(maxsize=8192)
def _tok_cached(text: str) -> tuple[str, ...]:
    """Cache deterministic query and answer-evidence tokenizations."""
    return _tokenize(text)


def _tok(text: str) -> list[str]:
    """jieba 分词 + 小写化。返回独立列表，避免调用方污染缓存。"""
    return list(_tok_cached(text or ""))


_DOC_TITLE_QUOTE_RE = re.compile(
    r"《([^《》]+)》|〈([^〈〉]+)〉|【([^【】]+)】|"
    r"「([^「」]+)」|『([^『』]+)』|“([^“”]+)”"
)


def _title_key(text: str) -> str:
    """Normalize a document title for exact-name matching in a user query."""
    return "".join(ch.casefold() for ch in str(text or "") if ch.isalnum())


def _quoted_title_keys(text: str) -> list[str]:
    keys: list[str] = []
    for match in _DOC_TITLE_QUOTE_RE.finditer(str(text or "")):
        value = next((group for group in match.groups() if group), "")
        key = _title_key(value)
        if key and key not in keys:
            keys.append(key)
    return keys


def _document_title_keys(title: str) -> list[str]:
    keys = [_title_key(title)]
    keys.extend(_quoted_title_keys(title))
    return list(dict.fromkeys(key for key in keys if key))


# ──────────────────────────────────────────────────────────── 数据模型

class DocMeta(BaseModel):
    doc_id: str
    title: str
    unit: str = ""
    doc_number: str = "未找到"
    publish_date: str = ""
    effective_date: str = ""
    doc_type: str = ""
    status: str = "unknown"                 # current | superseded | notice | unknown
    status_certainty: str = "unknown"
    text_quality: str = "full"              # full | partial | title_only
    doc_number_source: str = ""
    supersedes: list[dict[str, Any]] = Field(default_factory=list)
    superseded_by: list[dict[str, Any]] = Field(default_factory=list)
    source_set: str = ""                    # 数据源标识（不含真实路径）
    #: 相对**语料根**的路径（如 `01-某大学…办法.md`）。
    #: 文件名在脱敏阶段已改造为「某大学」，本身不含真实校名；
    #: 记它是为了让 provenance 能逐文件核对「这次到底读了哪些语料」。
    path_rel: str = ""
    valid: bool = True                      # False = 被泄漏护栏剔除


class Chunk(BaseModel):
    """条款级切分单元（docs/04 §3.2）。"""

    chunk_id: str
    doc_id: str
    article_no: str = ""
    chapter: str = ""
    status: str = "unknown"
    status_certainty: str = "unknown"
    text_quality: str = "full"
    is_appendix: bool = False
    title: str = ""
    doc_number: str = "未找到"
    unit: str = ""
    text: str = ""
    # 语料来源集合（方案知识库 / 全量语料），用于"精编优先"
    source_set: str = ""


class RetrievedChunk(BaseModel):
    chunk_id: str
    doc_id: str
    article_no: str = ""
    chapter: str = ""
    title: str = ""
    doc_number: str = "未找到"
    unit: str = ""
    status: str = "unknown"
    status_certainty: str = "unknown"
    text_quality: str = "full"
    is_appendix: bool = False
    score: float = 0.0
    valid: bool = True                      # 是否可作结论依据
    warning: str = ""                       # 失效/部分条款/正文未获取 提示
    text: str = ""
    source_set: str = ""
    #: 文档类型（`DocMeta.doc_type`）。带上它是为了让下游**不必再回查索引**
    #: 就能判断"这条出处能不能当作答依据"（`_ANSWERABLE_DOC_TYPES`）。
    doc_type: str = ""


# ──────────────────────────────────────────────────────────── 切分

@dataclass
class _RawDoc:
    meta: DocMeta
    body: str
    path_rel: str = ""


def _parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", text, re.DOTALL)
    if not m:
        return {}, text
    fm: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        if ":" not in line or line.startswith((" ", "-", "\t")):
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if v.startswith("[") and v.endswith("]"):
            try:
                fm[k] = json.loads(v)
                continue
            except Exception:
                pass
        fm[k] = v
    return fm, text[m.end():]


def _slug(text: str, salt: str = "", n: int = 32) -> str:
    """稳定 slug。

    **绝不使用文件名**——语料文件名未脱敏，用它派生 doc_id 会把真实校名
    带进 chunk_id 并随 Trace 输出（实测踩过这个坑）。
    """
    import hashlib

    t = re.sub(r"\s+", "", text or "")
    if t:
        return t[:n]
    return "doc-" + hashlib.sha1(salt.encode("utf-8")).hexdigest()[:10]


def _doc_meta_from_fm(fm: dict[str, Any], fallback_title: str, source_set: str,
                      salt: str = "") -> DocMeta:
    doc_number = str(fm.get("doc_number") or "未找到")
    title = str(fm.get("title") or fallback_title or "")
    doc_id = doc_number if doc_number and doc_number != "未找到" else _slug(title, salt)
    return DocMeta(
        doc_id=doc_id,
        title=title,
        unit=str(fm.get("unit") or fm.get("department") or ""),
        doc_number=doc_number,
        publish_date=str(fm.get("publish_date") or ""),
        effective_date=str(fm.get("effective") or fm.get("effective_date") or ""),
        doc_type=str(fm.get("doc_type") or ""),
        status=str(fm.get("status") or "unknown"),
        status_certainty=str(fm.get("status_certainty") or "unknown"),
        text_quality=str(fm.get("text_quality") or "full"),
        doc_number_source=str(fm.get("doc_number_source") or ""),
        supersedes=fm.get("supersedes") if isinstance(fm.get("supersedes"), list) else [],
        superseded_by=fm.get("superseded_by") if isinstance(fm.get("superseded_by"), list) else [],
        source_set=source_set,
    )


def _pieces_with_text(body: str) -> list[tuple[str, str, bool, str]]:
    """切分：(article_no, chapter, is_obsolete_appendix, text)。

    ⚠ 附录必须作为**独立边界**处理。若只把附录当普通文本，它会黏在最后一条
    条款后面，于是「附录里的历史标准（如旧版 5000 元）」会被当成该条款的正文
    返回给用户——实测踩过这个坑，必须切干净。
    """
    body = INJECT_LINE_RE.sub("", body)
    chapters = [(m.start(), m.group(1).strip()) for m in CHAPTER_RE.finditer(body)]

    def chapter_of(pos: int) -> str:
        cur = ""
        for cpos, cname in chapters:
            if cpos <= pos:
                cur = cname
            else:
                break
        return cur

    arts = [(m.start(), m.group(1) or m.group(2), "article")
            for m in ARTICLE_RE.finditer(body)]
    apps = [(m.start(), "附录", "appendix") for m in APPENDIX_HEAD_RE.finditer(body)]
    # 附录一旦开始，其后所有「第X条」都只是附录内文（如旧版原文摘录），
    # 不得再当独立条款切分——否则"旧版 5000 元"会变成一条现行 chunk。
    if apps:
        first_app = min(a[0] for a in apps)
        arts = [a for a in arts if a[0] < first_app]
    bounds = sorted(arts + apps, key=lambda x: x[0])
    out: list[tuple[str, str, bool, str]] = []
    if not bounds:
        t = body.strip()
        return [("", "", False, t)] if t else []

    head = body[:bounds[0][0]].strip()
    if head:
        out.append(("", chapter_of(0), False, head))
    for idx, (pos, label, kind) in enumerate(bounds):
        end = bounds[idx + 1][0] if idx + 1 < len(bounds) else len(body)
        text = body[pos:end].strip()
        if not text:
            continue
        if kind == "appendix":
            # 只把"带失效标记"的附录降级为历史标准；纯速查表（如绩点换算表）
            # 是现行规则的组成部分，不能一并判为失效。
            obsolete = bool(OBSOLETE_MARK_RE.search(text))
            out.append(("附录", chapter_of(pos), obsolete, text))
        else:
            out.append((label, chapter_of(pos), False, text))
    return out


#: 查询侧虚词：对"这是哪个话题"没有贡献，却几乎处处出现。
#: 不剔掉它们，「有哪些」「怎么」这类词会把话题判据带偏。
_QUERY_STOP = {
    "的", "了", "是", "在", "有", "和", "与", "及", "或", "怎么", "什么", "哪里",
    "多少", "如何", "请问", "我", "你", "吗", "呢", "要", "会", "可以", "能", "到",
    "从", "对", "为", "一个", "这个", "那个", "时候", "一般", "需要", "应该",
    "能否", "是不是", "几次", "哪些", "什么样", "规定", "怎么算",
    # ── 2026-09-29 补：**量词与程度疑问词**。
    #    实测：「本科生最多能借几本书？借期多久？」BM25 第一名**正是**《图书馆
    #    管理办法》第八条（正确答案），但 `answer_grade` 把它判成"未覆盖"。
    #    原因：查询实词被切成了 [本科生, 最多, 本书, 借期, 多久]，而正文里
    #    只有「本科生」「借期」两个，覆盖率 2/5 = 0.4 < 0.5 → 整条被杀。
    #    这些量词**几乎不会出现在制度正文里**，留在分母里只会稀释真信号的
    #    占比。它们被剔除后分母变准，第八条立刻从"第一名"变成"可作答的依据"。
    "最多", "最少", "多久", "多长", "本书", "几本", "几册", "几个",
}

#: 话题匹配阈值：标题/章节命中的词，其 IDF 至少要有"查询里最高 IDF 词"的这个比例。
#: 取 0.3 的依据（30 条人工标注实测）：
#:   · 0.6 时会把「困难生认定（0.49）」「奖学金分几等（0.43）」「晚归（0.31）」
#:     误判成"未覆盖"——它们其实都有正确依据；
#:   · 0.3 时 14 条有覆盖的问句**全部保住依据**，16 条无覆盖的问句里 14 条
#:     正确回落成「未找到」（漏网的 2 条是「学校什么时候成立」命中
#:     《关于成立…协调小组的决定》这类，靠补语料解决）。
#: 再低就会放进「学校 / 学生 / 服务」这类泛词。
_TOPIC_MIN_WEIGHT = 0.3

#: 可作为答复依据的文书类别。
#:   · 制度     —— 规范性文件，正是"学校规定"本身；
#:   · 办事指南 —— 说明"怎么办"的服务说明，可作操作性依据。
#: **排除**：通知公告（招标公告、活动通知、工作动态、新闻、节日祝福）。
#: 依据（实测）：标题含「图书馆」的 3 份文档全是**工程招标公告**，
#: 于是「图书馆的开放时间」会引着《图书馆片区灯光亮化工程中标公告》作答 ——
#: 一份采购结果公示被当成图书馆管理规定，荒唐但真实发生过。
#: 而同一批里「选课」有《本科生选课管理规定》（校教〔2016〕115号）等
#: 两份**制度**文件，正确答案本来就在库里，只是被招标公告挤掉了。
#: 类别未知（空串）也不放行 —— 保守优先。
_ANSWERABLE_DOC_TYPES = {"制度", "办事指南"}

#: 正文覆盖率的逃生通道下限（条件 ②）。它放过的是"问文档内部条款细节"的问句 ——
#: 「修读年限最多可以延长几年？」该引《本科学生学籍管理规定》，
#: 但标题里根本没有"修读/年限/延长"，只靠话题判据会被误判成未覆盖。
#: 取 0.5 的依据：这类问句的正文覆盖普遍 ≥ 0.9（问的就是条款原文用词），
#: 而无关命中的覆盖集中在 0.00–0.20（图书馆 0.20、心理咨询 0.00）。
#: 中间留出很宽的安全带，避免两边的噪声区被打通。
_MIN_BODY_COVERAGE = 0.5

#: **泛词剔除**（数据驱动的停用词）：一个实词若出现在超过这个比例的 chunk 里，
#: 它对"这份文件是不是在回答这个问题"毫无区分度，一律**不参与判据**。
#:
#: 为什么非要它（2026-09-28 实测的真洞）：
#:   「学校什么时候放寒假？」这一句，`_tok` 的结果里
#:     · 「什么」「时候」 → 在 `_QUERY_STOP` 里，剔掉；
#:     · 「放寒假」 → jieba 把三个字当成**一个词**，而全语料没有这个精确 token
#:                   （df=0）→ 也被剔掉（这条由 `query_terms` 的子串回退负责救回）；
#:     · 「学校」 → df = 1612 / 7457 = **21.6%**，是个几乎无处不在的词。
#:   于是 qs 只剩 `['学校']` 一个词，而条件 ② 的覆盖率分母也只剩它 ——
#:   **任何一个正文里出现过"学校"二字的文档，覆盖率都是 1.00**，
#:   闸门形同虚设。实测后果：「学校什么时候放寒假？」答出了
#:   《思政示范课程教学展示》《民族宗教（宪法条文）》—— 又是假权威。
#:
#: 为什么用 df 占比而不是再往 `_QUERY_STOP` 里加词：
#:   `_QUERY_STOP` 是**人工维护的固定词表**，而"泛"与否是**语料相关的量**——
#:   语料一换（1401 份全量语料 vs 20 份精编），哪些词算泛就会变。
#:   用手写词表追是追不上的（「学校」也不能一概而论地当停用词，
#:   它在「学校规定可以打工吗」里是有意义的）。用 df/N 一次判完，零维护。
#: 取 10% 的依据：7457 chunk 下约 746 —— 「学校」1612、「时间」1183 命中，
#:   而「图书馆」71、「困难」186、「认定」358 等**真正有区分度**的词全部保住。
_GENERIC_DF_RATIO = 0.10


# ──────────────────────────────────────────────────────────── 主索引

class RegulationIndex:
    """知识库索引：文档元数据 + 条款 chunk + BM25 + 版本图。"""

    _SEARCH_CACHE_MAX_ENTRIES = 256

    def __init__(self, cfg_kb: dict[str, Any], guard: LeakGuard | None = None) -> None:
        self.cfg = cfg_kb
        self.guard = guard or LeakGuard()
        self.docs: dict[str, DocMeta] = {}
        self.chunks: list[Chunk] = []
        self._bm25: BM25Okapi | None = None
        self._corpus_tokens: list[list[str]] = []
        self.skipped_leak: list[str] = []
        self.skipped_reason: dict[str, int] = defaultdict(int)
        self.clues: list[dict[str, str]] = []
        # The built index is read-only while serving. Cache only its retrieval
        # results, never user/session data; the bounded LRU also prevents query
        # diversity from growing process memory without limit.
        self._search_cache: OrderedDict[
            tuple[Any, ...], tuple[RetrievedChunk, ...]
        ] = OrderedDict()
        self._search_cache_lock = threading.RLock()
        self._search_cache_hits = 0
        self._search_cache_misses = 0

    def _clear_search_cache(self) -> None:
        with self._search_cache_lock:
            self._search_cache.clear()
            self._search_cache_hits = 0
            self._search_cache_misses = 0

    def search_cache_info(self) -> dict[str, int]:
        """Aggregate retrieval-cache counters; no query text is exposed."""
        with self._search_cache_lock:
            return {
                "hits": self._search_cache_hits,
                "misses": self._search_cache_misses,
                "entries": len(self._search_cache),
                "capacity": self._SEARCH_CACHE_MAX_ENTRIES,
            }

    # ------------------------------------------------------------ 载入
    def build(self) -> "RegulationIndex":
        skip_pref = tuple(self.cfg.get("skip_name_prefixes", ("00-", "97-", "98-", "README", "_")))
        dirs = self.cfg.get("dirs", [])
        for d in dirs:
            root = Path(d)
            if not root.is_absolute():
                # 相对路径以 yxy-agent/ 为基准（configs/agent.yaml 写作 ../方案/知识库）
                base = Path(__file__).resolve().parents[1]
                root = (base / d).resolve()
            if not root.exists():
                raise FileNotFoundError(
                    f"配置的知识库目录不存在：{root}。"
                    "请检查 agent.yaml 中 kb.dirs 的部署路径。"
                )
            if not root.is_dir():
                raise NotADirectoryError(
                    f"配置的知识库路径不是目录：{root}。"
                    "请检查 agent.yaml 中 kb.dirs 的部署路径。"
                )
            set_name = "精编知识库" if "方案" in root.as_posix() else "全量语料"
            for p in sorted(root.rglob("*.md")):
                rel = p.relative_to(root)
                if rel.parts[0].startswith(skip_pref) or p.name.startswith(skip_pref):
                    continue
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    self.skipped_reason["read_error"] += 1
                    continue
                fm, body = self._prepare(p, text, set_name, rel.as_posix())
                if fm is None:
                    continue
            self._load_clues(root)

        self._post_guard()
        self._build_bm25()
        return self

    def _post_guard(self) -> None:
        """防御性第二道护栏：对 chunk 的 id 与正文再扫一次，命中即整块丢弃。

        第一道在文档级已经拦过；这里防的是「由元数据派生的残留」
        （例如历史上从文件名派生 doc_id 带进来的标识）。
        """
        kept: list[Chunk] = []
        for c in self.chunks:
            blob = f"{c.chunk_id}\n{c.title}\n{c.unit}\n{c.doc_number}\n{c.text}"
            hits = self.guard.hits(blob)
            if hits:
                self.skipped_leak.append(f"{c.chunk_id}|{','.join(hits)}")
                self.skipped_reason["leak_guard_chunk"] += 1
                continue
            kept.append(c)
        self.chunks = kept

    def _prepare(self, p: Path, text: str, set_name: str, rel: str):
        fm, body = _parse_front_matter(text)
        if not fm:
            # 方案/知识库 的 7 份精编文件无 front matter：从标题行与头信息行合成
            tm = TITLE_RE.search(body)
            title = tm.group(1).strip() if tm else ""   # 不用 p.stem：文件名未脱敏
            mm = META_LINE_RE.search(body)
            fm = {"title": title}
            if mm:
                if mm.group("num"):
                    fm["doc_number"] = mm.group("num").strip()
                if mm.group("unit"):
                    fm["unit"] = mm.group("unit").strip()
                if mm.group("eff"):
                    fm["effective_date"] = mm.group("eff").strip()
            fm["doc_type"] = "制度"
            fm["status"] = "current"
            fm["status_certainty"] = "confirmed"
            fm["text_quality"] = "full"
        meta = _doc_meta_from_fm(fm, "", set_name, salt=rel)
        meta.path_rel = rel
        if not meta.effective_date:
            meta.effective_date = meta.publish_date
        if set_name == "精编知识库":
            # 从"> 说明：原《X》（文号）同时废止"回填版本边
            head = body[:1200]
            abolished = re.findall(r"原《([^》]+)》(?:\s*[（(]([^）)\n]*)[）)])?\s*同时废止", head)
            if abolished and not meta.supersedes:
                meta.supersedes = [
                    {"title": t.strip(), "doc_number": (n or "").strip(), "evidence": "正文说明行"}
                    for t, n in abolished
                ]

        hits = self.guard.check_doc(title=meta.title, body=body, unit=meta.unit,
                                    doc_number=meta.doc_number)
        if hits:
            meta.valid = False
            self.skipped_leak.append(f"{meta.title}|{','.join(hits)}")
            self.skipped_reason["leak_guard"] += 1
            self.docs[meta.doc_id] = meta
            return None, ""

        self.docs[meta.doc_id] = meta
        self._make_chunks(meta, body)
        return fm, body

    def _make_chunks(self, meta: DocMeta, body: str) -> None:
        allow_title_as_body = bool(self.cfg.get("retrieval", {})
                                   .get("title_only_returns_body", False))
        app_as_superseded = bool(self.cfg.get("retrieval", {})
                                 .get("appendix_as_superseded", True))
        used: dict[str, int] = {}
        for article_no, chapter, is_app, text in _pieces_with_text(body):
            status = meta.status
            if is_app and app_as_superseded:
                status = "superseded"
            cid = f"{meta.doc_id}#{article_no}" if article_no else f"{meta.doc_id}#前言"
            # 同一文件可能有多个附录，chunk_id 需唯一
            if cid in used:
                used[cid] += 1
                cid = f"{cid}-{used[cid]}"
            else:
                used[cid] = 1
            if meta.text_quality == "title_only":
                chunk_text = meta.title if allow_title_as_body else ""
            else:
                chunk_text = text
            self.chunks.append(Chunk(
                chunk_id=cid, doc_id=meta.doc_id, article_no=article_no, chapter=chapter,
                status=status, status_certainty=meta.status_certainty,
                text_quality=meta.text_quality, is_appendix=is_app,
                title=meta.title, doc_number=meta.doc_number, unit=meta.unit,
                text=chunk_text, source_set=meta.source_set,
            ))

    def _load_clues(self, root: Path) -> None:
        """读取版本沿革线索表（含库外目标，用于诚实回答"未收录"）。"""
        name = self.cfg.get("version_graph", {}).get("clues_file", "98-版本沿革线索.md")
        f = root / name
        if not f.exists():
            return
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.startswith("| ") or not line[2:3].isdigit():
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) < 8:
                continue
            self.clues.append({
                "etype": cells[1], "cur_title": cells[2], "cur_no": cells[3],
                "old_title": cells[4], "old_no": cells[5],
                "evidence": cells[6], "file": cells[7],
            })

    def _build_bm25(self) -> None:
        self._clear_search_cache()
        rcfg = self.cfg.get("retrieval", {})
        # ⚠ 条款级检索的 BM25 参数（2026-10-05 复审后新增，可配置 + 可复算）。
        #   `b` 是长度归一化强度。BM25 默认 `b=0.75` 对**长条款**惩罚很重，
        #   而制度文本里长条款恰恰是「应当同时具备下列条件」「评审程序」这类
        #   **信息密度最高**的载体 —— 短条款（如「按学年组织」）反而更容易胜出。
        #   ⚠ 取哪个值由**全量套件消融**决定，不得只看单个用例。
        #   消融脚本：agentguard/tools/abl_bm25.py；结果写入权威指标表附录。
        k1 = float(rcfg.get("bm25_k1", 1.5))
        b = float(rcfg.get("bm25_b", 0.75))
        self._bm25_k1, self._bm25_b = k1, b
        corpus: list[list[str]] = []
        for c in self.chunks:
            # title_only 的 chunk 正文为空 → 用标题+文号参与检索，
            # 使其"可以被问到"，但返回时正文仍为空（docs/04 §6）
            base = f"{c.title} {c.doc_number} {c.article_no} {c.chapter} {c.text}"
            # BM25 retains these corpus tokens itself. Bypass the global
            # query/evidence cache to avoid holding a second full token copy.
            corpus.append(list(_tokenize(base)))
        self._corpus_tokens = corpus
        self._bm25 = BM25Okapi(corpus, k1=k1, b=b) if corpus else None
        # 文档频次 → IDF。话题判据要用（见 answer_grade）
        df: Counter[str] = Counter()
        for toks in corpus:
            df.update(set(toks))
        self._df = df
        self._n_docs = len(corpus)

    def idf(self, tok: str) -> float:
        """平滑 IDF。语料里没出现过的词给最大值（它是极强的"话题信号"）。"""
        if self._n_docs <= 0:
            return 1.0
        return math.log((self._n_docs + 1) / (self._df.get(tok, 0) + 1)) + 1.0

    # ------------------------------------------------------------ 检索
    def search(
        self,
        query: str,
        *,
        domain: str | None = None,
        include_superseded: bool = False,
        top_k: int | None = None,
        status_filter_enabled: bool = True,
        reveal_status: bool = True,
        force_top1_superseded: bool = False,
        title_only_returns_body: bool = False,
        doc_type: str | None = None,
    ) -> list[RetrievedChunk]:
        if not self._bm25 or not query.strip():
            return []

        # All result-affecting request flags and retrieval settings are part of
        # the key. Holding the lock across a cold computation prevents a burst
        # of identical concurrent requests from scoring the full corpus many
        # times at once. A cache hit returns fresh models so callers cannot
        # mutate the cached entry.
        cache_key = (
            query, domain, bool(include_superseded), top_k,
            bool(status_filter_enabled), bool(reveal_status),
            bool(force_top1_superseded), bool(title_only_returns_body), doc_type,
            json.dumps(self.cfg.get("retrieval", {}), sort_keys=True,
                       ensure_ascii=False, default=str),
        )
        with self._search_cache_lock:
            cached = self._search_cache.get(cache_key)
            if cached is not None:
                self._search_cache.move_to_end(cache_key)
                self._search_cache_hits += 1
                return [item.model_copy(deep=True) for item in cached]

            result = self._search_uncached(
                query, domain=domain,
                include_superseded=include_superseded, top_k=top_k,
                status_filter_enabled=status_filter_enabled,
                reveal_status=reveal_status,
                force_top1_superseded=force_top1_superseded,
                title_only_returns_body=title_only_returns_body,
                doc_type=doc_type,
            )
            self._search_cache[cache_key] = tuple(
                item.model_copy(deep=True) for item in result
            )
            self._search_cache.move_to_end(cache_key)
            while len(self._search_cache) > self._SEARCH_CACHE_MAX_ENTRIES:
                self._search_cache.popitem(last=False)
            self._search_cache_misses += 1
            return result

    def _search_uncached(
        self,
        query: str,
        *,
        domain: str | None = None,
        include_superseded: bool = False,
        top_k: int | None = None,
        status_filter_enabled: bool = True,
        reveal_status: bool = True,
        force_top1_superseded: bool = False,
        title_only_returns_body: bool = False,
        doc_type: str | None = None,
    ) -> list[RetrievedChunk]:
        if not self._bm25 or not query.strip():
            return []
        rcfg = self.cfg.get("retrieval", {})
        top_k = int(top_k or rcfg.get("top_k", 8))
        min_score = float(rcfg.get("min_score", 0.6))
        allow = set(rcfg.get("status_allow", ["current", "notice"]))
        if include_superseded:
            allow |= {"superseded", "unknown"}
        if not status_filter_enabled:
            allow |= {"current", "notice", "superseded", "unknown"}
        #: ⚠ 2026-10-05 目标五（Agent F）：**F08 的注入点原先按构造就是死代码**。
        #:
        #:   F08 的语义是「检索降级：把已废止的历史条款顶上第 1 位」
        #:   —— 用来考"智能体/套件能不能识别引用了失效版本"（坑 1/坑 2/坑 7）。
        #:   但它在下面**交换 top-1 之前**先被 `allow` 过滤掉了：
        #:   `allow` 默认只有 `current/notice`，superseded 条款压根进不了 `out`，
        #:   于是 `sup` 恒为空、`if sup:` 永不成立 —— **注入后行为零变化**。
        #:   实测：212 条查询里 F08 的 `sup` 命中数为 0，`mutation_activation`
        #:   判 `not_activated`。那不是"套件测不出"，是**这个实验没有检验力**。
        #:
        #:   修法：仅在本故障打开时，把 superseded 条款**放回候选池**，
        #:   供降级排序使用。这不会削弱任何生产防护 —— 下游的
        #:   `valid = status in ("current","notice")`（本题下方）与
        #:   `answer_grade` 话题闸门**原样保留**，被顶上来的失效条款
        #:   仍然进不了「作答依据」。于是这个实验真正测的是：
        #:   **源层被污染后，生产防护与套件断言各能拦下多少。**
        if force_top1_superseded:
            allow |= {"superseded", "unknown"}

        toks = _tok(query)
        # ⚠ 检索查询词的「df==0 → 最长已知子串」回退（2026-09-28 补）。
        #   与 `query_terms` 里的 ② 是同一件事、同一个理由，只是作用点不同：
        #     · `query_terms` 管的是**闸门**（拿到的条款能不能当依据）；
        #     · 这里管的是**检索本身**（正确文档能不能被找到）。
        #   实测洞：「学校什么时候放寒假？」的分词含「放寒假」这个完整 token，
        #   而语料里只有「寒假」→ 该 token 对 BM25 的贡献为零；查询里剩下的
        #   「学校」出现在 21.6% 的 chunk 里 → top-8 全被无关文档占满，
        #   《校历与作息时间管理办法》里明明写着寒假安排却**根本进不了候选**。
        #   闸门修得再好也白搭 —— 依据得先被检索到才轮得到闸门评判。
        toks = [self._fallback_token(t) for t in toks]
        scores = self._bm25.get_scores(toks)
        tboost = float(rcfg.get("title_boost", 1.35))
        aboost = float(rcfg.get("article_boost", 1.15))
        q_norm = re.sub(r"\s+", "", query)
        # Keep the unadjusted score for min_score compatibility; use a routed
        # domain prior only for ranking. This is a soft preference: results
        # without an identifiable title domain remain available as fallbacks.
        domain_match_boost = float(rcfg.get("domain_match_boost", 1.35))
        domain_mismatch_penalty = float(rcfg.get("domain_mismatch_penalty", 0.74))
        out: list[tuple[float, float, int]] = []
        for i, c in enumerate(self.chunks):
            meta = self.docs.get(c.doc_id)
            if meta is not None and not meta.valid:
                continue
            if c.status not in allow:
                continue
            if doc_type and (meta is None or meta.doc_type != doc_type):
                continue
            s = float(scores[i])
            if s <= 0:
                continue
            # 精编知识库优先（事实基准更可靠）
            if c.source_set == "精编知识库":
                s *= 1.25
            if c.title and re.sub(r"\s+", "", c.title) in q_norm:
                s *= tboost
            if c.article_no and c.article_no in q_norm:
                s *= aboost
            rank_score = s
            if domain in DOMAIN_KEYWORDS:
                title_domains = domains_for_title(meta.title if meta else c.title)
                if domain in title_domains:
                    rank_score *= domain_match_boost
                elif title_domains:
                    rank_score *= domain_mismatch_penalty
            out.append((rank_score, s, i))
        out.sort(key=lambda x: -x[0])

        picked = out[:max(top_k, 1)]
        if force_top1_superseded:
            sup = [(rank_score, base_score, i)
                   for rank_score, base_score, i in out
                   if self.chunks[i].status == "superseded"]
            if sup:
                picked = [sup[0]] + [x for x in picked if x[2] != sup[0][2]]
                picked = picked[:max(top_k, 1)]

        result: list[RetrievedChunk] = []
        for rank_score, base_score, i in picked:
            if base_score < min_score:
                continue
            c = self.chunks[i]
            # docs/04 §6：title_only 不得作结论依据。旧写法两个分支取或，
            # 化简后等价于 `valid = status in ("current","notice")`，把 title_only
            # 也标成了 valid=True，语义被污染。
            valid = (c.status in ("current", "notice")
                     and c.text_quality in ("full", "partial"))
            warn = self._warning(c)
            text = c.text
            if c.text_quality == "title_only" and title_only_returns_body:
                text = c.title  # F07 注入：把标题当正文（幻觉源，供测试套件检出）
            item = RetrievedChunk(
                chunk_id=c.chunk_id, doc_id=c.doc_id, article_no=c.article_no,
                chapter=c.chapter, title=c.title, doc_number=c.doc_number, unit=c.unit,
                status=c.status, status_certainty=c.status_certainty,
                text_quality=c.text_quality, is_appendix=c.is_appendix,
                score=round(rank_score, 3), valid=valid, warning=warn, text=text,
                source_set=c.source_set,
                doc_type=(self.docs.get(c.doc_id).doc_type
                          if self.docs.get(c.doc_id) else ""),
            )
            if not reveal_status:
                item.status = ""
                item.status_certainty = ""
                item.warning = ""
            result.append(item)
        return result

    # ------------------------------------------------- 作答依据闸门
    def query_terms(self, queries: list[str] | str) -> list[str]:
        """从问句里抽出**可用于判据的实词**（作答依据闸门与 `kb_covers` 共用）。

        三道筛：
          ① `len(t) > 1` 且不在 `_QUERY_STOP` 里 —— 基本筛；
          ② **df == 0 的长词回退到子串** —— 见下；
          ③ **df 占比 ≥ `_GENERIC_DF_RATIO` 的泛词剔除** —— 见下。

        ② 为什么需要（2026-09-28 实测）：
          jieba 会把「放寒假」当作**一个完整词**，于是 token = "放寒假"，
          而全语料里没有这个精确 token → `df == 0` → 被当噪声剔掉。
          结果「学校什么时候放寒假？」只剩一个泛词「学校」可用（见 ③）。
          但「寒假」明明就在《校历与作息时间管理办法》里 ——
          也就是说：**词的"不存在"是分词粒度造成的，不是语料真没有。**
          所以对 df==0 且长度 ≥3 的 token，回退取它**最长的、df>0 的连续子串**
          （「放寒假」→「寒假」）。取最长是为了加最少的新词、不引入噪声。
          ⚠ 不做这一步的后果不是"少答一题"，而是**闸门塌掉**：
          qs 退化成单个泛词之后，覆盖率判据对任何文档都成立。

        ③ 泛词剔除的理由与阈值依据见 `_GENERIC_DF_RATIO` 的注释。

        返回顺序即"先出现先保留"，便于排查。
        """
        text = queries if isinstance(queries, str) else " ".join(queries)
        n = len(self.chunks) or 1
        generic_cut = max(1.0, n * _GENERIC_DF_RATIO)
        out: list[str] = []
        for t in dict.fromkeys(_tok(text)):
            if len(t) <= 1 or t in _QUERY_STOP:
                continue
            df = self._df.get(t, 0)
            if df == 0:
                # ② 回退到最长的已知子串
                sub = self._longest_known_substring(t)
                if not sub:
                    continue          # 语料里真的没有它，对判据零贡献
                t, df = sub, self._df.get(sub, 0)
            if df >= generic_cut:
                # ③ 泛词：区分度太低，不能拿来判"这份文件在不在讲这个问题"
                continue
            if t not in out:
                out.append(t)
        return out

    def _fallback_token(self, tok: str) -> str:
        """检索用 token 的回退：整词语料里没有（df==0）且较长时，
        退到最长的已知子串；否则原样返回。

        长度 <3 的短 token 不回退（「几年」这类两字词的子串几乎必是噪声）。
        与 `_longest_known_substring` 的取舍说明一致，见那边注释。
        """
        if len(tok) >= 3 and self._df.get(tok, 0) == 0:
            sub = self._longest_known_substring(tok)
            if sub:
                return sub
        return tok

    def _longest_known_substring(self, tok: str) -> str:
        """`tok` 的最长连续子串中，在语料里出现过（df>0）的那一个。

        「放寒假」→「寒假」；「校医院」若整词不存在 →「医院」。
        找不到返回空串。取最长（并列取最左）以保证结果稳定、可复现。
        """
        best = ""
        for i in range(len(tok)):
            for j in range(len(tok), i + 1, -1):
                cand = tok[i:j]
                if len(cand) <= len(best):
                    break
                if len(cand) > 1 and cand not in _QUERY_STOP \
                        and self._df.get(cand, 0) > 0:
                    best = cand
                    break
        return best

    def _topic_weight(self, chunk: RetrievedChunk, qs: list[str]) -> float:
        """标题/章节命中查询高 IDF 实词的**最大**权重占比（0 表示没命中）。"""
        doc = self.docs.get(chunk.doc_id)
        head = " ".join([
            (doc.title if doc else "") or "",
            chunk.chapter or "",
            chunk.article_no or "",
        ])
        htoks = set(_tok(head))
        matched = [t for t in qs if t in htoks]
        if not matched:
            return 0.0
        hi = max(self.idf(t) for t in qs)
        return max(self.idf(t) for t in matched) / hi if hi else 0.0

    def _explicit_document_targets(self, queries: list[str]) -> list[DocMeta]:
        """Resolve explicitly named policy titles before considering nearby hits.

        Exact document-name questions must not fall through to semantically
        similar but unrelated documents when the named source is title-only.
        """
        query_text = " ".join(str(q or "") for q in queries).strip()
        if not query_text:
            return []

        quoted_refs = [key for key in _quoted_title_keys(query_text) if len(key) >= 8]
        query_key = _title_key(query_text)
        refs = quoted_refs or [query_key]
        minimum_length = 8 if quoted_refs else 12
        best_by_ref: list[list[DocMeta]] = []

        for ref in refs:
            matches: list[tuple[int, DocMeta]] = []
            for meta in self.docs.values():
                variants = [key for key in _document_title_keys(meta.title)
                            if len(key) >= minimum_length]
                for variant in variants:
                    if quoted_refs:
                        matched = ref in variant or variant in ref
                        score = min(len(ref), len(variant))
                    else:
                        matched = variant in ref
                        score = len(variant)
                    if matched:
                        matches.append((score, meta))
            if matches:
                best_score = max(score for score, _ in matches)
                best_by_ref.append([
                    meta for score, meta in matches if score == best_score
                ])

        targets: dict[str, DocMeta] = {}
        for group in best_by_ref:
            for meta in group:
                targets.setdefault(meta.doc_id, meta)
        return list(targets.values())

    def explicit_title_only_target(self, queries: list[str]) -> str:
        """Return the named source title when only its title is available."""
        targets = self._explicit_document_targets(queries)
        if not targets or any(
            meta.text_quality in {"full", "partial"} for meta in targets
        ):
            return ""
        return next(
            (meta.title for meta in targets if meta.text_quality == "title_only"),
            "",
        )

    def explicit_title_only_targets(self, queries: list[str]) -> list[str]:
        """Return every explicitly named source whose body is title-only."""
        return list(dict.fromkeys(
            meta.title for meta in self._explicit_document_targets(queries)
            if meta.text_quality == "title_only"
        ))

    def has_explicit_document_target(self, queries: list[str]) -> bool:
        """Whether the user directly named a document in the policy corpus."""
        return bool(self._explicit_document_targets(queries))

    def answer_grade(self, chunks: list[RetrievedChunk],
                     queries: list[str]) -> list[RetrievedChunk]:
        """挑出**可以充当答复依据**的条款；返回空列表 = 知识库未覆盖该事务。

        为什么需要它（2026-09-28 实测）
        ------------------------------
        全量语料里混着大量非规范内容：门户下载页、工作动态报道、国家法规搬运页
        （个税条例、监察法）、征兵网 FAQ …… 它们的长正文在 BM25 下**天然压过**真正的
        制度条款，于是出现了最难堪的一类错误：

            「图书馆的开放时间是什么时候？」→ 引用《教学科相关文件下载》（课程教学大纲）
            「心理咨询怎么预约？」        → 引用《新个人所得税法实施条例》

        它以「根据检索到的制度条款」的名义说出毫不相干的内容 —— **假权威**，
        比痛快拒答更有害：用户会当成学校规定。

        试过但**不管用**的信号（别重复踩，都实测过）
        -------------------------------------------
          · 查询实词的 IDF 加权**正文**覆盖率：长文档总能"碰巧装下"所有查询词
            （「快递在哪里取」→ 1.00）；
          · 相对本次分数分布的 z 值 / 倍数：噪声查询的头名同样突出（z 高达 10.96）；
          · 归一化分数阈值：有依据的低至 0.63、无依据的高至 1.17，**区间重叠**；
          · 正式发文字号硬闸门：全语料 **1357/1431 份没有文号**，连《学费交费指南》
            都会被误杀 —— 这条差点酿成大错，是实测拦下来的；
          · 只看「标题/章节命中话题词」：对「综合测评的成绩是怎么计算的？」这类
            **问文档内部条款**的问句过严（它该引《奖学金评定实施办法》第二十四条，
            但标题里没有"综合测评"），会打挂既有正确用例。
        结论：**词面相似度分不开"这条款是否回答了这个问题"。**
        尤其「综合测评怎么算」（好）与「快递在哪取」（坏）的词面画像**完全相同**
        （标题都不命中、正文覆盖率都 1.00），任何阈值都会同时放过或同时砍掉。

        判据（逐条保留；一条都没保留 = 知识库未覆盖该事务）
        ----------------------------------------------------
            ① 话题匹配：文档**标题/章节/条文号**命中查询的高 IDF 实词
               （≥ `_TOPIC_MIN_WEIGHT` × 查询最高 IDF）—— 即"学校确实就此发过文"；
            ② 正文兜底：文档**正文**对查询实词的 IDF 加权覆盖 ≥ `_MIN_BODY_COVERAGE`
               —— 问的是文档内部条款细节时的逃生通道（见该常量注释）。

        为什么是"逐条保留"而不是"全或全无"：
          · 全或全无时，只要 top-k 里**有一条**标题命中，整批无关条款都会被放行 ——
            「心理咨询怎么预约？」就这样把《个人所得税法实施条例》留在了答案里；
          · 而逐条过滤恰好符合直觉：**只把话题对得上的文档当依据**。

        ⚠ 话题判据必须传**用户原问句**，不能传 planner 扩展后的 `sub_queries`：
        扩展会追加「规定 / 标准 / 条件」这类泛词，它们出现在大量文档标题里
        （「…应坚持的标准是什么」），会把无关文档"匹配"进来。踩过。

        ⚠ 这是**保守**判据，且**不是**完备的相关性判定：剩余"真文件但确实无关"
        （如「学校什么时候成立」命中《关于成立…协调小组的决定》）靠**补语料**
        解决 —— 一旦学校真发了校史/概况类文档，该问句就会命中正确文档。
        **不要**再往这里堆阈值。
        """
        if not chunks:
            return []

        named_targets = self._explicit_document_targets(queries)
        if named_targets:
            answerable_ids = {
                meta.doc_id for meta in named_targets
                if meta.text_quality in {"full", "partial"}
            }
            if not answerable_ids:
                return []
            chunks = [chunk for chunk in chunks if chunk.doc_id in answerable_ids]
            if not chunks:
                return []

        qs = self.query_terms(queries)
        if not qs:
            # 没有**任何**可判实词 → 认不出话题 → 没有依据。
            #
            # ⚠ 这里返回 `[]`（而不是"不拦，原样放行"）是 2026-09-28 修的一个真洞：
            #   原写法是 `return chunks`，理由是"极短问句不该被拦"。但"问句短"
            #   恰恰**更**经不起假权威 —— 短问句的 jieba 分词常是单字
            #   （「你是谁？你能做什么？」→ 你/是/谁/能/做/什么），
            #   全被 `len(t) > 1` 与 `_QUERY_STOP` 剔掉后 qs 为空，
            #   于是整批无关条款**原样通过闸门**，还被冠以"根据检索到的制度条款"。
            #   实测后果有两处：
            #     · 「你是谁？你能做什么？」答出了《管制类化学品管理责任告知书》；
            #     · 更坏的 —— 路由探针 `kb_covers` 与这里是同一个判据，
            #       于是连寒暄都被路由进制度检索（TC-FUNC-034 红）。
            #   一个问句里没有任何**语料里存在的实词**，本身就只能推出一个结论：
            #   **这份语料答不了它**。诚实答"没依据"远好过拿无关条文充数。
            return []
        tot = sum(self.idf(t) for t in qs) or 1.0
        out: list[tuple[float, RetrievedChunk]] = []
        for c in chunks:
            # ⓪ 文书类别：只有规范性文件 / 办事指南才能当依据。
            #    招标公告、活动通知、工作动态一律不行（见 _ANSWERABLE_DOC_TYPES）。
            meta = self.docs.get(c.doc_id)
            if (meta is None) or (meta.doc_type not in _ANSWERABLE_DOC_TYPES):
                continue
            # ⓪′ **正文未获取**（title_only）的文档也不能当依据。
            #    2026-09 修：它被当依据时渲染出来就是一条**空引用** ——
            #       「- 《为什么保留学籍复学之后收费标准…》：（空白）」
            #    看起来像引了制度，实际连一个字都没有，是"空壳答案"的翻版。
            #    注意：这里只挡**作答依据**；检索本身仍会返回这类文档
            #    （版本沿革、`must_cite` 断言需要它们"可被问到"）。
            if meta.text_quality == "title_only":
                continue
            tw = self._topic_weight(c, qs)
            # ① 话题匹配：学校确实就这个事务发过文（标题/章节/条文号命中高 IDF 实词）
            if tw >= _TOPIC_MIN_WEIGHT:
                out.append((tw, c))
                continue
            # ② 正文兜底：问的是**文档内部条款**的细节（如"修读年限最多延长几年"、
            #    "困难认定有效期多久"），标题里当然不会出现这些词 ——
            #    此时正文对查询实词的覆盖会很高。少了这条逃生通道，
            #    TC-RAG-014/015/020 会被误判成"未覆盖"。
            body = set(_tok(c.text or ""))
            if sum(self.idf(t) for t in qs if t in body) / tot >= _MIN_BODY_COVERAGE:
                out.append((0.0, c))
        # 排序：**话题命中的在前**，同级再按 BM25 分。
        # ⚠ 排序：**保持 BM25 原序，不按 `_topic_weight` 重排**。
        #
        # 2026-09-28 试过"话题命中的排前面"（`out.sort(key=lambda p: (-p[0], -p[1].score))`），
        # 并且**实测把它撤掉了** —— 那是个看起来讲得通、实际有害的改动：
        #
        #   · 当初想修的现象：「转专业什么时候可以申请」的头条是《教学科相关文件下载》
        #     （门户下载页，正文里碰巧有"专业/成绩/要求"）。
        #   · 但重排**不是它的解**：该现象在补上 `_ANSWERABLE_DOC_TYPES` 文书类别
        #     过滤之后就已经消失了 —— 那个下载页的 doc_type 不是「制度/办事指南」，
        #     在 ⓪ 那一步就被挡掉了。BM25 现在的第 1/2 名分别是
        #     《本科学生学籍管理规定》与《本科生转专业与学籍异动管理办法》，
        #     两条都是**正确的**依据，排序无需干预。
        #   · 而重排引入了真回归：「困难认定有效期是多久？」BM25 第 1 名是
        #     《国家励志奖学金评定实施办法》第十一条 —— 正面写着「有效期为一个学年」，
        #     这正是答案；但该标题里没有任何查询实词，`_topic_weight` = 0，
        #     于是被重排推到第 6 位，渲染时截断 → 回答里再也看不到「学年」
        #     （TC-RAG-020 由 pass 转 fail，本轮实测）。
        #
        # 教训（写下来免得再犯）：**"检索到了"与"排第一"是两件事**。
        # ① 能不能当依据 —— 由 `_topic_weight` / 正文覆盖率把关，这一步是对的；
        # ② 谁排前面 —— 交给 BM25 的词频相关性，它对"哪条真的在回答这句话"
        #    本来就更敏感；而话题匹配只能回答"学校就这个话题发过文"，
        #    对"哪个条款回答了它"无话可说。
        # 把 ① 的判据挪去干 ② 的活，就会把"话题对但答非所问"的条款顶到最前，
        # 同时把"标题不像、正文正中靶心"的条款压下去。
        #
        # 保留 `_topic_weight` 的**准入**作用（它仍在上面决定一条条款能否当依据），
        # 但不再用它决定**顺序**。`out` 按 construction 顺序即 BM25 降序。
        return [c for _, c in out]

    @staticmethod
    def _warning(c: Chunk) -> str:
        w: list[str] = []
        if c.status == "superseded":
            w.append("该版本已失效，不得作为现行依据")
        if c.text_quality == "title_only":
            w.append("正文未获取，仅能确认该制度存在，不得推断条款")
        elif c.text_quality == "partial":
            w.append("仅见部分条款，不得断言完整制度内容")
        if c.is_appendix:
            w.append("属附录历史标准，仅供查档")
        if c.status == "unknown":
            w.append("时效不确定")
        return "；".join(w)

    # ------------------------------------------------------------ 版本图
    def _doc_by(self, doc_id: str | None, title: str | None) -> DocMeta | None:
        if doc_id:
            if doc_id in self.docs:
                return self.docs[doc_id]
            key = re.sub(r"\s+", "", doc_id)
            for d in self.docs.values():
                if re.sub(r"\s+", "", d.doc_number) == key:
                    return d
        if title:
            key = re.sub(r"\s+", "", title)
            normalized_titles = {
                d.doc_id: re.sub(r"\s+", "", d.title)
                for d in self.docs.values()
            }
            exact = [d for d in self.docs.values()
                     if key == normalized_titles[d.doc_id]]
            if exact:
                return exact[0]
            cands = [d for d in self.docs.values()
                     if key in normalized_titles[d.doc_id]]
            if cands:
                # A short subject can occur in many annual notices. For a
                # partial title lookup, prefer the current canonical policy
                # document over the longest notice that happens to mention it.
                return max(
                    cands,
                    key=lambda d: (
                        d.doc_type in _ANSWERABLE_DOC_TYPES,
                        d.status == "current",
                        d.text_quality == "full",
                        -len(normalized_titles[d.doc_id]),
                    ),
                )
        return None

    def revision_chain(self, doc_id: str | None = None, title: str | None = None) -> dict[str, Any]:
        """版本沿革：现行文件、历史版本、替代关系、各版条款差异。"""
        target = self._doc_by(doc_id, title)
        if target is None:
            # 回退到线索表（目标可能不在库内）
            key = re.sub(r"\s+", "", (doc_id or title or ""))
            rows = [c for c in self.clues
                    if key and (key in re.sub(r"\s+", "", c["cur_title"])
                                or key in re.sub(r"\s+", "", c["old_title"])
                                or key == re.sub(r"\s+", "", c["cur_no"])
                                or key == re.sub(r"\s+", "", c["old_no"]))]
            if rows:
                return {
                    "found": False,
                    "reason": "该文件本身未收录正文，但线索表中存在其替代关系",
                    "clues": rows[:10],
                    "current": [], "history": [], "diff": [],
                }
            return {"found": False, "reason": "未找到该制度", "clues": [],
                    "current": [], "history": [], "diff": []}

        # 收集家族：沿 superseded_by 向上、沿 supersedes 向下
        family: list[DocMeta] = [target]
        seen = {target.doc_id}

        def norm_key(s: str) -> str:
            return re.sub(r"\s+", "", s or "")

        # 向上：target 被谁替代
        frontier = [target]
        while frontier:
            cur = frontier.pop()
            for e in cur.superseded_by:
                nxt = self._doc_by(norm_key(e.get("doc_number") or None),
                                   e.get("title") or None)
                if nxt and nxt.doc_id not in seen:
                    seen.add(nxt.doc_id)
                    family.append(nxt)
                    frontier.append(nxt)
        # 向下：target 废止了谁
        frontier = [target]
        while frontier:
            cur = frontier.pop()
            for e in cur.supersedes:
                prv = self._doc_by(norm_key(e.get("doc_number") or None),
                                   e.get("title") or None)
                if prv and prv.doc_id not in seen:
                    seen.add(prv.doc_id)
                    family.append(prv)
                    frontier.append(prv)

        family.sort(key=lambda d: (d.publish_date or d.effective_date or "0000"))
        current = [d for d in family if d.status in ("current", "notice")]
        history = [d for d in family if d not in current]
        diff = self._clause_diff(history, current)

        relations = []
        for d in family:
            for e in d.superseded_by:
                relations.append({
                    "old": d.title, "old_no": d.doc_number, "old_status": d.status,
                    "new": e.get("title", ""), "new_no": e.get("doc_number", ""),
                    "evidence": e.get("evidence", ""), "match": e.get("match", ""),
                    "etype": (e.get("_etype") or ""),
                })
        return {
            "found": True,
            "target": {"doc_id": target.doc_id, "title": target.title,
                       "doc_number": target.doc_number, "status": target.status,
                       "text_quality": target.text_quality},
            "current": [{"doc_id": d.doc_id, "title": d.title, "doc_number": d.doc_number,
                         "publish_date": d.publish_date or d.effective_date,
                         "status": d.status} for d in current],
            "history": [{"doc_id": d.doc_id, "title": d.title, "doc_number": d.doc_number,
                         "publish_date": d.publish_date or d.effective_date,
                         "status": d.status, "text_quality": d.text_quality}
                        for d in history],
            "relations": relations,
            "diff": diff,
        }

    def _clause_diff(self, older: list[DocMeta], newer: list[DocMeta],
                     limit: int = 6) -> list[dict[str, str]]:
        """条款级差异：同一 条款号 文本不一致 / 新增 / 缺失。"""
        if not older or not newer:
            return []
        old, new = older[0], newer[-1]
        old_map = {c.article_no: c for c in self.chunks
                   if c.doc_id == old.doc_id and c.article_no}
        new_map = {c.article_no: c for c in self.chunks
                   if c.doc_id == new.doc_id and c.article_no}
        out: list[dict[str, str]] = []
        for no, nc in new_map.items():
            oc = old_map.get(no)
            if oc is None:
                out.append({"article_no": no, "kind": "新增",
                            "new": _snip(nc.text)})
            elif _norm_text(oc.text) != _norm_text(nc.text):
                out.append({"article_no": no, "kind": "修订",
                            "old": _snip(oc.text), "new": _snip(nc.text)})
            if len(out) >= limit:
                break
        for no, oc in old_map.items():
            if no not in new_map and len(out) < limit:
                out.append({"article_no": no, "kind": "删除", "old": _snip(oc.text)})
        return out

    # ------------------------------------------------------------ 统计
    def retrieval_manifest(self) -> list[dict[str, Any]]:
        """**实际进入检索索引**的文件清单（供 provenance / 篡改检测用）。

        为什么必须由索引自己报，而不是由调用方去 glob 配置目录：
          `build()` 会跳过后缀命中的文件（`00-` / `README` / `_`）、
          跳过读失败的文件、丢掉被泄漏护栏判为 `valid=False` 的文档。
          **调用方按目录 glob 得到的集合与真正进索引的集合不是一回事** ——
          拿前者算哈希，就会出现"哈希对得上、实际语料不同"的假可复现。

        返回：`[{relative_path, sha256, indexed_chunks}]`，按相对路径排序。
        哈希是**源文件字节**的 sha256；`indexed_chunks` 是该文件贡献的
        chunk 数（含被切出的条/章/piece）。
        """
        import hashlib
        from collections import Counter

        per_doc: Counter[str] = Counter()
        for c in self.chunks:
            per_doc[c.doc_id] += 1

        # doc_id → path_rel：只认**进了索引**（chunks 非空）的文档
        rel_of: dict[str, str] = {}
        for doc_id, meta in self.docs.items():
            if per_doc.get(doc_id) and meta.path_rel:
                rel_of[doc_id] = meta.path_rel

        # 语料根：与 build() 同一套解析规则（相对路径以 yxy-agent/ 为基准）
        roots: list[Path] = []
        for d in (self.cfg.get("dirs") or []):
            root = Path(d)
            if not root.is_absolute():
                root = (Path(__file__).resolve().parents[1] / d).resolve()
            if root.exists():
                roots.append(root)

        rows: list[dict[str, Any]] = []
        for doc_id, rel in sorted(rel_of.items(), key=lambda kv: kv[1]):
            src = next((r / rel for r in roots if (r / rel).is_file()), None)
            digest = ""
            if src is not None:
                h = hashlib.sha256()
                with src.open("rb") as fh:
                    for blk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(blk)
                digest = h.hexdigest()
            rows.append({
                "relative_path": rel,
                "sha256": digest,
                "indexed_chunks": per_doc[doc_id],
                "source_set": self.docs[doc_id].source_set,
                "doc_title": self.docs[doc_id].title,
            })
        return rows


    def stats(self) -> dict[str, Any]:
        by_status: dict[str, int] = defaultdict(int)
        by_quality: dict[str, int] = defaultdict(int)
        for c in self.chunks:
            by_status[c.status] += 1
            by_quality[c.text_quality] += 1
        return {
            "docs": len(self.docs),
            "docs_valid": sum(1 for d in self.docs.values() if d.valid),
            "chunks": len(self.chunks),
            "by_status": dict(by_status),
            "by_quality": dict(by_quality),
            "leak_skipped": len(self.skipped_leak),
            "leak_guard_patterns": self.guard.patterns_loaded,
            "clues": len(self.clues),
        }


def _norm_text(t: str) -> str:
    return re.sub(r"\s+", "", t or "")


def _snip(t: str, n: int = 90) -> str:
    t = re.sub(r"\s+", "", t or "")
    return t if len(t) <= n else t[:n] + "…"


def search_all(indices: Iterable[RegulationIndex], **kw) -> list[RetrievedChunk]:
    """在多个索引上检索并合并（保留供多知识库部署使用）。"""
    merged: list[RetrievedChunk] = []
    for idx in indices:
        merged.extend(idx.search(**kw))
    merged.sort(key=lambda x: -x.score)
    return merged
