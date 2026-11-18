#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修 `_cited_polarity`：跳过答案段首的**判定标记**。

# 问题（实测）

真实答案的逐条比对行长这样：

    ❌ 不满足｜《…》第五条 要求经学校认定为家庭经济困难学生，
              该生尚未取得困难认定 —— 前置条件不满足
    ✅ 满足｜《…》第七条 的排除情形「本学年已获得国家奖学金」未命中该生

`_CITE_SPLIT` 是 `[：:｜|]`，于是第一版在开头 `｜` 就切开，
引述段只剩 `❌ 不满足` 三个字 —— 命题根本不在里面，
`_cited_polarity` 返回 `None`，落回通用扫描，
而通用扫描的 ±8 字符窗口跨过了引述边界，把
「该生**尚未取得**困难认定」的否定极性吃进来 → 假红 9 条。

# 修法

1. 先把段首的**判定标记**切掉（`✅ 满足` / `❌ 不满足` / `⚠️ 无法确认` …）；
2. 再取**下一段**作为引述部分（在 `｜` 或 `：` 之后）；
3. 极性窗口**限制在引述段内**，不许越界。

为什么必须区分「标记段」和「引述段」：标记是**答案对该生的判定**，
引述是**制度条款原文**，两者的极性意义完全不同 ——
混在一起读，就会把「该生尚未认定」当成「制度要求不是困难学生」。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("_CITE_SPLIT = re.compile")
end = text.index("def _verdict_condition(")
new = '''#: 逐条比对行的形态：`✅ 满足｜《…》第五条 要求…`。
#:   第一段是**答案对该生的判定**，第二段才是**制度条款引述**。
#:   两段极性意义完全不同 —— 混读会把「该生尚未认定困难」
#:   误读成「制度不要求困难认定」。实测这样会假红 9 条。
_VERDICT_MARK = re.compile(
    r"^[\\s\\uFE0F✅❌⚠❗ℹ️→\\-•*]*"
    r"(?:✅\\s*满足|❌\\s*不满足|⚠️?\\s*无法确认|无法确认|"
    r"✅\\s*符合|❌\\s*不符合|\\s*)+")
_CITE_SPLIT = re.compile(r"[：:｜|]")

#: 段内的分句符：引述与「对该生判定」的分界
_CLAUSE = re.compile(r"[，,；;]")


def _cited_polarity(seg: str, needle: str, prop_pol: int) -> int | None:
    """取**引述部分**的极性；不在引述里返回 ``None``。

    步骤：
      1. 剥掉段首的判定标记（`❌ 不满足｜…` → `…`）；
      2. 在剩下的第一个 `｜`/`：` 处切开，取**后一段**为引述；
      3. 引述段内再按 `，；` 切，只在**命题所在的那一子句**里取极性，
         窗口不许越出该子句 —— 这样「要求经学校认定为家庭经济困难学生」
         不会被后面的「该生尚未取得困难认定」的否定极性污染。
    """
    body = _VERDICT_MARK.sub("", seg, count=1).strip()
    parts = _CITE_SPLIT.split(body, 1)
    head = parts[1] if len(parts) > 1 else body
    nd = _nf(needle)
    for clause in _CLAUSE.split(head):
        nt = _nf(clause)
        j = nt.find(nd)
        if j < 0:
            continue
        #: ⚠ 窗口**限制在本子句内**：这是本函数存在的全部理由。
        lo, hi = max(0, j - 8), min(len(nt), j + len(nd) + 8)
        pol = _polarity(nt[lo:hi])
        return pol if pol != 0 else (prop_pol or 1)
    return None


'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("ok")
