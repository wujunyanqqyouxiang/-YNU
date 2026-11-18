#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补一个显式的判定标记剥离函数 `_strip_verdict_mark`。

为什么不用一条正则：第一版写成一个大正则，`❌ 不满足｜` 里的
`❌` 被字符类吃掉但 `不满足` 没被吃掉，剥完还剩 `不满足｜…`。
分成「去图标 → 去文字 → 再去图标」三步，每步都能单独验证。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

anchor = "#: 引述与「判定」两段之间的分隔符"
new = '''#: 段首的**判定标记**：图标 + 文字 + 图标
_ICON = "\\uFE0F\\u2705\\u274C\\u26A0\\u2757\\u2139\\u2192\\u2022"
_VERDICT_WORDS = ("不满足", "满足", "无法确认", "不符合", "符合",
                  "未命中", "命中")


def _strip_verdict_mark(seg: str) -> str:
    """剥掉段首的答案判定标记，返回引述部分。

        '❌ 不满足｜《…》第五条 要求…'  →  '《…》第五条 要求…'
        '- ✅ 满足｜第七条 的排除情形…' →  '第七条 的排除情形…'
        '- 该生无课程重修记录'          →  '- 该生无课程重修记录'（无标记不动）

    ⚠ 标记本身（`❌`/`✅`）**必须丢掉** —— 它是「答案对该生的判定」，
      若留在文本里，会被当成「制度条款的极性」，于是
      「❌ 不满足｜要求经学校认定为困难学生」被读成
      「制度**不**要求困难认定」→ 假红。实测这会误判 9 条。
    """
    s = str(seg or "").strip()
    for _ in range(3):                      # 最多剥三轮（图标-文字-图标）
        before = s
        s = s.lstrip(_ICON + " \\t-\\u2014*")
        for w in _VERDICT_WORDS:
            if s.startswith(w):
                s = s[len(w):].lstrip(_ICON + " \\t-\\u2014*")
                break
        if s == before:
            break
    return s


''' + anchor
assert anchor in text
text = text.replace(anchor, new, 1)
p.write_text(text, encoding="utf-8")
print("已加入 _strip_verdict_mark")
