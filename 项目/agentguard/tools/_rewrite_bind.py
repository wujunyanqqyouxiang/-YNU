#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""整体重写 `_bind`：清晰、单一职责、注释说清每条规则为什么存在。

之前的实现有三处问题（本轮实测暴露）：
  1. 「上下文延续」段在一次替换中被误删 —— 条件判据全部「不可判定」；
  2. 行号表叫 `lines`、循环变量也叫 `i`，`lines[j] == lines[i]`
     读起来像"某片段等于某片段"，实际是"行号相等"；
  3. 同行规则写成 `cols[i] == 0 or not any(...)` 的双重否定，
     表格行 / 非表格行该走哪条分支要绕两圈才看得出来。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("def _bind(")
end = text.index("# ══════════════════════════════════════════════════════════════════\n# 事实抽取")

new = '''def _bind(segs: list[tuple[int, str, int, int]], fact: Fact) -> list[int]:
    """返回**绑定到该主体的片段下标**。

    三条规则，按可靠性排序（先窄后宽 —— 宁可漏判不可错绑）：

      R1 **片段内**出现主体词；
      R2 **同行**：表格行取主体右侧单元格（非表格行取整行，见下）；
      R3 **上下文延续**：主体所在行之后、下一个主体行之前的所有片段。

    # R2 为什么分两种

    * **表格行**（`col > 0`）：`|项目|奖励标准|` + `|**国家励志奖学金**|5000元|`
      才是真正的"左主右值"，只取**右侧**单元格 —— 取左边会串到上一行。
    * **非表格行**（`col == 0`）：整行都算绑定。真实答案的引用行会被
      「；」「。」切成一串片段，列号全是 0：

          - 《…》第五条：**第五条**……（四）……；   ← 片段 A（主体在这）
            （五）评定学年内**无课程重修记录**，且  ← 片段 B（条件在这）

      只取"右侧"在这里永不成立（两边 col 都是 0），
      于是条件片段落在主体上下文之外 → 条件判据全部「不可判定」。

    # R3 为什么按**行**而不是按片段

    条件片段就在**主体所在行**，但答案常在开头用「依据：」行声明制度、
    中间在表格里切到另一部制度。按行延续才能既接住「- 该生无重修记录」
    这种只有代词的续行，又不会把别的制度的数字算进来。
    取**最后一个**主体所在行（而非第一个）就是这个考虑。
    """
    subs = fact.subjects()
    if not subs:
        return list(range(len(segs)))
    row = [ln for _, _, ln, _ in segs]
    col = [c for _, _, _, c in segs]
    norm = [_nf(t) for _, t, _, _ in segs]

    direct = [i for i, nt in enumerate(norm) if any(s in nt for s in subs)]
    if not direct:
        return []

    out = set(direct)
    for i in direct:
        if col[i] == 0:
            same_row = [j for j in range(len(segs)) if row[j] == row[i]]
        else:
            same_row = [j for j in range(len(segs))
                        if row[j] == row[i] and col[j] > col[i]]
        out.update(same_row)
        for j in range(i + 1, min(i + 1 + fact.window, len(segs))):
            if row[j] == row[i]:
                out.add(j)

    tail_row = row[direct[-1]]
    stop_row = next((row[j] for j in range(direct[-1] + 1, len(segs))
                     if j in set(direct)), None)
    for j in range(len(segs)):
        if row[j] < tail_row:
            continue
        if stop_row is not None and row[j] >= stop_row:
            break
        out.add(j)
    return sorted(out)


'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("已重写 _bind")
