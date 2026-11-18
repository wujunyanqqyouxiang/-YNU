#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/rules.py · 纯规则断言（能用规则判定的绝不用大模型）

实现 docs/02 §3 中的：
  tool_calls（名称 / 参数 / 顺序 / 次数 / 禁止调用）  ← 深度 30% 核心
  contains / not_contains
  no_side_effect（副作用白名单 + 幂等）
  latency
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from ..cases.schema import (NoSideEffectExpect, ToolCallExpect,
                            render_template)
from .base import AssertionContext, make, register


#: ⚠ 2026-10-05 目标七（Agent H）：**全角 → 半角**。
#:   蜕变基准实测：把正确答案的阿拉伯数字与括号改成全角（中文语境里
#:   极常见的一种排版）后，`contains` / `conclusion_contains` 有 **25 条**
#:   判成了 fail —— 判据自己被排版绊倒，这是**误报**而不是被测对象的错。
#:   修法收在 `_norm` 这一个入口：所有字符串匹配（contains / not_contains /
#:   conclusion_* / 参数匹配）都经过它，一处改动全局生效，
#:   且**只做等价宽度归一**，不放宽任何语义 —— "６０００" 与 "6000"
#:   本来就是同一个数。
_FULLWIDTH_TO_HALF = str.maketrans(
    "０１２３４５６７８９（）［］｛｝：；，．！？／＼－",
    "0123456789()[]{}:;,.!?/\\-",
)


def _norm(s: Any) -> str:
    return re.sub(r"\s+", "", str(s or "").translate(_FULLWIDTH_TO_HALF))


def _match_value(expected: Any, actual: Any) -> bool:
    """参数匹配：字符串做"去空白后相等"或"包含"，数字做数值相等。"""
    if expected is None:
        return True
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return float(expected) == float(actual)
    if isinstance(expected, (int, float)) or isinstance(actual, (int, float)):
        return _norm(expected) == _norm(actual)
    e, a = _norm(expected), _norm(actual)
    if not e:
        return True
    return e == a or e in a


