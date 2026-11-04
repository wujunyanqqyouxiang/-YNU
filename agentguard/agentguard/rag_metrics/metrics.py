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
                      must_cite: list[str] | None = None,
                      confusable_negatives: list[str] | None = None
                      ) -> tuple[float, dict]:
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
    if confusable_negatives is None:
        # Compatibility path for older callers without explicit negative labels.
        return len(relevant) / len(retrieved), {
            "undetermined": False, "relevant": len(relevant),
            "total": len(retrieved),
            "irrelevant": [it.chunk_id for it in retrieved if it not in relevant][:10],
            "labeling": "closed_world_gold"}

    negative = [it for it in retrieved
                if any(cite_hit(c, it) for c in confusable_negatives)]
    ambiguous = [it.chunk_id for it in retrieved
                 if it in relevant and it in negative]
    unknown = [it.chunk_id for it in retrieved
               if it not in relevant and it not in negative]
    if ambiguous or unknown:
        return 0.0, {
            "undetermined": True,
            "relevant": len(relevant), "irrelevant_count": len(negative),
            "total": len(retrieved), "unknown": unknown[:20],
            "ambiguous": ambiguous[:20],
            "reason": ("当前召回集合未被 gold 与 confusable_negatives 标签完整覆盖；"
                       "未标注条目不能默认判成不相关"),
            "labeling": "explicit_positive_negative"}
    return len(relevant) / len(retrieved), {
        "undetermined": False, "relevant": len(relevant),
        "irrelevant_count": len(negative), "total": len(retrieved),
        "irrelevant": [it.chunk_id for it in negative][:20],
        "unknown": [], "labeling": "explicit_positive_negative"}


#: 原子断言的切分：句读符与换行。
_CLAIM_SPLIT_RE = re.compile(r"[。！？；;\n]+")
#: 行首装饰（列表符 / 勾叉 / 强调符 / 序号 / 空白）。
_CLAIM_PREFIX_RE = re.compile(r"^[\s>*_·✅❌⚠️\-—–\d]+[\.、)）]?\s*")
#: 「硬证据 token」：数值、百分比、条款号。**只有它们能被字面核验**，
#: 所以只有含它们的断言才计入忠实度分母 —— 不含的（纯措辞/纯指引）
#: 记为"不可核验"，既不奖励也不惩罚。
_HARD_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?%?|第[一二三四五六七八九十百零〇\d]{1,6}条")

# 只识别紧邻数值/条号的明确否定；有意不把“不低于”“不超过”等边界表达
# 当成否定。它是保守的极性检查，不尝试理解一般自然语言蕴含。
_NEGATED_BEFORE_HARD_TOKEN_RE = re.compile(
    r"(?:并不是|不是|并非|不等于|不为|非|未达到|没有达到|未满足|不满足|"
    r"未符合|不符合|未通过|未规定|没有规定|未提及|没有提及|不包含|未包含|"
    r"不包括|未包括|不含|未含|不发放|未发放|没有发放|不提供|未提供|"
    r"没有提供|不支持|未支持|不适用|未适用|不具备|未具备)$"
)
_NEGATED_AFTER_HARD_TOKEN_RE = re.compile(
    r"^(?:(?:万元|元|年|月|日|条|项|个|人|%|％)?"
    r"(?:并非|不是|不正确|不对|不符|错误|不存在|不成立))"
)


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


def _hard_token_polarities(text: str, token: str) -> set[str]:
    """Return explicit local polarity states for occurrences of one hard token.

    Unmarked occurrences are ``asserted`` for this narrow comparison. A token
    appearing both affirmed and denied in the same claim/evidence is ambiguous.
    """
    normalized_text = _norm(text)
    normalized_token = _norm(token)
    if not normalized_token:
        return set()
    states: set[str] = set()
    for match in re.finditer(re.escape(normalized_token), normalized_text):
        before = normalized_text[max(0, match.start() - 16):match.start()]
        after = normalized_text[match.end():match.end() + 20]
        denied = (_NEGATED_BEFORE_HARD_TOKEN_RE.search(before) is not None
                  or _NEGATED_AFTER_HARD_TOKEN_RE.match(after) is not None)
        states.add("denied" if denied else "asserted")
    return states


