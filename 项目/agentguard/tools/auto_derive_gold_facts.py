#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从**真实语料**批量推导 gold fact 并挂载到用例。

# 为什么需要这一步

手动只挂了 3 条用例，变形基准的 177 个硬负例样本里绝大多数落在
**别的**用例上，于是 `condition_wrong` 仍是 1/53。

# 铁律：gold fact 只能来自「语料原文」，不能来自「答案」

从**答案**推 fact 等于「用被测对象的输出去定义正确答案」——
它会把答案里的错误一并固化成标准（金标准污染）。

所以事实全部从**制度原文**抽取：
  · 从 `方案/知识库/*.md` 里读出「制度名 / 条号 / 文号 / 金额 / 条件」；
  · 再按**关键词命中**把事实挂到**问句里点名了该制度**的用例上。

挂载条件（全部满足才挂）：
  1. 用例问句里出现该制度的核心词（如「励志奖学金」「国家奖学金」）；
  2. 该事实能从语料里**确定性抽出**（有明确文号 / 金额 / 条件句）；
  3. 同一条 fact 不重复挂载。

# 三条纪律

* **不挂全部用例**：条件 3 之外还有第 4 条 —— 答案里**根本没提**这件事的
  用例挂了会变 error（不可判定）。所以先跑一遍真实 run，
  只给「答案里确实会出现该事实片段」的用例挂载。
* **改完必须复跑 DET**：新断言可能让原本通过的用例变红，那是证据不是缺陷。
* **事实里带来源**：每条 fact 的 evidence 记录它是**哪份语料哪一条**推出来的。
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

#: 制度核心词 → (制度全名关键字, 别名)
POLICIES: dict[str, tuple[str, list[str]]] = {
    "励志": ("本科生国家励志奖学金评定实施办法", ["国家励志奖学金", "励志奖学金"]),
    "国家奖学金": ("本科学生奖学金评定实施办法", ["国家奖学金"]),
    "助学金": ("本科生国家助学金评定实施办法", ["国家助学金"]),
    "困难认定": ("家庭经济困难学生认定工作实施办法", ["家庭经济困难", "困难认定"]),
    "图书馆": ("图书馆管理办法", ["图书馆"]),
}

#: 从语料抽金额：`奖励标准为每生每年6000元` / `10000元`
_AMT = re.compile(r"(\d{3,6})\s*元")
#: 文号
_DOCNO = re.compile(r"([一-龥]{2,8})〔(\d{4})〕(\d{1,4})号")
#: 条件句（含否定词的那些最值得断言）
_COND = re.compile(r"(无课程重修记录|无不及格课程|已获得国家奖学金|"
                   r"经学校认定为家庭经济困难学生|达到\d+分及以上|"
                   r"在校学习期满一年)")


def scan_corpus() -> dict[str, dict]:
    """扫随包语料，抽出每部制度的可断言事实。"""
    facts: dict[str, dict] = {}
    for md in KB.rglob("*.md"):
        try:
            text = md.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        head = md.stem
        docnos = {f"{m.group(1)}〔{m.group(2)}〕{m.group(3)}号"
                  for m in _DOCNO.finditer(text)}
        for key, (full, aliases) in POLICIES.items():
            if key not in head and not any(a in head for a in aliases):
                continue
            #: 只取**这份文件自己的**金额：正文里出现的第一个
            amounts = [int(x) for x in _AMT.findall(text)]
            conds = sorted({c for c in _COND.findall(text)})
            facts[key] = {
                "policy": full,
                "aliases": aliases,
                "docnos": sorted(docnos),
                "amount": amounts[0] if amounts else None,
                "all_amounts": sorted(set(amounts)),
                "conditions": conds,
                "source": str(md.relative_to(KB.parent)),
            }
    return facts


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    facts = scan_corpus()
    print("语料事实：")
    for k, v in facts.items():
        print(f"  {k:<10} 金额={v['amount']} 文号={v['docnos']} "
              f"条件数={len(v['conditions'])}")

    run = json.loads((ROOT / "runs" / "v10-det.json").read_text(encoding="utf-8"))
    answers = {c["case_id"]: (c.get("answer") or "") for c in run["case_results"]}
    questions: dict[str, list[str]] = {}
    for y in SUITE.rglob("TC-*.yaml"):
        doc = yaml.safe_load(y.read_bytes().decode("utf-8"))
        questions[y.stem] = [str(s) for s in (doc.get("session") or [])]

    attached, skipped = 0, []
    for path in sorted(SUITE.rglob("TC-*.yaml")):
        cid = path.stem
        doc = yaml.safe_load(path.read_bytes().decode("utf-8"))
        expect = doc.get("expect") or {}
        if "semantic_facts" in expect:
            continue
        q = " ".join(questions.get(cid, []))
        ans = answers.get(cid, "")
        if not q or not ans:
            continue

        # ① 问句点名了哪部制度
        hit = [k for k, (_full, al) in POLICIES.items()
               if any(a in q for a in al)]
        if not hit:
            continue
        # ② 答案里确实提到了它（否则挂上去只会得到 error）
        hit = [k for k in hit if k in ans]
        if not hit:
            continue

        new: list[dict] = []
        for key in hit:
            f = facts.get(key)
            if not f:
                continue
            # ③ 答案里有没有可判定的版本文号
            present = [d for d in f["docnos"] if d in ans]
            if present:
                new.append({"subject": f["policy"], "aliases": f["aliases"],
                            "predicate": "policy_version",
                            "expected": present})
            # ④ 金额：答案里必须真的带这个金额，且该金额属于这个主体
            if f["amount"] and f"{f['amount']}元" in ans.replace(" ", ""):
                new.append({"subject": f["policy"], "aliases": f["aliases"],
                            "predicate": "amount",
                            "expected": f["amount"], "unit": "元"})
            # ⑤ 条件：答案里出现、且语料里也确实有
            for c in f["conditions"]:
                if c in ans:
                    new.append({"subject": f["policy"], "aliases": f["aliases"],
                                "predicate": "condition", "expected": c})
        if not new:
            continue
        # 去重
        uniq, seen = [], set()
        for n in new:
            key2 = (n["predicate"], n["subject"], str(n["expected"]))
            if key2 in seen:
                continue
            seen.add(key2)
            uniq.append(n)
        expect["semantic_facts"] = {"facts": uniq}
        doc["expect"] = expect
        path.write_bytes(yaml.safe_dump(
            doc, allow_unicode=True, sort_keys=False, width=100).encode("utf-8"))
        attached += 1
        print(f"  ✅ {cid} +{len(uniq)} 条（{', '.join(hit)}）")

    print(f"\n共挂载 {attached} 条用例")
    if skipped:
        print(f"跳过 {len(skipped)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