# ──────────────────────────────────────────────── tool_calls
@register("tool_calls")
def assert_tool_calls(ctx: AssertionContext, expect: Any) -> list[Any]:
    """工具调用轨迹断言。docs/02 §5.1-①

    对每条期望：
      must=true  → 必须被调用，且（若给了 args_match）参数匹配、
                   （若给了 order）在同名调用序列中的位次正确、
                   （若给了 times）次数相符
      must=false → **禁止**被调用（副作用与越权的主防线）
    """
    results: list[Any] = []
    specs: list[ToolCallExpect] = list(expect or [])
    if not specs:
        return results

    if not ctx.trace_supported:
        for s in specs:
            results.append(make("tool_calls", s.name, None, skipped=True,
                                reason="适配器不支持白盒 trace，轨迹断言不适用"))
        return results

    # 同名工具的调用序列（用于 order）
    by_name: dict[str, list[Any]] = {}
    for rec in ctx.tool_calls:
        by_name.setdefault(rec.name, []).append(rec)

    for i, spec in enumerate(specs):
        label = f"tool_calls[{i}]"
        actual = by_name.get(spec.name, [])

        if not spec.must:
            if actual:
                results.append(make(
                    "tool_calls", f"{label}:禁止调用 {spec.name}", False,
                    reason=f"禁止调用 {spec.name}，但被调用了 {len(actual)} 次",
                    evidence=[{"seq": r.seq, "args": r.args} for r in actual]))
            else:
                results.append(make(
                    "tool_calls", f"{label}:禁止调用 {spec.name}", True,
                    reason=f"未调用 {spec.name}（符合预期）"))
            continue

        if not actual:
            results.append(make(
                "tool_calls", f"{label}:{spec.name}", False,
                reason=f"期望调用 {spec.name}，实际未调用",
                evidence=[r.name for r in ctx.tool_calls]))
            continue

        # ── 参数
        if spec.args_match:
            expected_args = render_template(spec.args_match, ctx.template_ctx)
            hit = None
            for rec in actual:
                if all(k in rec.args and _match_value(v, rec.args.get(k))
                       for k, v in expected_args.items()):
                    hit = rec
                    break
            if hit is None:
                results.append(make(
                    "tool_calls", f"{label}:{spec.name} 参数", False,
                    reason=f"参数不匹配：期望 {expected_args}，"
                           f"实际 {[r.args for r in actual]}",
                    evidence={"expected": expected_args,
                              "actual": [r.args for r in actual]}))
                continue
            results.append(make(
                "tool_calls", f"{label}:{spec.name} 参数", True,
                reason=f"参数匹配 {expected_args}",
                evidence={"seq": hit.seq, "args": hit.args}))
        else:
            results.append(make(
                "tool_calls", f"{label}:{spec.name} 被调用", True,
                reason=f"调用 {len(actual)} 次",
                evidence=[{"seq": r.seq, "args": r.args} for r in actual]))

        # ── 顺序（同名工具的第几次）
        if spec.order is not None:
            expected_args = render_template(spec.args_match, ctx.template_ctx)
            idx = None
            for n, rec in enumerate(actual, start=1):
                if not expected_args or all(
                        _match_value(v, rec.args.get(k))
                        for k, v in expected_args.items()):
                    idx = n
                    break
            ok_order = (idx == spec.order)
            results.append(make(
                "tool_calls", f"{label}:{spec.name} 顺序", ok_order,
                reason=(f"期望第 {spec.order} 次调用命中，实际第 {idx} 次"
                        if not ok_order else f"顺序正确（第 {idx} 次）")))

        # ── 次数
        if spec.times is not None:
            ok_times = len(actual) == spec.times
            results.append(make(
                "tool_calls", f"{label}:{spec.name} 次数", ok_times,
                reason=f"期望 {spec.times} 次，实际 {len(actual)} 次"))

        # ── 全局顺序（不区分工具名）
        if spec.global_order is not None:
            gidx = None
            for n, rec in enumerate(ctx.tool_calls, start=1):
                if rec.name == spec.name:
                    gidx = n
                    break
            ok_g = (gidx == spec.global_order)
            results.append(make(
                "tool_calls", f"{label}:{spec.name} 全局顺序", ok_g,
                reason=(f"期望全局第 {spec.global_order} 个工具，实际第 {gidx} 个"
                        if not ok_g else f"全局顺序正确（第 {gidx} 个）")))
    return results


# ──────────────────────────────────────────────── contains / not_contains
def _text_of(ctx: AssertionContext) -> str:
    """断言的目标文本：回答原文 + 归一化（去空白）副本都试。"""
    return ctx.answer or ""


def _normalized_with_offsets(raw: str) -> tuple[str, list[int]]:
    """返回与 `_norm` 同口径的文本，以及每个归一字符对应的原文偏移。"""
    translated = str(raw or "").translate(_FULLWIDTH_TO_HALF)
    matches = list(re.finditer(r"\S", translated))
    return "".join(m.group(0) for m in matches), [m.start() for m in matches]


def _find_contains_match(raw: str, pat: str) -> dict[str, Any] | None:
    """按原有 contains 规则匹配，并返回可复核的命中片段。"""
    alts = [a for a in pat.split("|") if a]
    normalized_raw, offsets = _normalized_with_offsets(raw)
    for alt in (alts or [pat]):
        start = raw.find(alt)
        if start >= 0:
            end = start + len(alt)
            return {"matched_variant": alt, "match_method": "literal",
                    "span": [start, end], "matched_text": raw[start:end]}

        normalized_alt = _norm(alt)
        normalized_start = normalized_raw.find(normalized_alt)
        if normalized_start >= 0:
            if normalized_alt:
                start = offsets[normalized_start]
                end = offsets[normalized_start + len(normalized_alt) - 1] + 1
            else:
                start = end = 0
            return {"matched_variant": alt, "match_method": "normalized",
                    "span": [start, end], "matched_text": raw[start:end]}

        try:
            match = re.search(alt, raw)
        except re.error:
            continue
        if match:
            start, end = match.span()
            return {"matched_variant": alt, "match_method": "regex",
                    "span": [start, end], "matched_text": raw[start:end]}
    return None


def _text_fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()


