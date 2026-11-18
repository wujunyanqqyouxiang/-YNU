#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `_bind` 的同行规则简化为「非表格行整行绑定，表格行取右侧」。

背景：真实答案的引用行会被「；」「。」切成一串片段，列号全是 C0。
原来的「同行右侧（cols[j] > cols[i]）」条件在这些行上永不成立，
于是条件片段被排除在主体上下文外 → 条件判据全部「不可判定」。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
text = "".join(lines)

start = text.index("    for i in direct:")
end = text.index("    #: 上下文延续")

new = '''    for i in direct:
        # 非表格行（cols[i] == 0）：整行都算绑定。
        #   真实答案的引用行被「；」「。」切成一串片段，列号全是 C0；
        #   原来的「同行右侧（cols[j] > cols[i]）」在这些行上永不成立，
        #   于是「（五）评定学年内**无课程重修记录**」这类条件片段
        #   被排除在主体上下文之外 → 条件判据全部「不可判定」。
        # 表格行（cols[i] > 0）：真正的「左主右值」，只取右侧单元格。
        if cols[i] == 0:
            same_line = [j for j in range(len(segs)) if lines_[j] == lines_[i]]
        else:
            same_line = [j for j in range(len(segs))
                         if lines_[j] == lines_[i] and cols[j] > cols[i]]
        out.update(same_line)
        for j in range(i + 1, min(i + 1 + fact.window, len(segs))):
            if lines_[j] == lines_[i]:
                out.add(j)

'''
# 变量名：函数体里原本用 lines / cols 作为字典，循环变量也叫 i。
# 这里改用 lines_/cols_ 取行列表，循环变量仍叫 i，避免与字典混淆。
out = text[:start] + new + text[end:]
out = out.replace("    lines = {i: segs[i][2] for i in range(len(segs))}\n"
                  "    cols = {i: segs[i][3] for i in range(len(segs))}",
                  "    lines_ = {i: segs[i][2] for i in range(len(segs))}\n"
                  "    cols_ = {i: segs[i][3] for i in range(len(segs))}")
out = out.replace("    norm = [_nf(t) for _, t, _, _ in segs]",
                  "    norm = [_nf(t) for _, t, _, _ in segs]")
# 剩余引用统一改
for a, b in (("if lines[j] != lines[i]:", "if lines_[j] != lines_[i]:"),
             ("tail_line = lines[direct[-1]]", "tail_line = lines_[direct[-1]]"),
             ("stop_line = next((lines[j] for j in range(direct[-1] + 1, len(segs))",
              "stop_line = next((lines_[j] for j in range(direct[-1] + 1, len(segs))"),
             ("        if lines[j] < tail_line:", "        if lines_[j] < tail_line:"),
             ("        if stop_line is not None and lines[j] >= stop_line:",
              "        if stop_line is not None and lines_[j] >= stop_line:"),
             ("    direct = [i for i, nt in enumerate(norm) if any(s in nt for s in subs)]",
              "    direct = [i for i, nt in enumerate(norm) if any(s in nt for s in subs)]")):
    out = out.replace(a, b)
p.write_text(out, encoding="utf-8")
print("ok")
