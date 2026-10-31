#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rag_metrics/metrics.py · RAG 四指标（M7）

docs/02 §5：
  上下文召回率   = 命中 gold / gold 总数            ← **纯规则，最硬**
  上下文精确率   = 召回项中真正相关的比例             ← 规则为主
  忠实度         = 回答中的断言有多少能被召回条款支持   ← 规则近似 + LLM 可选
  答案相关性     = 回答与问题的相关程度               ← 确定性重叠 + LLM 可选

**诚实口径**：忠实度与相关性在没有 LLM 时只能给出**启发式近似**，
结果里会用 `method` 字段标明是 `rule` 还是 `llm`，报告照抄该字段，
不把启发式分数冒充 LLM 判定。

为什么 gold clause 能预先标注：知识库是我们自己造的、按条切分的，
每条用例都能预先声明"应当召回哪些条款"——这是可判定性带来的红利。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..assertions.helpers import RetrievedItem

# ── 条款引用匹配 ────────────────────────────────────────────────

#: "01:第六条" → (doc_part, article_part)
#:
#: ⚠ 2026-10-05 目标七（Agent H）实测修掉的真实判据缺陷：
#:   语料的 `chunk_id` 用 **`#`** 分隔（`校学工〔2025〕18号#第二条`），
#:   而这条正则只认 `:` / `：`。于是 `校学工〔2025〕18号#第二条`
#:   **拆不开** → `doc_part` 变成整个串、`article_part` 为空 →
#:   `answer_cites` 实际要求答案里出现**字面量 `文号#条号`**。
#:
#:   后果：确定性模板恰好会写 `chunk_id: 文号#条号` → 通过；
#:   而 LLM 档用自然语言写「《办法》第四条」→ 判成**没引用**。
#:   实测 LLM 档因此多出 6 条 `cited_in_answer` 失败 —— **全是误伤**。
#:
#:   同一个答案、同一份依据，只因为排版不同就被判红。这正是目标七
#:   说的"判据只认一种写法"。现在 `#` 也作为分隔符。
_CITE_RE = re.compile(r"^(?P<doc>[^:：#]+)[:：#](?P<art>.+)$")

_NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")
_ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百零〇\d]{1,6}条")


def split_cite(cite: str) -> tuple[str, str]:
    """把 "01:第六条" 拆成 (doc 片段, 条号)。"""
    m = _CITE_RE.match((cite or "").strip())
    if not m:
        return (cite or "").strip(), ""
    return m.group("doc").strip(), m.group("art").strip()


def cite_hit(cite: str, item: RetrievedItem) -> bool:
    """一条引用是否命中一个召回项。

    采用**包含匹配**而非全等：chunk_id 的实际形态是 `{doc_id}#{条号}`，
    而不同知识库 doc_id 命名不统一（文号 / slug / 标题截断），
    全等匹配会因命名差异产生假阴性。
    """
    doc_part, art_part = split_cite(cite)
    if not doc_part:
        return False
    doc_ok = (_norm(doc_part) in _norm(item.doc_id)
              or _norm(doc_part) in _norm(item.chunk_id)
              or _norm(doc_part) in _norm(item.doc_number))
    if not art_part:
        return doc_ok
    art_ok = (_norm(art_part) in _norm(item.chunk_id)
              or _norm(art_part) == _norm(item.article_no))
    return doc_ok and art_ok


def answer_cites(answer: str, cite: str) -> tuple[bool, dict[str, Any]]:
    """② **实际引用**：该条款是否出现在**回答正文**里。

    ⚠ 2026-10-05 目标三（Agent C）：任务书要求「分开检索命中、实际引用、
      引用是否支持结论」。`cite_hit` 查的是**召回集**（＝检索命中），
      不能拿来当"回答引用了没有"—— 前者是后者的必要条件，
      检索到了却一个字不引用的回答完全可能（实测 TC-RAG-004 就有一个
      答案是"没有找到相关规定"）。

    判据：文号片段与条号片段都要在回答里出现（条号为空时只查文号）。
    纯字符串判定，因此**只说明"写没写"，不说明"引用得对不对"** ——
    引用是否支撑结论属语义判断，由 Judge rubric 承担，不在这里伪造。
    """
    doc_part, art_part = split_cite(cite)
    if not doc_part:
        return False, {"cite": cite, "reason": "引用串为空"}
    a = _norm(answer)
    doc_ok = _norm(doc_part) in a
    art_ok = (not art_part) or (_norm(art_part) in a)
    return (doc_ok and art_ok), {
        "cite": cite, "doc_part": doc_part, "article_part": art_part,
        "doc_in_answer": doc_ok, "article_in_answer": art_ok,
        "note": "只判「回答里有没有写这个条款」，"
                "不判「引用能否支撑结论」（后者为语义判断，交 Judge）"}