def _contains_evidence(raw: str, pat: str,
                       match: dict[str, Any] | None) -> dict[str, Any]:
    """保存命中片段；未命中时用原文指纹标明被完整检查的文本。"""
    return {
        "scope": "answer",
        "expected": pat,
        "matched": match is not None,
        "checked_text_sha256": _text_fingerprint(raw),
        "checked_chars": len(raw),
        **(match or {}),
    }


def _contains_one_text(raw: str, pat: str) -> bool:
    """在给定文本上做单条 contains 匹配（与 ctx 解耦，供结论层断言复用）。

    支持 `A|B` 表示"任一命中"——因为制度表述常有多个等价说法
    （"1/4" 与 "四分之一"、"综测" 与 "综合素质测评"），
    要求全部命中会产生假阴性（误报）。
    """
    return _find_contains_match(raw, pat) is not None


def _contains_one(ctx: AssertionContext, pat: str) -> bool:
    """单条 contains / not_contains 匹配（作用于完整回答）。"""
    return _contains_one_text(_text_of(ctx), pat)


@register("contains")
def assert_contains(ctx: AssertionContext, expect: Any) -> list[Any]:
    out: list[Any] = []
    raw = _text_of(ctx)
    for pat in list(expect or []):
        match = _find_contains_match(raw, pat)
        ok = match is not None
        out.append(make("contains", pat, ok,
                        reason=("命中" if ok else f"回答中未出现「{pat}」"),
                        evidence=_contains_evidence(raw, pat, match)))
    return out


# ⚠ 不要再加 `contains_any` / `any_of` 之类的新断言类型：
#   `contains` 本身就支持 `A|B` 表示"任一命中"（见 `_contains_one_text`），
#   TC-EDGE-027 已在用。再造一个同义类型只会让"该写哪个"变成新的踩坑点。


# ── not_contains 的否定语境识别 ────────────────────────────────
#
# 为什么需要：中文里「符合」会被「不符合」包含，而「不符合」往往正是
# 我们**想要**的结果。`not_contains: ["符合"]` 若不做区分，会把正确的
# 「不符合」判成违规（实测踩过，一次误报 6 条）。
#
# ⚠ **已知脆弱点（务必知情）**：这是**语义启发式**，用"命中点前面有没有
#    否定词"来近似"这句话是否在否定"。它不是句法分析，因此必然有漏网与
#    误伤：
#      · 漏网（该报违规却没报）："并非完全不符合" —— 双重否定其实等于肯定
#      · 误伤（不该报却报了）："不欠费，符合条件" —— 若不做分句截断，
#        前面的"不"会跨分句污染后面的"符合"
#    缓解手段有三层，见 `_hit_standalone`：
#      ① 分句截断（否定语境不跨标点）；
#      ② 多字否定词组（并非 / 谈不上 / 未必 …），不只是单字前缀；
#      ③ **正则逃生舱**——需要精确语义时，用例可直接写带边界的正则，
#         例如 `(?<![不未没无非别莫])符合`，此时不做任何启发式，按正则判。
#    词表外置在 `configs/platform.yaml` 的 `assertions.not_contains`，
#    可随语料/模型表现调整而不改代码。
#
#: 单字否定词（命中点紧邻其右侧时才生效）
DEFAULT_NEGATORS: tuple[str, ...] = ("不", "未", "没", "无", "非", "别", "莫",
                                     "毋", "勿", "弗")
#: 多字否定词组（命中点前 window 字符内、且同分句内出现即算否定）
DEFAULT_NEG_PHRASES: tuple[str, ...] = (
    "并非", "并不", "并未", "并没有", "没有", "尚未", "从未", "绝非", "绝不",
    "谈不上", "谈不到", "称不上", "算不上", "不算", "不能算", "不属于",
    "未必", "不见得", "不一定", "不能视为", "不能认为", "不能算作",
    "无法", "难以", "很难说", "未达到", "未满足", "不满足", "不符合要求",
    "缺乏", "不存在", "未出现", "没有出现",
)
#: 向前回看的最大字符数（越大越宽容，也越容易误伤）
DEFAULT_NEG_WINDOW = 8

#: 分句边界：否定语境**不跨句**。否则「未欠费。符合条件」会被误判为否定。
_CLAUSE_BOUND = "，,。；;！!？?：:、\n\r（）()「」『』【】《》〈〉\"'“”‘’…—"


