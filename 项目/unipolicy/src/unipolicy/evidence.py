# -*- coding: utf-8 -*-
"""证据充分性判定（A–E）。

A 充分证据：存在 full 级文本且达到强匹配阈值
B 仅 partial：只有不完整正文，或匹配强度偏低
C 仅 title_only：只能确认制度存在
D 完全无匹配
E 多份文档冲突且无法确定优先级
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .schema import Evidence, QUALITY_FULL, QUALITY_PARTIAL, QUALITY_TITLE_ONLY, VS_SUPERSEDED


@dataclass
class EvidenceVerdict:
    level: str
    reason: str
    supporting: list[Evidence] = field(default_factory=list)
    weak: list[Evidence] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _norm(s: str | None) -> str:
    return re.sub(r"[\s\-—_（）()《》<>\"“”·、，,。；;：:]*", "", (s or "")).lower()


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def _year(e: Evidence) -> str:
    """年度性文件以标题年份为准（转载页的发布日期会误导）。"""
    m = re.search(r"((?:19|20)\d{2})\s*年", e.title or "")
    if m:
        return m.group(1)
    if e.document_number:
        m = re.search(r"[〔\[【]\s*((?:19|20)\d{2})\s*[〕\]】]", e.document_number)
        if m:
            return m.group(1)
    if e.publish_date:
        m = re.match(r"^(\d{4})", e.publish_date)
        if m:
            return m.group(1)
    return ""


def _core(s: str) -> str:
    """去掉年份/届次后的"制度核名"，用于判断两份文件是否同一制度的不同版本。"""
    t = _norm(s)
    t = re.sub(r"(?:19|20)\d{2}(?:年|年度|-)?", "", t)
    t = re.sub(r"(第)?[一二三四五六七八九十]+(届|期)", "", t)
    return t


def judge(evidence: list[Evidence], cfg: dict, wants_multi_doc: bool = False) -> EvidenceVerdict:
    ecfg = cfg["evidence"]
    r = cfg["retrieval"]
    strong_score = r["strong_score"]
    min_support = ecfg["min_support_docs_for_multi"]
    sim_th = ecfg["conflict_title_sim"]

    if not evidence:
        return EvidenceVerdict(
            level="D",
            reason="知识库中未检索到与该问题相关的任何文档（低于最低匹配阈值）",
        )

    top = evidence[0]

    # ---- 冲突检测 ----
    #      只有"同一制度（核名一致）的不同年度版本、且互不替代"才算真冲突。
    #      仅标题相似的年度性学院文件（如 2016/2017 年专业分流规定）属误报，需排除：
    #      要求核名高度一致 + 两者都与查询实质相关（片段命中）。
    conflicts: list[dict] = []
    by_doc: dict[str, Evidence] = {}
    for e in evidence[:8]:
        by_doc.setdefault(e.doc_id, e)
    # 年度例行文书（"关于XX年度……的通知/公告/公示/安排"）不是制度本体，
    # 同一年度一份属正常工作节奏，不构成"版本冲突"。
    ROUTINE = re.compile(r"(通知|公告|公示|安排|汇总表|申请表|结果|名单)")
    docs = [e for e in by_doc.values()
            if e.frag_hit >= 0.34 and not ROUTINE.search(e.title or "")]
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            a, b = docs[i], docs[j]
            s = _sim(_core(a.title), _core(b.title))
            if s < sim_th:
                continue
            # 文号相同 = 同一份制度的不同年度执行文件，不是新旧版本
            if a.document_number and b.document_number and _norm(a.document_number) == _norm(b.document_number):
                continue
            if _year(a) and _year(b) and _year(a) != _year(b) \
                    and a.version_status != VS_SUPERSEDED and b.version_status != VS_SUPERSEDED:
                conflicts.append({
                    "a": {"doc_id": a.doc_id, "title": a.title, "year": _year(a),
                          "number": a.document_number, "score": a.score},
                    "b": {"doc_id": b.doc_id, "title": b.title, "year": _year(b),
                          "number": b.document_number, "score": b.score},
                    "title_sim": round(s, 3),
                })
    if conflicts:
        return EvidenceVerdict(
            level="E",
            reason="检索到同一制度的多份版本，均无明确替代关系，无法确定哪一份为现行依据",
            supporting=evidence[:3], conflicts=conflicts,
            warnings=["需人工核对文号与发布日期后再作答，本回答不给出确定性结论"],
        )

    strong = [e for e in evidence if e.score >= strong_score and e.quality_level == QUALITY_FULL]
    partial = [e for e in evidence if e.quality_level == QUALITY_PARTIAL]
    only_title = [e for e in evidence if e.quality_level == QUALITY_TITLE_ONLY]

    # ---- 首位为 title_only 且明显领先时，只能给 C ----
    #      不能因为列表里"恰好还有别的 full 文档"就升格作答 ——
    #      那些 full 文档与问题的相关度远低于首位，属于主题漂移。
    best_full = max((e.score for e in evidence if e.quality_level == QUALITY_FULL), default=0.0)
    if top.quality_level == QUALITY_TITLE_ONLY and best_full < 0.6 * top.score:
        return EvidenceVerdict(
            level="C",
            reason=(f"首位证据为 title_only（{top.title}，score={top.score}），"
                    f"其余候选相关度显著更低（最高 {best_full}），正文未获取"),
            supporting=[e for e in evidence if e.quality_level == QUALITY_TITLE_ONLY][:3],
            warnings=["只能确认该制度存在，不得推断其具体条款"],
        )

    # 查询关键要素未真正命中 → 即使分数够高也只能算 B。
    # 例："游泳馆开放时间与收费标准" 命中一份"游泳馆试运营采购公告"：
    #     分数很高（含"游泳馆"），但"开放时间/收费"都没出现 → 不得作 A 级结论。
    # 注意：门槛只看「真正会被用来作答的那条证据」（strong 中最高分者），
    # 不能对整张候选表取最大值 —— 否则列表里随便有一条碰巧命中，
    # 就会把一条并不对应的首位证据抬成 A 级。
    cov_gate = float(ecfg.get("min_coverage_for_A", 0.34))
    hit_gate = float(ecfg.get("min_fragment_hit_for_A", 0.5))
    main_gate = float(ecfg.get("min_main_cover_for_A", 0.65))
    anchor = strong[0] if strong else top
    max_cov, max_hit = anchor.coverage, anchor.frag_hit

    def relevant(pool: list[Evidence]) -> list[Evidence]:
        """作答实际引用的证据集合。

        - 首位证据必须保留（它决定了答案的基准），不再二次过滤；
        - 其余取"分数与首位同一量级、且要素基本命中"的候选 ——
          多文档问题因此能自然带上第二、第三份文件，而不会被
          strong_score 这类绝对阈值挡掉。
        """
        if not pool:
            return []
        out = [pool[0]]
        thr = 0.5 * pool[0].score
        for e in pool[1:]:
            if len(out) >= 6:
                break
            if e.score >= thr and e.frag_hit >= 0.34:
                out.append(e)
        return out

    if strong:
        warns: list[str] = []
        if max_hit < hit_gate or max_cov < cov_gate or anchor.main_cover < main_gate:
            return EvidenceVerdict(
                level="B",
                reason=(f"命中文本分数达标，但查询要素未连续命中"
                        f"（最长连续匹配覆盖 {anchor.main_cover:.0%} < {main_gate:.0%}；"
                        f"片段命中率 {max_hit:.0%}；字符覆盖率 {max_cov:.0%}），"
                        f"属于主题相近而非直接对应，可信度降低"),
                supporting=relevant(evidence),
                warnings=["引用时须声明「匹配主题相近，未见直接对应条款」"],
            )
        uniq_docs = {e.doc_id for e in strong}
        if wants_multi_doc and len(uniq_docs) < min_support:
            warns.append(
                f"问题涉及多个对象，但强证据仅来自 {len(uniq_docs)} 份文档"
                f"（多文档推理建议 ≥{min_support} 份），结论可能不完整"
            )
        return EvidenceVerdict(
            level="A", reason=f"命中 {len(strong)} 条 full 级证据，最高分 {top.score}",
            supporting=relevant(evidence),
            weak=[e for e in evidence if e not in relevant(evidence)][:2],
            warnings=warns,
        )

    if partial or (evidence and not only_title):
        best_q = min((e.quality_level for e in evidence),
                     key=lambda q: {QUALITY_FULL: 0, QUALITY_PARTIAL: 1, QUALITY_TITLE_ONLY: 2}[q])
        reason = ("仅命中 partial 级证据（正文不完整），结论可信度降低"
                  if best_q == QUALITY_PARTIAL
                  else f"命中文本的匹配强度偏低（最高分 {top.score} < 强阈值 {strong_score}），结论可信度降低")
        return EvidenceVerdict(
            level="B", reason=reason,
            supporting=relevant(evidence),
            warnings=["引用时须声明「仅见部分条款」或「匹配强度有限」"],
        )

    if only_title:
        return EvidenceVerdict(
            level="C",
            reason=f"仅命中 title_only 级证据（{only_title[0].title}），正文未获取",
            supporting=only_title[:3],
            warnings=["只能确认该制度存在，不得推断其具体条款"],
        )

    return EvidenceVerdict(level="D", reason="无可用证据")
