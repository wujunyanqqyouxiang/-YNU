#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `_verdict_article` 改成「条号 → 内容指纹」绑定判定。"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

start = text.index("def _verdict_article(")
end = text.index("def _verdict_subject(")

new = '''def _verdict_article(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """条款绑定：**条号与内容必须一致**（不是"条号存在"）。

    杀 `article_wrong`。⚠ 第一版是"条号是否在该制度的条文集合内" ——
    实测每部制度都写满了条号（[1..22] / [1..26]），
    **任何条号都合法**，判据形同虚设。形同虚设比没有判据更坏：
    它会让人以为引用正确性已经被检查过了。

    # 内容绑定

    制度原文中条号与内容**一一对应**：

        第五条 ** 申请国家励志奖学金的学生，应当同时具备下列条件：
        第六条 ** 研究生不适用本办法。

    所以 `expected` 给的是 `{条号: [指纹词…]}`（从**制度原文**抽）。
    判定：对答案里每个 `(制度, 条号)` 配对，取其**紧邻内容**，
    必须命中该条号的**至少一个**指纹词；命中不到 → 张冠李戴 → fail。

    ⚠ 只检查**命中指纹的配对**：`expected` 里没列出的条号
    （没有指纹、查不了）一律跳过并计入 `skipped`，
    不当 pass 也不当 fail —— 在 evidence 里如实列出。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        subs = f.subjects()
        raw = f.expected if isinstance(f.expected, dict) else {}
        pairs: list[tuple[str, str, str]] = []
        for _o, txt, _ln, _c in segs:
            titles = _TITLE_AR.findall(txt)
            for art in set(ARTICLE.findall(txt)):
                norm_art = f"第{art}条"
                cand = titles or [""]
                for t in cand:
                    if subs and not any(x in _nf(t) for x in subs):
                        continue
                    pairs.append((t, norm_art, txt))
        #: 没有《制度名》的裸条号（如「第五条：…要求…」）也算，但要靠
        #: 本片段之前最近一次出现的主体兜住 —— 这里只收带制度名的，
        #: 避免把别的制度的条号算进来。
        if not pairs:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"（{len(raw)} 条内容指纹）",
                       "actual": None,
                       "reason": "答案里没有「制度名 + 条号」的配对 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue

        checked = 0
        mismatched: list[tuple[str, str, str]] = []
        for t, art, txt in pairs:
            fps = raw.get(art)
            if not fps:
                continue
            checked += 1
            body = _nf(txt)
            if not any(_nf(fp) in body for fp in fps):
                mismatched.append((t, art, txt))

        if not checked:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"（{len(raw)} 条内容指纹）",
                       "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                       "reason": f"答案引用的条号"
                                 f"（{'、'.join(sorted({a for _t, a, _s in pairs}))}）"
                                 f"在断言里**没有对应指纹**，无法判内容一致性"
                                 f" → 不可判定（如实记账，不当通过）",
                       "verdict": "UNVERIFIABLE"})
            continue
        if mismatched:
            bad += 1
            t, art, txt = mismatched[0]
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"第{art}条 应含 "
                                   f"{'、'.join(raw.get(art, []))}",
                       "actual": txt[:150],
                       "source": txt[:150],
                       "normalization": "制度名与条号**同片段配对**、"
                                        "条号内容指纹匹配（指纹取自制度原文）",
                       "reason": f"《{t or '未具名制度'}》名下引用了 {art}，"
                                 f"但该处内容与 {art} 的原文要点"
                                 f"（{'、'.join(raw.get(art, []))}）**都不符**"
                                 f" —— 引用张冠李戴",
                       "verdict": "FAIL"})
            continue
        ev.append({"subject": f.subject, "predicate": "article_binding",
                   "expected": f"{checked} 条指纹全部命中",
                   "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                   "source": pairs[0][2][:150],
                   "normalization": "制度名与条号**同片段配对**、"
                                    "条号内容指纹匹配（指纹取自制度原文）",
                   "reason": f"{checked} 处引用的条号与该条原文要点一致",
                   "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


'''
p.write_text(text[:start] + new + text[end:], encoding="utf-8")
print("已改为内容绑定")