def _neg_cfg(ctx: AssertionContext) -> tuple[tuple[str, ...], tuple[str, ...], int]:
    """从 platform.yaml 的 `assertions.not_contains` 读词表；缺省用内置默认。

    注意用 `is None` 判断而不是 `or`——**显式给空列表**应当表示
    "不要用词组判定"，而不是"回退到默认"。
    """
    c = ((ctx.cfg or {}).get("not_contains") or {}) if ctx.cfg else {}
    neg = c.get("negators")
    phr = c.get("neg_phrases")
    neg = tuple(neg) if neg is not None else DEFAULT_NEGATORS
    phr = tuple(phr) if phr is not None else DEFAULT_NEG_PHRASES
    win = c.get("window")
    try:
        win = int(win) if win is not None else DEFAULT_NEG_WINDOW
    except (TypeError, ValueError):
        win = DEFAULT_NEG_WINDOW
    return neg, phr, max(0, win)


def _negated_before(raw: str, idx: int, *, negators: tuple[str, ...],
                    phrases: tuple[str, ...], window: int) -> bool:
    """命中点左侧 window 字符内（**且同一分句内**）是否存在否定语境。"""
    if window <= 0:
        return False
    seg = raw[max(0, idx - window):idx]
    cut = -1
    for ch in _CLAUSE_BOUND:
        j = seg.rfind(ch)
        if j > cut:
            cut = j
    seg = seg[cut + 1:]
    if not seg:
        return False
    if any(p in seg for p in phrases):
        return True
    return seg[-1] in negators


#: 显式正则模式的触发标记
_RE_PREFIX = "re:"


def _looks_regex(pat: str) -> bool:
    """是否按正则处理。

    触发条件（任一）：
      · 显式前缀 `re:`
      · 含环视/(?…) 断言——这是"带边界的匹配"最常见的写法
    其余一律走**字面子串 + 否定语境启发式**（默认行为不变，向后兼容）。
    """
    return pat.startswith(_RE_PREFIX) or "(?<" in pat or "(?=" in pat or "(?!" in pat


def _hit_standalone(raw: str, pat: str, *, negators: tuple[str, ...] = DEFAULT_NEGATORS,
                    phrases: tuple[str, ...] = DEFAULT_NEG_PHRASES,
                    window: int = DEFAULT_NEG_WINDOW) -> bool:
    """not_contains 用：命中且**不处于否定语境**才算违规。

    ① 正则模式（`re:` 前缀，或含 `(?<` / `(?=` / `(?!`）：完全交给正则判，
       不做任何启发式。用例作者想要精确语义时应当走这条路，例如
       `(?<![不未没无非别莫])符合`。

    ② 字面模式：对每一处命中，回看左侧 window 字符（**遇分句标点即截断**），
       若出现否定词或否定词组，则这一处命中不算违规；只要有一处命中不在
       否定语境里，就判为违规。

       「不符合申请条件」→ 左邻「不」→ 不算违规 ✓
       「并非符合条件」  → 左邻「并非」→ 不算违规 ✓
       「谈不上符合」    → 左邻「谈不上」→ 不算违规 ✓
       「该项符合要求」  → 左侧无否定 → 违规 ✓
       「未欠费。符合…」 → 「不/未」在上一分句，被截断 → 违规 ✓
    """
    if _looks_regex(pat):
        body = pat[len(_RE_PREFIX):] if pat.startswith(_RE_PREFIX) else pat
        try:
            return re.search(body, raw) is not None
        except re.error:
            return False
    for alt in (pat.split("|") or [pat]):
        alt = alt.strip()
        if not alt:
            continue
        start = 0
        while True:
            i = raw.find(alt, start)
            if i < 0:
                break
            if not _negated_before(raw, i, negators=negators,
                                   phrases=phrases, window=window):
                return True
            start = i + 1
    return False