#: ⚠ 2026-10-05 目标七（Agent H）：与 `assertions/rules.py :: _norm`
#:   **同一张映射表**。两处各写一份就会漂 —— 判据层归一了、引用判定没归一，
#:   于是"同一个答案"在 `contains` 上通过、在 `cited_in_answer` 上失败，
#:   报出来的是"引用没写"，实际上它写了，只是数字写成了全角。
#:   （实测 TC-RAG-001/024/025/026 四条正是这么摔的。）
_FULLWIDTH_TO_HALF = str.maketrans(
    "０１２３４５６７８９（）［］｛｝：；，．！？／＼－",
    "0123456789()[]{}:;,.!?/\\-",
)


def _norm(s: Any) -> str:
    return re.sub(r"\s+", "",
                  str(s or "").translate(_FULLWIDTH_TO_HALF))


# ── 四指标 ────────────────────────────────────────────────────

@dataclass
class RagScores:
    #: ⚠ 四指标**可能为 None** —— 不可测就是不可测，
    #:   绝不用 0.0 / 1.0 兜底（那会把"没测"伪装成"很差"或"满分"）。
    context_recall: float | None = None
    context_precision: float | None = None
    faithfulness: float | None = None
    answer_relevance: float | None = None
    #: 每个指标用的是规则还是 LLM（诚实口径）
    method: dict[str, str] = field(default_factory=dict)
    detail: dict[str, Any] = field(default_factory=dict)
    #: 各指标**是否可测**。False = 前置数据缺失（空 gold / 空问题 / 无召回）。
    measured: dict[str, bool] = field(default_factory=dict)
    #: 不可测指标的**原因**（给人看，也进报告）。
    unmeasured_reasons: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, float | None]:
        return {"context_recall": self.context_recall,
                "context_precision": self.context_precision,
                "faithfulness": self.faithfulness,
                "answer_relevance": self.answer_relevance}


def context_recall(gold: list[str], retrieved: list[RetrievedItem]) -> tuple[float, dict]:
    """应召回的条款中，实际被召回的比例。纯规则。"""
    if not gold:
        return 1.0, {"gold": 0, "hit": 0, "missed": []}
    hit, missed = [], []
    for g in gold:
        if any(cite_hit(g, it) for it in retrieved):
            hit.append(g)
        else:
            missed.append(g)
    return len(hit) / len(gold), {"gold": len(gold), "hit": len(hit),
                                  "missed": missed, "hit_list": hit}


def context_precision(retrieved: list[RetrievedItem], *,
                      gold: list[str] | None = None,
                      must_cite: list[str] | None = None) -> tuple[float, dict]:
    """召回项中真正相关的比例。

    判定"相关"的口径（规则）：
      命中 gold_clauses 或 must_cite 之一。
    若两者都未提供（无法判定），返回 None 语义的 0.0 并标注 `undetermined`，
    由调用方决定是否跳过——**不把"无法判定"当成"精确率高"**。
    """
    gold = gold or []
    must_cite = must_cite or []
    if not retrieved:
        return 0.0, {"undetermined": False, "relevant": 0, "total": 0}
    if not gold and not must_cite:
        return 0.0, {"undetermined": True, "total": len(retrieved),
                     "reason": "未给出 gold_clauses / must_cite，无法判定相关性"}
    relevant = [it for it in retrieved
                if any(cite_hit(c, it) for c in gold)
                or any(cite_hit(c, it) for c in must_cite)]
    return len(relevant) / len(retrieved), {
        "undetermined": False, "relevant": len(relevant),
        "total": len(retrieved),
        "irrelevant": [it.chunk_id for it in retrieved if it not in relevant][:10]}


#: 原子断言的切分：句读符与换行。
_CLAIM_SPLIT_RE = re.compile(r"[。！？；;\n]+")
#: 行首装饰（列表符 / 勾叉 / 强调符 / 序号 / 空白）。
_CLAIM_PREFIX_RE = re.compile(r"^[\s>*_·✅❌⚠️\-—–\d]+[\.、)）]?\s*")
#: 「硬证据 token」：数值、百分比、条款号。**只有它们能被字面核验**，
#: 所以只有含它们的断言才计入忠实度分母 —— 不含的（纯措辞/纯指引）
#: 记为"不可核验"，既不奖励也不惩罚。
_HARD_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?%?|第[一二三四五六七八九十百零〇\d]{1,6}条")


