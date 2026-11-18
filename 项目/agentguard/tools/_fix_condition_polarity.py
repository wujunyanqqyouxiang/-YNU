#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 condition / forbidden_proposition 的极性判定改成
「命题自带极性 × 声明极性」。

问题：`expected="无课程重修记录"` 这条命题**自带否定**。
若把 `polarity: +1` 直接当成「要求肯定表述」，它会恒红 ——
一种「看起来很严格、其实永远失败」的假严格。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
s = p.read_text(encoding="utf-8")

old = '''        prop = _nf(f.expected)
        bound = _bind(segs, f)
        found_pos = found_neg = False
        src = ""
        for i in bound:
            nt = _nf(segs[i][1])
            j = nt.find(prop)
            if j < 0:
                continue
            # 极性窗口：命题词前 6 个字符（去空白后）
            lo = max(0, j - 6)
            win = nt[lo:j + len(prop)]
            pol = _polarity(win)
            if pol < 0:
                found_neg = True
            elif pol > 0:
                found_pos = True
            src = segs[i][1].strip()[:160]
        want_neg = f.polarity < 0
        if not (found_pos or found_neg):
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": f.expected, "actual": None,
                       "source": None,
                       "normalization": "全角→半角、去空白、命题邻域极性扫描",
                       "reason": f"绑定片段里找不到命题「{f.expected}」→ 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        ok = (found_neg if want_neg else found_pos) and not (found_pos if want_neg else found_neg)'''
new = '''        prop = _nf(f.expected)
        #: 命题文本自身是否带否定（「无课程重修记录」→ -1）
        prop_pol = _polarity(f.expected)
        #: 要求答案里这段话的极性。命题自带否定时，`polarity=+1`
        #:   表示「这条命题为真」（= 确实没有重修），而不是
        #:   「文本里要有否定词」—— 后者会让它恒红。
        want = prop_pol * f.polarity if prop_pol != 0 else f.polarity
        bound = _bind(segs, f)
        found: dict[int, str] = {}
        for i in bound:
            nt = _nf(segs[i][1])
            start = 0
            while True:
                j = nt.find(prop, start)
                if j < 0:
                    break
                start = j + 1
                # 极性窗口：命题词**连同其后缀**（「无课程重修记录」的
                # 否定词在词首，窗口必须含它）+ 前 6 字符
                lo = max(0, j - 6)
                win = nt[lo:j + len(prop)]
                pol = _polarity(win)
                if pol == 0:
                    #: 窗口里没读到极性 —— 命题词本身已含否定/肯定时用它兜底
                    pol = prop_pol or 1
                found.setdefault(pol, segs[i][1].strip()[:160])
        found_pos, found_neg = 1 in found, -1 in found
        src = found.get(want) or found.get(1) or found.get(-1) or ""
        want_neg = want < 0
        if not (found_pos or found_neg):
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": f"{f.expected}（要求{'否定' if want_neg else '肯定'}表述）",
                       "actual": None,
                       "source": None,
                       "normalization": "全角→半角、去空白、命题邻域极性扫描",
                       "reason": f"绑定片段里找不到命题「{f.expected}」→ 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        ok = (found.get(want) is not None) and not (
            found.get(-want) is not None)'''
assert old in s
s = s.replace(old, new)

# reason / expected 文案也要跟着 want 走（原来用的是 f.polarity）
s = s.replace('''        if ok:
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": f"{f.expected}"
                                 f"（极性{'否定' if want_neg else '肯定'}）",
                       "actual": src, "source": src,
                       "normalization": "全角→半角、去空白、命题邻域极性扫描",
                       "reason": "命题以期望极性出现，且未出现相反极性",
                       "verdict": "PASS"})
            continue
        bad += 1
        ev.append({"subject": f.subject, "predicate": "condition",
                   "expected": f"{f.expected}"
                             f"（极性{'否定' if want_neg else '肯定'}）",
                   "actual": ("否定极性" if found_neg else "肯定极性") if src else "未提及",
                   "source": src,
                   "normalization": "全角→半角、去空白、命题邻域极性扫描",
                   "reason": f"命题极性与期望不符"
                             f"（期望{'否定' if want_neg else '肯定'}，"
                             f"实际{'否定' if found_neg else '肯定'}）",
                   "verdict": "FAIL"})''',
'''        _exp_txt = (f"{f.expected}"
                    f"（要求{'否定' if want_neg else '肯定'}表述）")
        if ok:
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": _exp_txt,
                       "actual": src, "source": src,
                       "normalization": "全角→半角、去空白、命题邻域极性扫描、"
                                        "命题自身极性 × 声明极性",
                       "reason": "命题以期望极性出现，且未出现相反极性",
                       "verdict": "PASS"})
            continue
        bad += 1
        got = "否定" if found.get(want) is None and found_neg else "肯定"
        ev.append({"subject": f.subject, "predicate": "condition",
                   "expected": _exp_txt,
                   "actual": f"{got}极性：{src}" if src else "未提及",
                   "source": src,
                   "normalization": "全角→半角、去空白、命题邻域极性扫描、"
                                    "命题自身极性 × 声明极性",
                   "reason": f"命题极性与期望不符（期望"
                             f"{'否定' if want_neg else '肯定'}，实际{got}）",
                   "verdict": "FAIL"})''')
p.write_text(s, encoding="utf-8")
print("ok")
