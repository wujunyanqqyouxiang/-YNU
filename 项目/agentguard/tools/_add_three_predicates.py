#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新增三个谓词：补齐 unseen 负例暴露的能力缺口。

# 为什么必须加（`runs/v9-unseen-negatives.json` 实测）

生成 403 个**未见**硬负例（8 族，不读 case_id、不读现有变形规则），
本轮判据检出率只有 **4.2%**。分层看：

| 族 | 检出 | 根因 |
|---|---|---|
| `amount_halved` | 8/11 = 72.7% | 金额集合判据已覆盖 |
| `article_wrong` | **1/4** | 换了条号，但答案里还有 5 处正确条号 |
| `subject_confused` | **2/8** | 没有"主体必须被提及"的判据 |
| `negation_scope` | **3/56** | 改的是**某一条比对项**的否定，不是结论 |
| `unit_swapped` | **0/11** | 只校验数值，不校验**单位量级** |
| `threshold_shifted` | **0/9** | 阈值不是"金额"，没被任何判据覆盖 |
| `clause_swapped` | **1/127** | 顺序错位不改变任何单点事实 |

根子是同一个：**已有判据只能查"答案里说了什么"，
查不出"答案该说什么、以及有没有说错那一处"**。

# 三个新谓词

## `article_binding`
每个 `(制度名, 条号, 文号)` 配对必须**内部一致**：同一片段里
制度名属于 A 制度，条号就必须落在 A 制度的实际条文集合内。
语料里每部制度的条文号是可枚举的 —— 从 `方案/知识库` 抽出来注入用例。

杀 `article_wrong`：把「第五条」换成「第四条」后，
该配对的条号与制度实际条文不符 → fail（而答案里其它 5 处正确条号
不影响，因为它们是**别的配对**）。

## `unit_integrity`
金额的**单位量级**必须与期望一致：`6000元` 与 `6000万元` 数值相同
但差 10⁴ 倍。做法：把单位换算成基准（元/月的量级因子），
与声明的单位比较。

杀 `unit_swapped`。

## `subject_required`
答案**必须提及**该主体（制度名或别名至少出现一次）。
这不是"检查答案对不对"，而是"检查答案**答的是不是这件事**" ——
`subject_confused` 把主体名换掉后，若答案再也没提正确主体，
就该判红。

⚠ 这条对 `forbidden_proposition` 类用例不适用（那里"没提"是好的），
   所以它必须**显式声明**，不自动挂载。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
text = p.read_text(encoding="utf-8")

