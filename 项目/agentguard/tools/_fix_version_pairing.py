#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修 `policy_version`：文号必须与**同一片段里的制度名**配对。

# 问题（本轮实测）

`TC-RAG-001` 的真实答案：

    - 《…本科生国家励志奖学金评定实施办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
    - 《…本科学生奖学金评定实施办法》第十三条（chunk_id: 校学〔2020〕3号#第十三条）
    - 《…本科学生奖学金评定实施办法》第十一条（chunk_id: 校学〔2020〕3号#第十一条）
    - 《…本科学生奖学金评定实施办法》第六条（chunk_id: 校学〔2020〕3号#第六条）

每条引用行**自带制度名 + 自己的 chunk_id**，是一一对应的。
而 `_bind` 的 R3「上下文延续」把主体之后的所有行都算进上下文，
于是另外三部制度的文号全被算成「主体说的版本」→ 误判 fail。

# 正确语义

**文号必须和制度名在同一片段里配对。** 「这部办法的文号是什么」
问的是"这个片段里的制度名和这个片段里的文号是不是一致"，
不是"这段上下文里出现过哪些文号"。

于是：
  · 先按**片段**逐个解析出 (制度名, 文号) 对；
  · 只取制度名**命中主体**的那些对；
  · 命中的文号必须都在期望集合内。

这样 `校学〔2020〕3号` 归属《本科学生奖学金评定实施办法》，
与「本科生国家励志奖学金评定实施办法」无关 —— 不再误判。
而 `version_swapped`（把励志办法的文号换成校学〔2020〕3号）
仍会被抓到：**同一片段里制度名是励志办法、文号却是校学〔2020〕3号**
→ 期望集合不含它 → fail。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("def _verdict_docno(")
end = text.index("def _strip_polarity(")

new = '''#: 制度名 → 文号 的配对用分隔符。真实答案里制度名与 chunk_id 之间是
#: `《…办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）`，
#: 中间隔着条号与括号，所以**按片段整体解析**，不预设紧邻。
_TITLE = re.compile(r"《([^》]{4,60})》")


def _verdict_docno(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """版本事实：**制度名与文号在同一片段内配对**。

    杀 `version_swapped`（第六轮实测 1/72）。

    # 为什么必须配对而不能"上下文里出现过哪些文号"

    真实答案的引用列表是一一对应的：

        - 《…国家励志奖学金评定实施办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
        - 《…本科学生奖学金评定实施办法》第十三条（chunk_id: 校学〔2020〕3号#第十三条）

    后者的 `校学〔2020〕3号` 归属**另一部制度**，出现在答案里是正确的。
    按"上下文里所有文号"判，就会把它算成「主体说的版本」→ 假红。
    第一版就是这么写的，实测把 `TC-RAG-001` / `TC-RAG-002` 都判成了 fail。

    # 判据

      1. 逐片段解析出 `(制度名, [文号])`；
      2. 只取制度名**命中主体**的片段（主体为空则全取）；
      3. 这些片段里的文号必须**全部**落在期望集合内。

    `!` 前缀的文号表示**显式禁止**；此时只查禁止项。

    注意 `version_swapped` 变形仍然被抓得住：它把励志办法那一行的
    chunk_id 换成 `校学〔2020〕3号`，而**制度名仍是励志办法** ——
    配对后落在期望集合外 → fail。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        raw = f.expected if isinstance(f.expected, (list, tuple)) else [f.expected]
        forbid = {_nf(str(x)[1:]) for x in raw if str(x).startswith("!")}
        allow = {_nf(str(x)) for x in raw if not str(x).startswith("!")}
        subs = f.subjects()

        pairs: list[tuple[str, str, str]] = []   # (制度名, 文号, 原文)
        for _o, text_i, _ln, _c in segs:
            titles = _TITLE.findall(text_i) or [""]
            docnos = extract_docno(text_i)
            if not docnos:
                continue
            for dn in docnos:
                for ti in titles:
                    if subs and not any(s in _nf(ti) for s in subs):
                        continue
                    pairs.append((ti, dn, text_i.strip()[:160]))

        if not pairs:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "version",
                       "expected": "、".join(sorted(allow | forbid)) or "—",
                       "actual": None,
                       "reason": f"主体「{f.subject or '全文'}」下没有"
                                 f"「制度名 + 文号」的配对 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue

        seen = sorted({dn for _t, dn, _s in pairs})
        illegal = ([dn for dn in seen if _nf(dn) in forbid] if forbid
                   else [dn for dn in seen if _nf(dn) not in allow])
        if illegal:
            bad += 1
            bad_pair = next(p for p in pairs if p[1] == illegal[0])
            ev.append({
                "subject": f.subject, "predicate": "version",
                "expected": "、".join(sorted(allow | forbid)),
                "actual": "、".join(seen),
                "source": bad_pair[2],
                "normalization": "全角→半角、制度名与文号**同片段配对**、"
                                 "文号正则规范化（剥功能性前缀）",
                "reason": f"《{bad_pair[0]}》这一行用的文号是 {illegal[0]}，"
                          + (f"该文号被显式禁止（{sorted(forbid)}）" if forbid
                             else f"不在期望集合（{sorted(allow)}）内"),
                "verdict": "FAIL"})
            continue
        ev.append({
            "subject": f.subject, "predicate": "version",
            "expected": "、".join(sorted(allow | forbid)),
            "actual": "、".join(seen),
            "source": pairs[0][2],
            "normalization": "全角→半角、制度名与文号**同片段配对**、"
                             "文号正则规范化（剥功能性前缀）",
            "reason": f"主体名下 {len(pairs)} 处引用，文号（{'、'.join(seen)}）"
                      f"全部合法",
            "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("已重写 _verdict_docno")