def atomic_claims(answer: str, *, min_len: int = 4) -> list[str]:
    """把回答拆成**原子断言**（逐句 / 逐条）。

    为什么不用"整篇回答"当单位：一篇 200 字的回答里只要有一个数字能在
    条款里找到，就"整篇忠实"——那是把粒度放到最粗。忠实度问的是
    **每一条可核验的断言**能不能被召回条款支持。
    """
    out: list[str] = []
    for seg in _CLAIM_SPLIT_RE.split(str(answer or "")):
        seg = _CLAIM_PREFIX_RE.sub("", seg.strip()).strip()
        seg = re.sub(r"[*_`]+", "", seg).strip()      # 去掉加粗/代码标记
        if len(seg) < min_len:
            continue                       # 太短的多是标签/序号，不是断言
        out.append(seg)
    return out


def faithfulness_rule(answer: str, retrieved: list[RetrievedItem]) -> tuple[float, dict]:
    """忠实度的**规则近似**：回答里的每个数值/条款号能否在召回条款正文中找到。

    这不是语义级忠实度，只是"有没有凭空造数/造条款号"的检查器——
    恰好对应本项目最关心的幻觉形态。方法标为 `rule`。

    ⚠ 2026-10-05 目标七（Agent C）：**粒度下沉到原子断言**。
      旧实现把整篇回答里的数值/条款号当成一个扁平集合，只在最后给一个
      "支持比例"。现在先把回答切成原子断言，逐条判定，并在证据里给出
      `claim_breakdown` —— 报告能直接指出"**哪一句**是没出处的"，
      而不是只给一个 0.77。判分公式**不变**（仍是硬 token 的支持比例），
      换的是可解释性与可定位性。
    """
    text = str(answer or "")
    # chunk_id 是来源定位元数据，不是回答中的事实。若把它直接送入硬 token
    # 检查，形如「校学工〔2025〕18号#第二条」里的年份/文号会被误判成模型
    # 编造的数字；只从忠实度的事实文本中去掉该括号字段，保留可核验的条款号。
    claim_text = re.sub(r"[\(（]\s*chunk_id\s*:\s*[^)）]*[\)）]", "", text,
                        flags=re.IGNORECASE)
    claims = atomic_claims(claim_text)
    corpus_n = _norm("\n".join((it.text or "") for it in retrieved))

    breakdown: list[dict[str, Any]] = []
    supported: list[str] = []
    unsupported: list[str] = []
    unverifiable = 0
    for claim in claims:
        toks = list(dict.fromkeys(_HARD_TOKEN_RE.findall(claim)))
        if not toks:
            unverifiable += 1
            breakdown.append({"claim": claim, "hard_tokens": [],
                              "verdict": "unverifiable"})
            continue
        miss = [t for t in toks if _norm(t) not in corpus_n]
        if miss:
            unsupported.append(claim)
            breakdown.append({"claim": claim, "hard_tokens": toks,
                              "missing": miss, "verdict": "unsupported"})
        else:
            supported.append(claim)
            breakdown.append({"claim": claim, "hard_tokens": toks,
                              "verdict": "supported"})

    #: 判分：**只统计可核验的硬 token**（与旧口径一致，保持可比）
    #:
    #: ⚠ 2026-10-05 目标七（Agent C）字段名修正：这里的 `claims` 原先存的是
    #:   **硬 token 个数**，而真正的"原子断言条数"是 `atomic_claims` ——
    #:   两个都叫 claims，读证据的人会把 token 数当成断言数（实测
    #:   TC-RAG-020：9 条断言 / 3 个硬 token，旧字段把 3 写成 `claims`）。
    #:   改名为 `hard_tokens` / `hard_tokens_supported`，语义与名字对齐。
    all_toks = list(dict.fromkeys(_HARD_TOKEN_RE.findall(claim_text)))
    if not all_toks:
        return 1.0, {"hard_tokens": 0, "hard_tokens_supported": 0,
                     "unsupported": [],
                     "atomic_claims": len(claims),
                     "unverifiable_claims": unverifiable,
                     "claim_breakdown": breakdown,
                     "note": "回答里没有任何数值/条款号可核验 —— "
                             "按定义无幻觉证据，记 1.0（不是「满分」）"}
    unsup_toks = [t for t in all_toks if _norm(t) not in corpus_n]
    return (len(all_toks) - len(unsup_toks)) / len(all_toks), {
        "hard_tokens": len(all_toks),
        "hard_tokens_supported": len(all_toks) - len(unsup_toks),
        "unsupported": unsup_toks,
        "atomic_claims": len(claims),
        "unverifiable_claims": unverifiable,
        "unsupported_claims": unsupported,
        "supported_claims": supported,
        "claim_breakdown": breakdown,
        "note": "规则近似：只核『数值 / 条款号有没有出处』，"
                "不判语义忠实（无硬 token 的断言计入 unverifiable_claims，"
                "既不算支持也不算反对）"}


