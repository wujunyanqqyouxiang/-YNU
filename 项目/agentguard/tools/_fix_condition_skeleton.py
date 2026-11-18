#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""condition 断言改为「骨架匹配 + 邻域极性」。

# 为什么必须改

原实现拿 `expected` 的**整串**去答案里找子串：

    expected = "无课程重修记录"
    坏答案   = "该生有课程重修记录"

两者不是子串关系 → 什么都没找到 → 判 fail。

但 `condition_wrong` 变形恰恰就是把「无」换成「有」——
**去掉否定词之后，两句话的骨架完全一样**。
所以匹配必须在「骨架」上做，极性单独判定：

    expected 骨架 = 「课程重修记录」（剥掉极性标记）
    答案骨架命中 → 再看该处极性是 +1 还是 -1

这样「无课程重修记录」与「有课程重修记录」都能命中骨架，
差别被极性判定接住 —— 变形不再能蒙混过关。

# 骨架怎么剥

1. `_polarity` 逐词扫描，把**被消耗掉的**极性标记字符抠掉；
2. 剩下的就是骨架；
3. 兜底：若整体剥完骨架太短（≤1 字），说明命题整体就是一个
   极性词（「已获得」），此时用整串匹配 + 邻域极性。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
s = p.read_text(encoding="utf-8")

# ── 新增骨架提取函数，插在 _verdict_condition 之前 ────────────
anchor = "def _verdict_condition("
helper = '''def _strip_polarity(text: str) -> tuple[str, int, list[tuple[int, int]]]:
    """剥掉极性标记，返回 (骨架, 整体极性, 标记的 (起, 止) 区间列表)。

    >>> _strip_polarity("无课程重修记录")
    ('课程重修记录', -1, [(0, 1)])
    >>> _strip_polarity("已获得国家奖学金")
    ('获得国家奖学金', 1, [])
    >>> _strip_polarity("符合")
    ('', -1, [(0, 2)])

    极性区间用于「骨架命中后回看极性」—— 答案里可能是
    「**未**获得国家奖学金」这种把标记插在中间或后面的写法。
    """
    s = _nf_keep_unit(text)
    consumed = [False] * len(s)
    spans: list[tuple[int, int]] = []
    hits = 0
    for marker in sorted(_NEG_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                spans.append((i, i + len(marker)))
                hits += 1
            start = i + 1
    for marker in sorted(_POS_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                hits += 1
            start = i + 1
    pol = _polarity(text)
    skeleton = "".join(ch for i, ch in enumerate(s) if not consumed[i])
    return skeleton, pol, sorted(spans)


def _verdict_condition('''
assert anchor in s
s = s.replace(anchor, helper, 1)

# ── 替换 _verdict_condition 的主体 ────────────────────────────
start = s.index("def _verdict_condition(")
end = s.index("def _verdict_relation(")
new_cond = '''def _verdict_condition(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """条件事实：**骨架命中 + 邻域极性**必须同时成立。

    杀 `condition_wrong`（第六轮实测 1/53）。做法：

        expected = 「无课程重修记录」
          骨架 = 「课程重修记录」   整体极性 = -1
        答案 = 「该生**有**课程重修记录」
          骨架命中 ✓   该处极性 = +1
        期望 want = 骨架极性 × 声明极性 = -1 × 1 = -1
        实际 +1 ≠ -1 → FAIL

    为什么必须剥骨架：整串匹配时「无课程重修记录」与
    「有课程重修记录」**不是子串关系**，什么都没找到 ——
    变形把否定词一换，判据就看不见任何东西。

    极性扫描范围：骨架命中位置**前后各 8 个字符**（去空白后），
    以及该处的极性标记区间。取邻域而不是整段 —— 一段里
    「本学年已获得国家奖学金」与「要求无课程重修记录」同时存在，
    整段极性会被前一句带偏。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        skeleton, prop_pol, _spans = _strip_polarity(str(f.expected))
        #: 骨架太短（命题整体就是一个极性词，如「已获得」）时
        #: 退回整串匹配 —— 否则骨架为空，永远命中不了。
        use_skeleton = len(skeleton) >= 2
        needle = _nf(skeleton) if use_skeleton else _nf(f.expected)
        want = (prop_pol * f.polarity) if prop_pol != 0 else f.polarity
        bound = _bind(segs, f)
        found: dict[int, str] = {}
        for i in bound:
            nt = _nf(segs[i][1])
            start = 0
            while True:
                j = nt.find(needle, start)
                if j < 0:
                    break
                start = j + 1
                lo, hi = max(0, j - 8), j + len(needle) + 8
                pol = _polarity(nt[lo:hi])
                if pol == 0:
                    pol = prop_pol or 1
                found.setdefault(pol, segs[i][1].strip()[:160])
        found_pos, found_neg = 1 in found, -1 in found
        want_neg = want < 0
        if not (found_pos or found_neg):
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": f"{f.expected}（骨架「{needle or '—'}」，"
                                   f"要求{'否定' if want_neg else '肯定'}表述）",
                       "actual": None, "source": None,
                       "normalization": "全角→半角、去空白、极性标记剥离、"
                                        "骨架子串匹配、邻域极性扫描",
                       "reason": f"绑定片段里找不到骨架「{needle or '—'}」→ 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        ok = (found.get(want) is not None) and found.get(-want) is None
        src = found.get(want) or found.get(1) or found.get(-1) or ""
        _exp_txt = (f"{f.expected}（要求{'否定' if want_neg else '肯定'}表述）")
        if ok:
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": _exp_txt, "actual": src, "source": src,
                       "normalization": "全角→半角、去空白、极性标记剥离、"
                                        "骨架子串匹配、邻域极性扫描",
                       "reason": f"骨架命中且极性为"
                                 f"{'否定' if want_neg else '肯定'}，"
                                 f"无相反极性表述",
                       "verdict": "PASS"})
            continue
        bad += 1
        got = "肯定" if want_neg else "否定"
        ev.append({"subject": f.subject, "predicate": "condition",
                   "expected": _exp_txt,
                   "actual": f"{got}极性：{src}" if src else "未提及",
                   "source": src,
                   "normalization": "全角→半角、去空白、极性标记剥离、"
                                    "骨架子串匹配、邻域极性扫描",
                   "reason": f"骨架「{needle}」命中但极性**说反了**"
                             f"（期望{'否定' if want_neg else '肯定'}，"
                             f"实际{got}）",
                   "verdict": "FAIL"})
    return _roll(bad, unverifiable), ev


'''
s = s[:start] + new_cond + s[end:]
p.write_text(s, encoding="utf-8")
print("ok")
