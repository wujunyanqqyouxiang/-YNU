#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 `FactSpec` 增加 `about`（命题的主体）维度，并重挂批量 gold fact。

# 问题（本轮实测暴露，11 条误判）

自动挂载把「制度里有哪些条件」当成了「答案必须肯定陈述这些条件」。
真实答案的形态是**引用条款原文 + 对该生另行判定**：

    ❌ 不满足｜《…》第五条 要求经学校认定为家庭经济困难学生，
                 **该生尚未取得困难认定** —— 前置条件不满足

这里「经学校认定为家庭经济困难学生」出现在**制度引述**里
（「要求…」），不是在对该生断言「他已被认定为困难学生」。
按前一种语义去判，必然假红 —— 11 条里 10 条是这个模式。

# 两种语义

| `about` | 含义 | 判定 |
|---|---|---|
| `policy`（默认） | 命题是**制度条款的内容**，答案引用它即可 | 骨架命中 + 极性与命题自身一致 → pass。**不要求**针对该生成立 |
| `student` | 命题是**对该生的断言**，必须有值 | 还要看答案给出的判定（✅满足 / ❌不满足 / ⚠️无法确认） |

⚠ `policy` 语义下**仍然能杀 `condition_wrong`**：
  变形把「要求**无**课程重修记录」改成「要求**有**课程重修记录」，
  极性反转照样被抓。所以放宽的只是"是否针对该生成立"，
  不是"条件写反了也不报"。

# 重挂策略

自动挂载时把所有 `condition` 类 fact 标成 `about: policy`
（那是语料抽取出来的，天然是条款语义）；
「对该生的断言」只在**用例明确要求断言该生状态**时才用 `student`，
那属于逐条手工声明 —— 不自动挂。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "campus_assistant"
KB = ROOT.parent / "方案" / "知识库"

POLICIES: dict[str, tuple[str, list[str]]] = {
    "励志": ("本科生国家励志奖学金评定实施办法", ["国家励志奖学金", "励志奖学金"]),
    "国家奖学金": ("本科学生奖学金评定实施办法", ["国家奖学金"]),
    "助学金": ("本科生国家助学金评定实施办法", ["国家助学金"]),
    "困难认定": ("家庭经济困难学生认定工作实施办法", ["家庭经济困难", "困难认定"]),
    "图书馆": ("图书馆管理办法", ["图书馆"]),
}

_AMT = re.compile(r"(\d{3,6})\s*元")
_DOCNO = re.compile(r"([一-龥]{2,8})〔(\d{4})〕(\d{1,4})号")
_COND = re.compile(r"(无课程重修记录|无不及格课程|已获得国家奖学金|"
                   r"经学校认定为家庭经济困难学生|达到\d+分及以上|"
                   r"在校学习期满一年)")


def scan_corpus() -> dict[str, dict]:
    facts: dict[str, dict] = {}
    for md in KB.rglob("*.md"):
        text = md.read_text(encoding="utf-8", errors="ignore")
        head = md.stem
        docnos = {f"{m.group(1)}〔{m.group(2)}〕{m.group(3)}号"
                  for m in _DOCNO.finditer(text)}
        for key, (full, aliases) in POLICIES.items():
            if key not in head and not any(a in head for a in aliases):
                continue
            amounts = [int(x) for x in _AMT.findall(text)]
            facts[key] = {
                "policy": full, "aliases": aliases,
                "docnos": sorted(docnos),
                "amount": amounts[0] if amounts else None,
                "conditions": sorted({c for c in _COND.findall(text)}),
            }
    return facts


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    facts = scan_corpus()
    run = json.loads((ROOT / "runs" / "v10-det.json").read_text(encoding="utf-8"))
    answers = {c["case_id"]: (c.get("answer") or "")
               for c in run["case_results"]}

    n_upd, n_new = 0, 0
    for path in sorted(SUITE.rglob("TC-*.yaml")):
        cid = path.stem
        raw = path.read_bytes().decode("utf-8")
        doc = yaml.safe_load(raw)
        expect = doc.get("expect") or {}
        sf = expect.get("semantic_facts")
        if not sf:
            continue
        facts_list = sf.get("facts") or []
        changed = False
        for f in facts_list:
            #: condition 类 = 语料抽出来的条款内容 → `policy` 语义
            if f.get("predicate") == "condition" and "about" not in f:
                f["about"] = "policy"
                changed = True
        if not changed:
            continue
        expect["semantic_facts"] = {"facts": facts_list}
        doc["expect"] = expect
        path.write_bytes(yaml.safe_dump(
            doc, allow_unicode=True, sort_keys=False, width=100).encode("utf-8"))
        n_upd += 1
    print(f"已为 {n_upd} 条用例的 condition 类 fact 标注 about=policy")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