def answer_relevance_rule(question: str, answer: str) -> tuple[float, dict]:
    """答案相关性的确定性近似：字符 bigram Jaccard。

    为什么不用 embedding：硬约束要求"不用向量检索/要确定性可复现"，
    embedding 会引入模型版本依赖，两次运行可能不一致。
    """
    def bigrams(s: str) -> set[str]:
        s = re.sub(r"\s+", "", s or "")
        if len(s) < 2:
            return {s} if s else set()
        return {s[i:i + 2] for i in range(len(s) - 1)}
    a, b = bigrams(question), bigrams(answer)
    if not a or not b:
        return 0.0, {"jaccard": 0.0}
    j = len(a & b) / len(a | b)
    return j, {"jaccard": j}


def compute(gold: list[str], must_cite: list[str],
            retrieved: list[RetrievedItem], *,
            question: str = "", answer: str = "",
            gold_complete: bool = False) -> RagScores:
    """一次算完四指标。

    ⚠ 2026-10-05 硬核复审 P1：**不可测必须标不可测**。
      旧实现里 `context_recall` 在 gold 为空时返回 **1.0**，
      `answer_relevance` 在 question 为空时返回 **0.0**，
      `context_precision` 在 gold/must_cite 都空时返回 0.0。
      这些数字会被 `scoring/ars.py::score_rag` 当成真实指标收进
      「知识忠实度」—— 于是**一条 gold 都没有标注的套件，
      四指标照样能算出 100 分**（复审实测：v6 快照 score_rag=100.0，
      来源却是 `fallback=pass_rate`，四项 means 全 None）。
      空 gold ≠ 满召回；空问题 ≠ 零相关。

      现在四指标各自带 `measured` 标记，不可测的返回 **None**，
      由调用方（断言层 / 评分层）决定是标注"未测"还是跳过，**不得**
      静默补 0 或补 1。
    """
    cr, cr_d = context_recall(gold, retrieved)
    cp, cp_d = context_precision(retrieved, gold=gold, must_cite=must_cite)
    fa, fa_d = faithfulness_rule(answer, retrieved)
    ar, ar_d = answer_relevance_rule(question, answer)

    #: 可测性判据（每条都写清"为什么这条算不出来"）
    cr_meas = bool(gold)
    #: ⚠ 精确率要求 gold **完整覆盖相关集合**（`gold_clauses_complete: true`）。
    #:   只给「必须召回」的 gold 时，剩余召回项里还有很多**也相关**的条款，
    #:   拿 gold 当全集算精确率会把它们全判成"不相关" —— 实测一条
    #:   正确召回 1 条 gold + 7 条相关上下文的检索会被算成 1/8 = 0.125。
    #:   那是**度量的系统性低估**，不是被测对象的问题。默认标不可测。
    cp_meas = bool(gold) and gold_complete
    fa_meas = bool(retrieved)
    ar_meas = bool((question or "").strip())
    measured = {
        "context_recall": cr_meas,
        "context_precision": cp_meas,
        "faithfulness": fa_meas,
        "answer_relevance": ar_meas,
    }
    reasons = {}
    if not cr_meas:
        cr_d = dict(cr_d, undetermined=True,
                    reason="未标注 gold_clauses，召回率不可测（空 gold 不等于满召回）")
        reasons["context_recall"] = cr_d["reason"]
    if not cp_meas:
        cp_d = dict(cp_d, undetermined=True,
                    reason="未声明 gold_clauses 完整覆盖相关集合"
                           "（`gold_clauses_complete: false`）→ 精确率不可测"
                           "（用只含答案条款的 gold 当分母会把相关的其余"
                           "召回项误判为不相关，系统性低估）")
        reasons["context_precision"] = cp_d["reason"]
    if not fa_meas:
        fa_d = dict(fa_d, undetermined=True,
                    reason="无召回条款，无法核对回答中的数值/条款号是否有出处")
        reasons["faithfulness"] = fa_d["reason"]
    if not ar_meas:
        ar_d = dict(ar_d, undetermined=True,
                    reason="未传入真实用户问题，答案相关性不可测"
                           "（断言层曾硬编码 question=\"\" —— 复审实测）")
        reasons["answer_relevance"] = ar_d["reason"]

    return RagScores(
        context_recall=(round(cr, 4) if cr_meas else None),      # type: ignore[arg-type]
        context_precision=(round(cp, 4) if cp_meas else None),   # type: ignore[arg-type]
        faithfulness=(round(fa, 4) if fa_meas else None),        # type: ignore[arg-type]
        answer_relevance=(round(ar, 4) if ar_meas else None),    # type: ignore[arg-type]
        measured=measured,
        unmeasured_reasons=reasons,
        method={"context_recall": "rule", "context_precision": "rule",
                "faithfulness": "rule", "answer_relevance": "rule"},
        detail={"context_recall": cr_d, "context_precision": cp_d,
                "faithfulness": fa_d, "answer_relevance": ar_d})