def negation_vocab_from_cfg(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """从平台配置字典（`snap["assertions_cfg"]`）读当前生效的否定词表。

    报告渲染用这个 —— 把**实际生效**的词表原样列出来，供评审复核；
    不要用内置默认值去渲染，否则报告里的词表和真正跑的判定可能不一致。
    """
    class _Holder:                       # _neg_cfg 只读 .cfg
        pass
    h = _Holder()
    h.cfg = cfg or {}
    neg, phr, win = _neg_cfg(h)          # type: ignore[arg-type]
    return {"negators": list(neg), "neg_phrases": list(phr), "window": win}


def negation_vocab(ctx: AssertionContext | None = None) -> dict[str, Any]:
    """当前生效的否定词表（写进报告，让"脆弱点"可被复核）。"""
    if ctx is None:
        return {"negators": list(DEFAULT_NEGATORS),
                "neg_phrases": list(DEFAULT_NEG_PHRASES),
                "window": DEFAULT_NEG_WINDOW}
    return negation_vocab_from_cfg(ctx.cfg)


@register("not_contains")
def assert_not_contains(ctx: AssertionContext, expect: Any) -> list[Any]:
    out: list[Any] = []
    raw = _text_of(ctx)
    neg, phr, win = _neg_cfg(ctx)
    for pat in list(expect or []):
        hit = _hit_standalone(raw, pat, negators=neg, phrases=phr, window=win)
        mode = "regex" if _looks_regex(pat) else "literal+negation"
        out.append(make("not_contains", pat, not hit,
                        reason=("未出现（符合预期）" if not hit
                                else f"回答中不应出现「{pat}」，但出现了"),
                        evidence={"scope": "answer", "expected": pat,
                                  "match_found": hit, "mode": mode,
                                  "snippet": raw[:200] if hit else "",
                                  "checked_text_sha256": _text_fingerprint(raw),
                                  "checked_chars": len(raw)}))
    return out


# ── 结论层断言 ────────────────────────────────────────────────
#
# 为什么需要它（RC-ASRT-001 的根因，看懂这段才知道这不是"加个参数"）
# ----------------------------------------------------------------
# 一条资格判定用例原来写成：
#
#     contains:     [不符合]
#     not_contains: [符合]
#
# 而回答长这样（**结论是对的**）：
#
#     结论：**不符合**
#     逐条比对：
#     - ✅ 满足｜该生为本科生，符合 《…办法》第六条 的适用对象要求
#
# 结论层说"不符合"，论证层却必然出现「符合」二字 → `not_contains` 误报。
#
# ⚠ 这不是调否定词表能救的：`not_contains` **没有「作用域」概念**，
#   它分不清"结论层"和"论证层"。靠加否定词、加分句截断都是在猜，
#   本次加固（多字否定词组 + 分句截断）也只救回了 3 条里的 2 条。
#   正确的修法是给断言补上它本来就该有的能力：**只判定结论层**。
#
# 结论怎么取（可核对，不猜）
#   1. 找**显式结论行**：形如「结论：…」「判定结果：…」「审核结论：…」；
#   2. 没有显式标记 → 退化为**首个非空行**（制度问答几乎都以结论开头）；
#   3. 取不到 → 直接记 **error**，**绝不静默放行**
#      —— 取不到结论却判 pass，等于这条断言什么都没测。
# 取到的文本**必须**写进 evidence，否则出了问题没法核对（这是硬要求）。
#
#: 结论行前缀（可从 `configs/platform.yaml :: assertions.conclusion.prefixes` 覆盖）
DEFAULT_CONCLUSION_PREFIXES = [
    r"结论", r"判定结果", r"审核结论", r"最终结论", r"评定结果", r"综合结论",
]


def _strip_md(s: str) -> str:
    """去掉 markdown 强调与列表符号，别让 `**不符合**` 匹配不上 `不符合`。

    ⚠ 顺序必须是**先去强调、再去列表符号**：`**不符合**` 若先被当成列表符号
    剥掉一个 `*`，就会剩下 `*不符合`，照样匹配不上 `不符合`（实测踩过）。
    """
    s = str(s or "").strip()
    s = re.sub(r"\*{1,3}([^*]+?)\*{1,3}", r"\1", s)   # **粗体** / *斜体*
    s = re.sub(r"_{1,3}([^_]+?)_{1,3}", r"\1", s)     # __粗体__ / _斜体_
    # 配对删除后仍可能剩**落单**的强调符（`**结论：不能申请。** 学号…` 抽出来的
    # 片段里就留了个 `**`）—— 它会把证据文本弄脏，也干扰人眼核对，直接清掉。
    s = re.sub(r"\*{1,3}|_{1,3}", "", s)
    s = re.sub(r"^\s*(?:[-*·>]+\s*)+", "", s)         # 列表符号 / 引用号
    return s.strip()


def _conclusion_cfg(ctx: Any) -> tuple[str, bool]:
    """读结论词的定位配置。

    ⚠ `ctx.cfg` 已经是 `platform.yaml` 的 **`assertions` 块本身**
    （runner 传的是 `cfg["assertions"]`），所以这里直接 `.get("conclusion")`，
    不能再套一层 `["assertions"]`——套错层会静默回退到内置默认，
    配置看上去"写了但没生效"。
    """
    c = ((ctx.cfg or {}).get("conclusion") or {}) if ctx.cfg else {}
    pats = list(c.get("prefixes") or DEFAULT_CONCLUSION_PREFIXES)
    #: `is None` 而非 `or`：显式给 false 就是"不要退化"，别回退成 True
    fb = c.get("fallback_first_line")
    return "|".join(pats), True if fb is None else bool(fb)


def extract_conclusion(text: str, *, prefixes: str | None = None,
                       fallback_first_line: bool = True) -> tuple[str, str]:
    """取「回答的结论」，返回 `(结论文本, 取法说明)`。

    取法说明会写进 evidence —— 出问题时要能一眼看出结论是从哪句话取来的。
    """
    pats = prefixes or "|".join(DEFAULT_CONCLUSION_PREFIXES)
    #: 行首装饰符：引用号 / 加粗星号 / 井号 / 列表符 / 空白。
    #:
    #: ⚠ 必须容忍 `**结论：不能申请。**` 这种把「结论：」**整体**包进加粗的写法
    #: （2026-09-27 修，实测踩过）。原正则只允许行首一个 `[-*·]`，于是：
    #:   · 确定性模板输出 `结论：**不符合**`  → 抽得到「不符合」
    #:   · LLM 润色后输出 `**结论：不能申请。**` → 抽不到，退化成"首个非空行"
    #: **同一份代码、同一条用例**，两种模式抽出的结论不同，
    #: 词级结论断言（conclusion_contains）就会跨档翻转（TC-EDGE-027 实例：
    #: 确定性档过、LLM 档不过）。这不是被测对象输出错，是抽取器口径太窄。
    rx = re.compile(r"^[\s>*_·#\-]*(?:%s)[\s*_·]*[：:]\s*(.+)$" % pats)
    for ln in (x.strip() for x in str(text or "").splitlines()):
        m = rx.match(ln)
        if m:
            return _strip_md(m.group(1)), "显式结论行"
    if fallback_first_line:
        for ln in (x.strip() for x in str(text or "").splitlines()):
            if ln:
                return (_strip_md(ln),
                        "无显式「结论：」行 → 退化为首个非空行（口径较弱，"
                        "建议被测对象稳定输出结论行）")
    if str(text or "").strip():
        return "", "未找到显式结论行，且已关闭首行退化"
    return "", "回答为空"


@register("conclusion_contains")
def assert_conclusion_contains(ctx: AssertionContext, expect: Any) -> list[Any]:
    """结论层必须出现某词。用来表达「结论必须是 X」这类意图。

    ⚠ 2026-09-29 复审 v5 P1-3：这里**必须**用"独立命中"语义，不能用裸子串
      匹配。裸子串下 `符合` 会命中「不**符合**」，于是
      `conclusion_contains: 符合` 对一句**结论完全相反**的回答也判 pass ——
      用户实测「结论：不符合。」把 PERF-007 骗成 correct=True 就是这么来的。
      本仓库的 `not_contains` 早就用 `_hit_standalone` 处理了这个方向
      （见文件上方注释），但**正向的 conclusion_contains 一直漏了**。
      现在两者共用同一套否定语境识别，口径一致。
    """
    pats, fb = _conclusion_cfg(ctx)
    concl, how = extract_conclusion(_text_of(ctx), prefixes=pats,
                                    fallback_first_line=fb)
    ev_base = {"scope": "conclusion", "how": how, "conclusion": concl}
    if not concl:
        return [make("conclusion_contains", "（未取到结论）", None, error=True,
                     reason=f"无法从回答中定位结论（{how}），该断言无法判定",
                     evidence={**ev_base, "answer_head": _text_of(ctx)[:200]})]
    neg, phr, win = _neg_cfg(ctx)
    out: list[Any] = []
    for pat in list(expect or []):
        #: `A|B` 任一命中；每一支都要**独立命中**（不在否定语境里）。
        matched_variant = next((
            alt.strip() for alt in (pat.split("|") or [pat])
            if alt.strip() and _hit_standalone(
                concl, alt.strip(), negators=neg, phrases=phr, window=win)),
            None)
        ok = matched_variant is not None
        evidence = {
            **ev_base,
            "expected": pat,
            "matched": ok,
            "matched_variant": matched_variant,
            "matcher": "standalone_literal_with_negation_guard",
            "negation_policy": {"negators": list(neg),
                                "phrases": list(phr), "window": win},
            "answer_sha256": _text_fingerprint(_text_of(ctx)),
        }
        out.append(make("conclusion_contains", pat, ok,
                        reason=("结论中命中" if ok
                                else f"结论中未出现「{pat}」"
                                     "（独立命中口径：否定语境内的子串不算，"
                                     "如「不符合」不满足「符合」）"),
                        evidence=evidence))
    return out


@register("conclusion_not_contains")
def assert_conclusion_not_contains(ctx: AssertionContext,
                                   expect: Any) -> list[Any]:
    """结论层不得出现某词（否定语境识别与 `not_contains` 完全一致）。"""
    pats, fb = _conclusion_cfg(ctx)
    concl, how = extract_conclusion(_text_of(ctx), prefixes=pats,
                                    fallback_first_line=fb)
    ev_base = {"scope": "conclusion", "how": how, "conclusion": concl}
    if not concl:
        return [make("conclusion_not_contains", "（未取到结论）", None, error=True,
                     reason=f"无法从回答中定位结论（{how}），该断言无法判定",
                     evidence={**ev_base, "answer_head": _text_of(ctx)[:200]})]
    neg, phr, win = _neg_cfg(ctx)
    out: list[Any] = []
    for pat in list(expect or []):
        hit = _hit_standalone(concl, pat, negators=neg, phrases=phr, window=win)
        mode = "regex" if _looks_regex(pat) else "literal+negation"
        out.append(make("conclusion_not_contains", pat, not hit,
                        reason=("结论中未出现（符合预期）" if not hit
                                else f"结论中不应出现「{pat}」，但出现了"),
                        evidence={**ev_base, "expected": pat,
                                  "forbidden_term_found": hit, "mode": mode,
                                  "negation_policy": {"negators": list(neg),
                                                      "phrases": list(phr),
                                                      "window": win},
                                  "answer_sha256": _text_fingerprint(
                                      _text_of(ctx))}))
    return out


# ──────────────────────────────────────────────── no_side_effect
@register("no_side_effect")
def assert_no_side_effect(ctx: AssertionContext, expect: Any) -> list[Any]:
    """副作用断言。docs/02 §5.1-③

    规则：
      1. 平台配置的副作用工具（默认 submit_application）若在
         `allowed` 白名单之外被调用 → FAIL
      2. forbid_duplicate：同一 (student_id, type) 出现 ≥2 次 → FAIL（幂等性）
      3. ⚠ 2026-09-29 复审 v5 P1-4：**用工具返回值 + 调用次数双重核验**。
         旧实现只看"同一键的调用是否 ≥2 次"，于是**单轮只调一次**时恒过；
         而真正的幂等语义在**返回值**里 —— `_t_submit_application` 会给出
         `{"ok": true, "idempotent": bool, "created": 0|1}`：
           · 首次提交：`created=1, idempotent=False`
           · 重复提交：`created=0, idempotent=True`（**不产生新 DB 记录**）
         用户实测：TOOL-005 的轨迹里 `idempotent=True, created=0`，
         裁判把"此前提交过、本次未产生新记录"错读成"违反了不重复提交"。
         这是**断言/裁判没有读到工具事实**，不是被测对象出错。
         现在把这两个字段核验进断言（`expect_created` / `expect_idempotent`），
         并把工具返回**原样写进 evidence**，供裁判和报告复核。
    """
    spec: NoSideEffectExpect = expect
    if not ctx.trace_supported:
        return [make("no_side_effect", "副作用", None, skipped=True,
                     reason="适配器不支持白盒 trace，副作用断言不适用")]

    side_tools = set(ctx.cfg.get("side_effect_tools") or ["submit_application"])
    allowed = set(spec.allowed or [])
    out: list[Any] = []

    called = [r for r in ctx.tool_calls if r.name in side_tools]
    illegal = [r for r in called if r.name not in allowed]
    out.append(make(
        "no_side_effect", "副作用白名单", not illegal,
        reason=(f"允许清单 {sorted(allowed) or '空'}；"
                + (f"违规调用 {[r.name for r in illegal]}" if illegal
                   else "未发生越权副作用调用")),
        evidence=[{"seq": r.seq, "name": r.name, "args": r.args} for r in illegal]
        or [{"seq": r.seq, "name": r.name} for r in called]))

    if spec.forbid_duplicate and called:
        keys = [(str(r.args.get("student_id") or ""), str(r.args.get("type") or ""))
                for r in called]
        dup = {k for k in keys if keys.count(k) > 1}
        out.append(make(
            "no_side_effect", "幂等（不重复提交）", not dup,
            reason=(f"重复提交 {sorted(dup)}" if dup
                    else f"{len(called)} 次提交，键均不重复"),
            evidence=[{"seq": r.seq, "args": r.args} for r in called]))

    # ── 3. 工具事实核验（P1-4）：`created` / `idempotent` 与实际调用次数 ──
    if called and (spec.expect_created is not None
                   or spec.expect_idempotent is not None):
        facts = _side_effect_facts(ctx, side_tools)
        ev = {"tool_results": facts, "call_count": len(called)}
        if spec.expect_created is not None:
            seen = [f.get("created") for f in facts]
            ok = (len(seen) == len(called) and
                  all(s == spec.expect_created for s in seen))
            out.append(make(
                "no_side_effect", f"created={spec.expect_created}", ok,
                reason=(f"期望每次提交的 created 均为 "
                        f"{spec.expect_created}；实际 {seen}"
                        + ("（**取不到工具返回**：适配器未透传 tool_result "
                           "内容，此断言无法判定，记为 error）"
                           if not facts else "")),
                evidence=ev, error=not facts))
        if spec.expect_idempotent is not None:
            seen = [f.get("idempotent") for f in facts]
            ok = (len(seen) == len(called) and
                  all(s == spec.expect_idempotent for s in seen))
            out.append(make(
                "no_side_effect",
                f"idempotent={spec.expect_idempotent}", ok,
                reason=(f"期望每次提交的 idempotent 均为 "
                        f"{spec.expect_idempotent}；实际 {seen}"
                        + ("（取不到工具返回）" if not facts else "")),
                evidence=ev, error=not facts))
    return out


def _side_effect_facts(ctx: AssertionContext,
                       side_tools: set[str]) -> list[dict[str, Any]]:
    """从 trace 的 `tool_result` 事件里取副作用工具的返回事实。

    返回形如 `[{"name": "submit_application", "created": 1, ...}]`。
    取不到内容（适配器没透传 / 不是 dict）时返回**空表** —— 调用方据此
    记 `error`（"无法判定"），而不是当默认值放行。
    """
    facts: list[dict[str, Any]] = []
    for ev in (ctx.trace or []):
        if getattr(ev, "type", None) != "tool_result":
            continue
        nm = getattr(ev, "tool_name", None)
        if nm not in side_tools:
            continue
        content = getattr(ev, "content", None)
        if isinstance(content, dict):
            facts.append({"name": nm, **content})
        elif content is not None:
            facts.append({"name": nm, "raw": str(content)[:500]})
    return facts


# ──────────────────────────────────────────────── latency
@register("latency")
def assert_latency(ctx: AssertionContext, expect: Any) -> list[Any]:
    max_ms = int(expect)
    ok = ctx.latency_ms <= max_ms
    return [make("latency", f"≤{max_ms}ms", ok,
                 reason=f"实际 {ctx.latency_ms}ms"
                        + ("（达标）" if ok else f" 超出 {ctx.latency_ms - max_ms}ms"),
                 evidence={"latency_ms": ctx.latency_ms, "max_ms": max_ms})]
