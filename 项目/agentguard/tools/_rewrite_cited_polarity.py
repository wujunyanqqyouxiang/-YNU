#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重写 `_cited_polarity`：剥判定标记 → 取引述段 → 命题子句内取极性。"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("def _cited_polarity(")
end = text.index("def _verdict_condition(")

new = '''def _cited_polarity(seg: str, needles: list[str], prop_pol: int) -> int | None:
    """取**引述部分**的极性；不在引述里返回 ``None``。

    三步，每步都必要：

      1. **剥掉段首的判定标记**（`❌ 不满足｜…` → `…`）。
         不剥的话 `_CITE_SPLIT` 会在标记后的 `｜` 处切开，
         引述段只剩 `❌ 不满足` 三个字 —— 命题根本不在里面。
         ⚠ 标记里的 `❌`/`✅` **本身也是极性信号**，必须先丢掉，
         否则它会把引述段的极性带偏（以为「不符合」说的是条款）。
      2. 在**下一个** `｜`/`：` 处切开，取**后一段**为引述。
      3. 引述段内再按 `，；` 切，只在**命题所在的那一子句**里取极性，
         窗口不许越出该子句 —— 这样「要求经学校认定为家庭经济困难学生」
         不会被后半句「该生尚未取得困难认定」的否定极性污染。

    `needles` 是**降级序列**（整骨架 → 核心词），逐级尝试、命中即返回。
    """
    body = _strip_verdict_mark(seg)
    parts = _CITE_SPLIT.split(body, 1)
    head = parts[1] if len(parts) > 1 else body
    for clause in _CLAUSE.split(head):
        nt = _nf(clause)
        if not nt:
            continue
        for nd_src in needles:
            nd = _nf(nd_src)
            if len(nd) < 2:
                continue
            j = nt.find(nd)
            if j < 0:
                continue
            lo = max(0, j - 8)
            hi = min(len(nt), j + len(nd) + 8)
            pol = _polarity(nt[lo:hi])
            return pol if pol != 0 else (prop_pol or 1)
    return None


'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("已重写 _cited_polarity")
