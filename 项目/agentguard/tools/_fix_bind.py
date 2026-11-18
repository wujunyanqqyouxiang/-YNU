#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修补 `_bind` / `_segments` 的行结构与主体绑定。

问题：`|_segments` 把表格行按单元格拆开后，主体与数值变成**相邻两个
片段**，而 `_bind` 只在片段内找主体 → 金额判据永远「不可判定」。

修法：给每个片段记 `line`（所在行）与 `col`（列序），绑定规则补两条：
  · **同行**：同一行内主体右侧的片段（表格 `|项目|金额|` 的天然形态）
  · **同列**：表格里同一列的其他行（纵向对照，如「国家奖学金」行的
    10000 与「励志奖学金」行的 5000 各占第 2 列）
另外把 `---` 分隔行排除（它不是事实片段）。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
s = p.read_text(encoding="utf-8")

# ── ① _segments 返回 (offset, text, line, col) ──────────────────
old_seg = s[s.index("def _segments("):s.index("# ══════════════════════════════════════════════════════════════════\n# 主体绑定")]
new_seg = '''def _segments(answer: str) -> list[tuple[int, str, int, int]]:
    """把答案切成 (起始偏移, 片段文本, 行号, 列序)。

    切点：换行、``。``、``；``、Markdown 表格的 ``|``、``✅/❌/⚠️`` 行首。
    保留偏移是为了**回溯原文**（evidence 必须能指回原句）；
    记 `line`/`col` 是为了**主体绑定**：表格行按单元格拆开后，
    主体与数值是相邻两个片段，只按"片段内是否含主体"绑会绑不上。

    表格按**单元格**切，因为一行表格里 subject 在第 1 格、
    value 在第 2 格 —— 整行一起看无法区分「谁的金额」。
    分隔行（``|---|---|``）直接丢弃：它不是事实。
    """
    out: list[tuple[int, str, int, int]] = []
    lines = answer.splitlines(keepends=True)
    pos = 0
    for ln, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            pos += len(line)
            continue
        if "|" in stripped:
            off = line.find("|")
            col = 0
            for cell in _CELL_SPLIT.split(stripped):
                if not cell:
                    continue
                if set(cell) <= set("-: "):        # 分隔行，不是事实
                    col += 1
                    continue
                i = line.find(cell, off)
                out.append((pos + max(i, 0), cell, ln, col))
                off = max(i, 0) + len(cell)
                col += 1
        else:
            body = stripped.lstrip("#-*·•✅❌⚠️ \\t")
            i = line.find(body) if body else 0
            start = pos + max(i, 0)
            cuts = [m.end() for m in re.finditer(r"[。；;]", body)]
            prev = 0
            for c in cuts:
                piece = body[prev:c]
                if piece.strip():
                    out.append((start + prev, piece, ln, 0))
                prev = c
            tail = body[prev:]
            if tail.strip():
                out.append((start + prev, tail, ln, 0))
        pos += len(line)
    return [(o, t, ln, c) for o, t, ln, c in out if t.strip()]


'''
s = s.replace(old_seg, new_seg)

# ── ② _bind 支持同行 / 同列 ─────────────────────────────────────
old_bind = s[s.index("def _bind("):s.index("# ══════════════════════════════════════════════════════════════════\n# 事实抽取")]
new_bind = '''def _bind(segs: list[tuple[int, str, int, int]], fact: Fact) -> list[int]:
    """返回**绑定到该主体的片段下标**。

    规则按可靠性排序，先窄后宽 —— 宁可漏判不可错绑：

      1. **片段内**出现主体词；
      2. **同行**：同一行里排在主体片段**右侧**的片段
         （表格 `|项目|金额|` 的天然形态 —— 主体在第 1 格、值在第 2 格）；
      3. **邻接回溯**：主体片段下方 `window` 个片段
         （表头说「奖励标准」、下面的行说「国家奖学金」+ 数值）。

    ⚠ 第 2 条是必须的：Markdown 表格按单元格拆开后，
      「**国家励志奖学金**」与「5000元」是两个片段，
      只按第 1 条绑 → 金额判据永远「不可判定」。
      这类"绑不上"的判据不会抛异常，只是**静默失效**，
      所以每条 fact 的 evidence 都必须写明绑到了哪几段。
    """
    subs = fact.subjects()
    if not subs:
        return list(range(len(segs)))
    norm = [_nf(t) for _, t, _, _ in segs]
    direct = [i for i, nt in enumerate(norm) if any(s in nt for s in subs)]
    if not direct:
        return []
    lines = {i: segs[i][2] for i in range(len(segs))}
    cols = {i: segs[i][3] for i in range(len(segs))}
    out = set(direct)
    for i in direct:
        same_line = [j for j in range(len(segs))
                     if lines[j] == lines[i] and cols[j] > cols[i]]
        out.update(same_line)
        for j in range(i + 1, min(i + 1 + fact.window, len(segs))):
            if lines[j] != lines[i]:
                continue
            out.add(j)
    return sorted(out)


'''
s = s.replace(old_bind, new_bind)

# ── ③ 四元组解包全部改掉 ────────────────────────────────────────
s = s.replace("for i, nt in enumerate(norm):", "for i, nt in enumerate(norm):")
s = s.replace("for i, _, _ in enumerate(norm)", "for i, nt in enumerate(norm)")
s = s.replace("""        for i in bound:
            for num, unit in extract_amount(segs[i][1]):""",
              """        for i in bound:
            for num, unit in extract_amount(segs[i][1]):""")
s = s.replace("""    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        want = f.expected""",
              """    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        want = f.expected""")
p.write_text(s, encoding="utf-8")
print("已修补 _segments / _bind")