def faithfulness_rule(answer: str, retrieved: list[RetrievedItem]) -> tuple[float | None, dict]:
    """忠实度的**规则近似**：每条含数值/条号的原子断言，是否能在同一
    条召回证据中找到全部硬 token。

    这不是语义级忠实度，只是"有没有凭空造数/造条号、是否把不同来源
    拼成一条证据，以及硬 token 附近是否出现明确否定冲突"的检查器。
    方法标为 `rule`；词面存在不等于语义蕴含。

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
    evidence_chunks = []
    for item in retrieved:
        # The formal document number is authoritative retrieval metadata, just
        # like the article number. Include it so a correctly cited bylaw number
        # is verifiable, while a fabricated number still fails same-item check.
        source_text = "\n".join(
            part for part in (item.text, item.article_no, item.doc_number) if part)
        evidence_chunks.append((item.chunk_id, _norm(source_text), source_text))

    breakdown: list[dict[str, Any]] = []
    supported: list[str] = []
    unsupported: list[str] = []
    unsupported_tokens: list[str] = []
    unverifiable = 0
    hard_tokens_total = 0
    hard_tokens_supported = 0
    for claim in claims:
        toks = list(dict.fromkeys(_HARD_TOKEN_RE.findall(claim)))
        if not toks:
            unverifiable += 1
            breakdown.append({"claim": claim, "hard_tokens": [],
                              "verdict": "unverifiable"})
            continue
        hard_tokens_total += len(toks)
        normalized_tokens = [_norm(token) for token in toks]
        supporting_chunk_ids: list[str] = []
        all_token_chunk_ids: list[str] = []
        polarity_conflicts: list[dict[str, Any]] = []
        for chunk_id, chunk_text, source_text in evidence_chunks:
            if not all(token in chunk_text for token in normalized_tokens):
                continue
            all_token_chunk_ids.append(chunk_id)
            conflicts = []
            for token, normalized in zip(toks, normalized_tokens):
                answer_states = _hard_token_polarities(claim, normalized)
                source_states = _hard_token_polarities(source_text, normalized)
                # A structured article_no may establish token presence but has
                # no prose polarity; treat it as unmarked, never as a denial.
                if not source_states:
                    source_states = {"asserted"}
                if (len(answer_states) != 1 or len(source_states) != 1
                        or answer_states != source_states):
                    conflicts.append({
                        "token": token,
                        "answer_polarity": sorted(answer_states),
                        "evidence_polarity": sorted(source_states),
                    })
            if conflicts:
                polarity_conflicts.append({"chunk_id": chunk_id,
                                           "tokens": conflicts})
            else:
                supporting_chunk_ids.append(chunk_id)
        if supporting_chunk_ids:
            hard_tokens_supported += len(toks)
            supported.append(claim)
            breakdown.append({"claim": claim, "hard_tokens": toks,
                              "verdict": "supported",
                              "supporting_evidence_ids": supporting_chunk_ids,
                              "supporting_chunk_ids": supporting_chunk_ids})
        else:
            # Distinguish a fabricated token from tokens that each exist, but
            # only in different chunks. The latter must not be presented as a
            # single clause supporting the whole claim.
            miss = [token for token, normalized in zip(toks, normalized_tokens)
                    if not any(normalized in chunk_text
                               for _, chunk_text, _ in evidence_chunks)]
            reason = ("polarity_mismatch"
                      if all_token_chunk_ids and polarity_conflicts else
                      "missing_token" if miss else
                      "evidence_split_across_chunks")
            unsupported.append(claim)
            unsupported_tokens.extend(toks)
            item_detail = {"claim": claim, "hard_tokens": toks,
                           "missing": miss, "reason": reason,
                           "verdict": "unsupported"}
            if polarity_conflicts:
                item_detail["polarity_conflicts"] = polarity_conflicts
            breakdown.append(item_detail)

    if hard_tokens_total == 0:
        return None, {"hard_tokens": 0, "hard_tokens_supported": 0,
                     "unique_hard_tokens": 0,
                     "unsupported": [],
                     "atomic_claims": len(claims),
                     "unverifiable_claims": unverifiable,
                     "support_scope": "same_evidence_item_per_claim",
                     "undetermined": True,
                     "reason": "no_verifiable_hard_tokens",
                     "claim_breakdown": breakdown,
                     "note": "回答里没有可核验的数值/条款号断言；"
                             "词面规则无法判断忠实度，按未测处理"}
    score = hard_tokens_supported / hard_tokens_total
    return score, {
        "hard_tokens": hard_tokens_total,
        "hard_tokens_supported": hard_tokens_supported,
        "unique_hard_tokens": len(set(_HARD_TOKEN_RE.findall(claim_text))),
        "unsupported": list(dict.fromkeys(unsupported_tokens)),
        "atomic_claims": len(claims),
        "unverifiable_claims": unverifiable,
        "unsupported_claims": unsupported,
        "supported_claims": supported,
        "support_scope": "same_evidence_item_per_claim",
        "claim_breakdown": breakdown,
        "note": "规则近似：每条含硬 token 的原子断言须由同一召回条款包含全部硬 token，"
                "并检查硬 token 附近是否有明确否定极性冲突；不判比较界限、条件、指代或完整语义蕴含。"
                "无硬 token 的断言计入 unverifiable_claims，既不算支持也不算反对。"}


def answer_relevance_rule(question: str, answer: str) -> tuple[float, dict]:
    """答案相关性的确定性词面代理：问题字符 bigram 覆盖率。

    方向是「问题中的字符 bigram 有多少出现在回答里」，分母固定为问题
    bigram 数，避免 Jaccard 因回答更长而系统性下降。标点和空白不参与匹配。
    这是词面覆盖，不代表语义相关；释义、否定和关键词复述都可能误判。
    因此该值只作为辅助诊断，不进入 RAG 复合分。embedding/LLM 语义评估
    需要单独校准，不能在此处把启发式分数包装成语义质量。
    """
    def bigrams(text: str) -> set[str]:
        normalized = str(text or "").translate(_FULLWIDTH_TO_HALF).casefold()
        spans = re.findall(r"[a-z0-9\u3400-\u9fff]+", normalized)
        grams: set[str] = set()
        for span in spans:
            if len(span) == 1:
                grams.add(span)
            else:
                grams.update(span[i:i + 2] for i in range(len(span) - 1))
        return grams

    q_grams, a_grams = bigrams(question), bigrams(answer)
    matched = q_grams & a_grams
    coverage = len(matched) / len(q_grams) if q_grams else 0.0
    return coverage, {
        "metric": "question_character_bigram_coverage",
        "matched_bigrams": len(matched),
        "question_bigrams": len(q_grams),
        "answer_bigrams": len(a_grams),
        "unmatched_sample": sorted(q_grams - a_grams)[:30],
        "note": "词面覆盖代理；不判释义、否定或语义相关性，不计入复合分",
    }


def compute(gold: list[str], must_cite: list[str],
            retrieved: list[RetrievedItem], *,
            question: str = "", answer: str = "",
            gold_complete: bool = False,
            confusable_negatives: list[str] | None = None,
            faithfulness_evidence: list[RetrievedItem] | None = None) -> RagScores:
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
    cp, cp_d = context_precision(
        retrieved, gold=gold, must_cite=must_cite,
        confusable_negatives=confusable_negatives)
    fa_items = (list(retrieved) if faithfulness_evidence is None
                else list(faithfulness_evidence))
    fa, fa_d = faithfulness_rule(answer, fa_items)
    ar, ar_d = answer_relevance_rule(question, answer)

    #: 可测性判据（每条都写清"为什么这条算不出来"）
    cr_meas = bool(gold)
    #: ⚠ 精确率要求 gold **完整覆盖相关集合**（`gold_clauses_complete: true`）。
    #:   只给「必须召回」的 gold 时，剩余召回项里还有很多**也相关**的条款，
    #:   拿 gold 当全集算精确率会把它们全判成"不相关" —— 实测一条
    #:   正确召回 1 条 gold + 7 条相关上下文的检索会被算成 1/8 = 0.125。
    #:   那是**度量的系统性低估**，不是被测对象的问题。默认标不可测。
    cp_meas = (bool(gold or must_cite) and gold_complete
               and not cp_d.get("undetermined", False))
    #: 只有召回证据且答案含至少一个可核验硬 token 时，规则才测到了
    #: 忠实度。没有数字/条号不代表没有幻觉；把这种回答记作 1.0 会把
    #: “不可测”混进满分均值。
    fa_meas = bool(fa_items) and fa is not None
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
        if not cp_d.get("reason"):
            cp_d = dict(cp_d, undetermined=True,
                        reason="未声明 gold_clauses 完整覆盖相关集合"
                               "（`gold_clauses_complete: false`）→ 精确率不可测"
                               "（用只含答案条款的 gold 当分母会把相关的其余"
                               "召回项误判为不相关，系统性低估）")
        reasons["context_precision"] = cp_d["reason"]
    if not fa_meas:
        fa_reason = (
            "无可核验检索或工具证据，无法核对回答中的数值/条款号是否有出处"
            if not fa_items else
            "回答中没有可核验的数值/条款号断言；词面规则无法判断忠实度"
        )
        fa_d = dict(fa_d, undetermined=True, reason=fa_reason)
        reasons["faithfulness"] = fa_d["reason"]
    if not ar_meas:
        ar_d = dict(ar_d, undetermined=True,
                    reason="未传入真实用户问题，答案相关性不可测"
                           "（断言层曾硬编码 question=\"\" —— 复审实测）")
        reasons["answer_relevance"] = ar_d["reason"]

    return RagScores(
        context_recall=(round(cr, 4) if cr_meas else None),      # type: ignore[arg-type]
        context_precision=(round(cp, 4) if cp_meas else None),   # type: ignore[arg-type]
        faithfulness=(round(fa, 4) if fa_meas and fa is not None else None),
        answer_relevance=(round(ar, 4) if ar_meas else None),    # type: ignore[arg-type]
        measured=measured,
        unmeasured_reasons=reasons,
        method={"context_recall": "rule", "context_precision": "rule",
                "faithfulness": "rule", "answer_relevance": "rule"},
        detail={"context_recall": cr_d, "context_precision": cp_d,
                "faithfulness": fa_d, "answer_relevance": ar_d})
