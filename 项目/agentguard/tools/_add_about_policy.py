#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`condition` 判据支持 `about`（命题主体）维度。

# `about=policy`（条款语义，默认）

答案**引用条款原文**即可，不要求该命题**对该生成立**。判据只看
**引述句自身**的极性：

    ❌ 不满足｜《…》第五条 要求**无**课程重修记录，该生有重修记录

引述部分「要求**无**课程重修记录」与命题极性一致 → pass。
后半句「该生有重修记录」是**对该生的判定**，归 `about=student` 管。

实现上：极性扫描窗口**不许跨过引述分隔符**（`：」「，」后面接主体代词
就该停），并且只取**第一次**命中 —— 条款引述通常在最前面。

# `about=student`

命题是对该生的断言，必须有值。判据除了极性，还要看答案给出的
判定标记（✅ 满足 / ❌ 不满足 / ⚠️ 无法确认）。

# 为什么 `policy` 仍能杀 `condition_wrong`

变形把「要求**无**课程重修记录」改成「要求**有**课程重修记录」——
引述句自身的极性反转了，`policy` 语义照样判红。
放宽的只是"是否针对该生成立"，不是"写反了也不报"。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

# ① 在 _verdict_condition 之前插入 _cited_polarity
anchor = "def _verdict_condition("
helper = '''#: 引述句与「对该生判定」的分界。真实答案的形态：
#:     ❌ 不满足｜《…》第五条 要求无课程重修记录，该生有重修记录
#: 冒号/竖线之后是引述，其后接主体代词（该生 / 你 / 学生）即转入判定。
_CITE_SPLIT = re.compile(r"[：:｜|]")
_STUDENT_RE = re.compile(r"(该生|该同学|你|学生本人|此人)")


def _cited_polarity(seg: str, needle: str, prop_pol: int) -> int | None:
    """取**引述部分**的极性；不在引述里则返回 ``None``。

    规则：从片段开头切到第一个引述分隔符（`:：|｜`）为止，
    只在这段里找 `needle` 并取其邻域极性。
    找不到 → ``None``（交给 `about=student` 那一路判）。
    """
    head = _CITE_SPLIT.split(seg, 1)[0]
    if not head:
        #: 没有引述分隔符 —— 整段都算引述（例如纯条款引用行）
        head = seg
    nt = _nf(head)
    j = nt.find(needle)
    if j < 0:
        return None
    lo, hi = max(0, j - 8), j + len(needle) + 8
    pol = _polarity(nt[lo:hi])
    return pol if pol != 0 else (prop_pol or 1)


def _verdict_condition('''
assert anchor in text
text = text.replace(anchor, helper, 1)

# ② 在扫描循环里按 about 分派
old = '''        for nd in needles:
            if not nd:
                continue
            _scan(nd, "整骨架" if nd == needles[0] else "降级")
            if found:
                used = nd
                break
        needle = used or (needles[0] if needles else "")
        found_pos, found_neg = 1 in found, -1 in found'''
new = '''        #: ⚠ `about=policy` 时先走**引述极性**这一路：
        #:   只看条款引述部分的极性，不管答案随后对该生怎么判。
        if f.about == "policy":
            for nd in needles:
                if not nd:
                    continue
                for i in bound:
                    pol = _cited_polarity(segs[i][1], nd, prop_pol)
                    if pol:
                        found.setdefault(
                            pol, f"{segs[i][1].strip()[:140]}〔引述〕")
                if found:
                    used = nd
                    break
        if not found:
            for nd in needles:
                if not nd:
                    continue
                _scan(nd, "整骨架" if nd == needles[0] else "降级")
                if found:
                    used = nd
                    break
        needle = used or (needles[0] if needles else "")
        found_pos, found_neg = 1 in found, -1 in found'''
assert old in text
text = text.replace(old, new)
p.write_text(text, encoding="utf-8")
print("ok")