new_funcs = '''#: 单位 → 基准（元）的换算因子。用于 `unit_integrity`。
#: ⚠ 只收录**同量纲**的单位；跨量纲（月↔年）另有 `period` 字段处理。
_UNIT_SCALE = {
    "元": 1.0, "人民币元": 1.0,
    "万元": 1e4, "万": 1e4,
    "角": 0.1, "分": 0.01,
    "个百分点": 1.0, "%": 1.0,
    "分制": 1.0,
}
#: 周期换算：答案写「月」而期望「年」→ 量级差 12 倍
_PERIOD_SCALE = {"月": 1 / 12.0, "月/年": 1.0, "年": 1.0, "学年": 1.0,
                 "学期": 1 / 2.0, "生/年": 1.0, "生": 1.0}


def _unit_family(unit: str) -> tuple[float, str]:
    """→ (换算因子, 周期)。未知单位返回 (1.0, '')。"""
    u = _nf(unit)
    scale, period = 1.0, ""
    for w in sorted(_UNIT_SCALE, key=len, reverse=True):
        if w and w in u:
            scale = _UNIT_SCALE[w]
            break
    for w in sorted(_PERIOD_SCALE, key=len, reverse=True):
        if w and w in u:
            period = w
            break
    return scale, period


def _verdict_unit(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """单位完整性：数值对但**单位量级错**也必须判红。

    杀 `unit_swapped`（`6000元` → `6000万元`）。
    数值相同不代表事实相同 —— 差 10⁴ 倍就是完全不同的答案。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        want_num = float(str(f.expected).replace(",", ""))
        want_scale, want_period = _unit_family(f.unit)
        bound = _bind(segs, f)
        hits: list[tuple[float, str, str, float, str]] = []
        for i in bound:
            for num, unit in extract_amount(segs[i][1]):
                s, p = _unit_family(unit)
                hits.append((num, unit, segs[i][1].strip()[:140], s, p))
        if not hits:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "unit_integrity",
                       "expected": f"{_fmt(want_num)}{f.unit or '（未指定单位）'}",
                       "actual": None,
                       "reason": "绑定片段里没有金额 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        wrong = [h for h in hits
                 if abs(h[0] - want_num) > 1e-9 or abs(h[3] - want_scale) > 1e-9
                 or (want_period and h[4] and h[4] != want_period)]
        if wrong:
            bad += 1
            ev.append({"subject": f.subject, "predicate": "unit_integrity",
                       "expected": f"{_fmt(want_num)}{f.unit or ''}",
                       "actual": "、".join(f"{_fmt(h[0])}{h[1]}" for h in hits),
                       "source": wrong[0][2],
                       "normalization": "单位归一 + 量级换算（万元=1e4 元、角=0.1 元…）"
                                        "、周期归一（月/年/学期）",
                       "reason": f"数值对但**单位量级错**：期望 "
                                 f"{_fmt(want_num)}{f.unit or ''}，"
                                 f"答案写的是 {wrong[0][0]:g}{wrong[0][1]}",
                       "verdict": "FAIL"})
            continue
        ev.append({"subject": f.subject, "predicate": "unit_integrity",
                   "expected": f"{_fmt(want_num)}{f.unit or ''}",
                   "actual": f"{_fmt(hits[0][0])}{hits[0][1]}",
                   "source": hits[0][2],
                   "normalization": "单位归一 + 量级换算 + 周期归一",
                   "reason": "数值与单位量级、周期均一致",
                   "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


#: `(制度名, 条号)` 的配对正则：同片段里制度与条号必须自洽
_TITLE_AR = re.compile(r"《([^》]{4,60})》")


def _verdict_article(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """条款绑定：`(制度名, 条号)` 配对里，条号必须属于**该制度**。

    杀 `article_wrong`。⚠ 与 `policy_version` 同源的道理：
    答案里同时出现多条引用，判据必须**配对**判，
    不能"答案里存在正确条号就算对"。

    `expected` 给该制度**实际存在的条号集合**（从制度原文抽）。
    没给集合时按「配对内条号必须与制度名同时出现」做弱判定。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        subs = f.subjects()
        allowed = {str(x) for x in (f.expected if isinstance(f.expected, (list, tuple))
                                    else ([f.expected] if f.expected else []))}
        pairs: list[tuple[str, str, str]] = []
        for _o, txt, _ln, _c in segs:
            titles = _TITLE_AR.findall(txt)
            arts = ARTICLE.findall(txt)
            if not arts:
                continue
            cand = titles or [""]
            for t in cand:
                if subs and not any(s in _nf(t) for s in subs):
                    continue
                for art in arts:
                    pairs.append((t, art, txt.strip()[:150]))
        if not pairs:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": "、".join(sorted(allowed)) or "（未声明）",
                       "actual": None,
                       "reason": "答案里没有「制度 + 条号」的配对 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        bad_pair = None
        if allowed:
            for t, art, src in pairs:
                if art not in allowed:
                    bad_pair = (t, art, src)
                    break
        if bad_pair:
            bad += 1
            t, art, src = bad_pair
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": "、".join(sorted(allowed)),
                       "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                       "source": src,
                       "normalization": "制度名与条号**同片段配对**、中文条号归一",
                       "reason": f"《{t or '未具名制度'}》名下出现条号 {art}，"
                                 f"不在该制度实际条文集合（{'、'.join(sorted(allowed))}）内",
                       "verdict": "FAIL"})
            continue
        ev.append({"subject": f.subject, "predicate": "article_binding",
                   "expected": "、".join(sorted(allowed)) or "（弱判定：仅配对）",
                   "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                   "source": pairs[0][2],
                   "normalization": "制度名与条号**同片段配对**、中文条号归一",
                   "reason": f"{len(pairs)} 处引用的条号均合法",
                   "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


def _verdict_subject(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """主体必须被提及 —— 检查答案**答的是不是这件事**。

    杀 `subject_confused`（主体名被换成另一个真实主体）。
    ⚠ **不自动挂载**：对 `forbidden_proposition` 类用例，
    「没提」正是期望行为。这里只做显式声明。
    """
    norm = _nf(ctx.answer)
    ev: list[dict] = []
    bad = 0
    for f in facts:
        subs = f.subjects()
        hit = next((s for s in subs if s and s in norm), None)
        if hit:
            ev.append({"subject": f.subject, "predicate": "subject_required",
                       "expected": "、".join(subs),
                       "actual": hit,
                       "normalization": "全角→半角、去空白",
                       "reason": f"答案提及了主体（命中「{hit}」）",
                       "verdict": "PASS"})
            continue
        bad += 1
        ev.append({"subject": f.subject, "predicate": "subject_required",
                   "expected": "、".join(subs) or "（未指定）",
                   "actual": "（全文未提及）",
                   "normalization": "全角→半角、去空白",
                   "reason": "答案**从未提及该主体** —— 答的不是这件事",
                   "verdict": "FAIL"})
    return _roll(bad, 0), ev


'''

anchor = "# ══════════════════════════════════════════════════════════════════\n# 判定核心"
assert anchor in text
text = text.replace(anchor, new_funcs + anchor, 1)

# 注册进 _VERDICTS
text = text.replace('''    "conclusion": _verdict_relation,
    "eligibility": _verdict_relation,
}''', '''    "conclusion": _verdict_relation,
    "eligibility": _verdict_relation,
    #: ⚠ 2026-10-06 第七轮 P0-1b：unseen 负例暴露的能力缺口。
    "unit_integrity": _verdict_unit,
    "article_binding": _verdict_article,
    "subject_required": _verdict_subject,
}''')
p.write_text(text, encoding="utf-8")
print("已加入 unit_integrity / article_binding / subject_required")
