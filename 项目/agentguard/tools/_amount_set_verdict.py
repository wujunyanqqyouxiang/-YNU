#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""金额判据升级：**该主体下的金额集合必须恰好等于期望值**。

# 为什么"找到了期望金额"不够

`amount_off_by_one` 变形把首行金额改一位：

    **6001 元/生/年**（出处：《…》第二条）        ← 被改
    - 《…》第二条：…奖励标准为**每生每年6000元**。 ← 没改

原判据只要在绑定片段里**找到** 6000 就通过 —— 第二行替它兜住了。
实测 `amount_off_by_one` 只有 2/10。

# 新判据

该主体下抽到的**金额集合必须恰好是 {期望值}**。
  · 多出别的金额 → **自相矛盾**（同一个答案里两处金额不一致）→ FAIL
  · 少了期望金额 → 不符 → FAIL

这条同时覆盖三类变形：
  · `amount_off_by_one`        6000 → 6001（另一处还是 6000 → 矛盾）
  · `amount_wrong_corpus_value` 6000 → 5000（两处都错 → 不符）
  · 主体张冠李戴              励志奖学金写成国家奖学金的 10000 → 矛盾

# 为什么不因此误伤

真实答案里同一主体的金额**本来就只有一个**（金额是制度规定的常量）。
表格式罗列时各制度金额分属**不同主体**，`_bind` 已把它们分开 ——
所以"集合恰好等于期望"对真实答案是成立的。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("        if matched:")
end = text.index('    return _roll(bad, unverifiable), ev',
                 text.index("def _verdict_amount("))
new = '''        #: ⚠ **集合判据**：该主体下的金额必须**恰好**是期望值。
        #:   只判"找到了期望金额"会被同一答案里的**另一处**兜住 ——
        #:   `amount_off_by_one` 变形只改首行，第二行「每生每年6000元」
        #:   没改，于是照样通过（实测只有 2/10）。
        #:   多出别的金额 = 答案**自相矛盾**，也是错的。
        others = sorted({f"{_fmt(n)}{u}" for n, u, _s in found
                         if abs(n - want_v) > 1e-9})
        if matched and not others:
            ev.append({
                "subject": f.subject, "predicate": "amount",
                "expected": f"{_fmt(want_v)}{f.unit or ''}",
                "actual": actual[0],
                "source": matched[0][2][:160],
                "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                                 "主体绑定后取**金额集合**并与期望比对",
                "reason": f"主体「{f.subject or '全文'}」下的金额集合恰好 "
                          f"= {{{_fmt(want_v)}{f.unit or ''}}}",
                "verdict": "PASS"})
            continue
        if matched and others:
            bad += 1
            ev.append({
                "subject": f.subject, "predicate": "amount",
                "expected": f"{_fmt(want_v)}{f.unit or ''}",
                "actual": "、".join(actual),
                "source": next((s for n, _u, s in found
                                if abs(n - want_v) > 1e-9), "")[:160],
                "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                                 "主体绑定后取**金额集合**并与期望比对",
                "reason": f"同一答案里该主体的金额**自相矛盾**："
                          f"既有 {actual[0]} 又有 {'、'.join(others)}"
                          f"（期望 {_fmt(want_v)}{f.unit or ''}）",
                "verdict": "FAIL"})
            continue
        bad += 1
        ev.append({
            "subject": f.subject, "predicate": "amount",
            "expected": f"{_fmt(want_v)}{f.unit or ''}",
            "actual": "、".join(actual) or "无",
            "source": found[0][2][:160],
            "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                             "主体绑定后取**金额集合**并与期望比对",
            "reason": f"主体「{f.subject or '全文'}」下实际说的是 "
                      f"{'、'.join(actual)}，与期望 "
                      f"{_fmt(want_v)}{f.unit or ''} 不符",
            "verdict": "FAIL"})
'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("已改为金额集合判据")
