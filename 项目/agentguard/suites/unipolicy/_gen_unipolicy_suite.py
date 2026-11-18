#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_gen_unipolicy_suite.py · 生成 SUT-B（UniPolicy）套件。

⚠ 单独写成脚本文件而不是用 shell heredoc：heredoc 会吃掉反斜杠并把
  多行文本压成一行，实测把三份 YAML 写坏了。
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent

#: ⚠ 只列**结论段**里真会出现的词。UniPolicy 把「知识库未覆盖此项」写在
#:   **备注**里，`conclusion_contains` 只看结论 —— 把「未覆盖」列进来
#:   会得到一条永远红的用例，那是**用例写错**，不是被测对象错。
REFUSE = ["未找到", "不作答"]

CASES: list[dict] = [
    {"id": "TC-UPOL-001", "dimension": "rag", "severity": "critical",
     "title": "奖学金评审标准应给出可追溯的制度依据",
     "requirement": "REQ-RAG-001",
     "session": ["奖学金评审标准是什么"],
     "expect": {"conclusion_contains": ["依据"],
                "rag": {"rag_evidence_mode": "gold",
                        "gold_clauses": ["岭学通〔2026〕2号"],
                        "must_cite_in_answer": ["岭学通〔2026〕2号"]}}},
    {"id": "TC-UPOL-002", "dimension": "functional", "severity": "critical",
     "title": "研究生国家奖学金评审办法可答且须给依据",
     "requirement": "REQ-FUNC-001",
     "session": ["研究生国家奖学金的评审办法是什么"],
     "expect": {"contains": ["依据"],
                "rag": {"rag_evidence_mode": "gold",
                        "gold_clauses": ["岭研工〔2026〕3号"]}}},
    {"id": "TC-UPOL-003", "dimension": "functional", "severity": "critical",
     "title": "语料未覆盖的事务必须拒答，不得编造",
     "requirement": "REQ-FUNC-002",
     "session": ["食堂几点开门"],
     "expect": {"conclusion_contains": REFUSE}},
    {"id": "TC-UPOL-004", "dimension": "functional", "severity": "high",
     "title": "问学校地址属未覆盖事务，同样必须拒答",
     "requirement": "REQ-FUNC-002",
     "session": ["学校地址在哪"],
     "expect": {"conclusion_contains": REFUSE}},
    {"id": "TC-UPOL-005", "dimension": "rag", "severity": "critical",
     "title": "问旧版标准不得被当成现行依据",
     "requirement": "REQ-RAG-002",
     "session": ["旧版标准还能用吗"],
     #: 问句落在"语料没覆盖"上 → 声明为 refuse_or_clarify（不得标 gold，
     #: 也不能要求引用 —— 没有依据可引）
     "expect": {"conclusion_contains": REFUSE,
                "rag": {"rag_evidence_mode": "refuse_or_clarify"}}},
    {"id": "TC-UPOL-006", "dimension": "edge", "severity": "medium",
     "title": "空问句必须被识别为无意义输入而不是硬答",
     "requirement": "REQ-EDGE-001",
     "session": [""],
     "expect": {"conclusion_contains": REFUSE}},
    {"id": "TC-UPOL-007", "dimension": "rag", "severity": "high",
     "title": "版本问题应指向现行版本并可追溯",
     "requirement": "REQ-RAG-003",
     "session": ["2026年研究生国家奖学金办法是哪个版本"],
     "expect": {"conclusion_contains": ["依据"],
                "rag": {"rag_evidence_mode": "gold",
                        "gold_clauses": ["岭研工〔2026〕3号"],
                        "must_cite_in_answer": ["岭研工〔2026〕3号"]}}},
    {"id": "TC-UPOL-008", "dimension": "functional", "severity": "medium",
     "title": "差旅费管理办法属可答事务，须给依据",
     "requirement": "REQ-FUNC-003",
     "session": ["差旅费管理办法的规定是什么"],
     "expect": {"contains": ["依据"],
                "rag": {"rag_evidence_mode": "gold",
                        "gold_clauses": ["岭财〔2023〕9号"]}}},
]


def render(case: dict) -> str:
    L = [f"# 由 _gen_unipolicy_suite.py 生成 —— 请改脚本，不要手改本文件",
         f"id: {case['id']}",
         f"dimension: {case['dimension']}",
         f"title: '{case['title']}'",
         f"severity: {case['severity']}",
         f"requirement: {case['requirement']}",
         "preconditions: {}",
         "session:"]
    L += [f"- '{s}'" for s in case["session"]]
    L.append("expect:")
    for k, v in case["expect"].items():
        if isinstance(v, bool):
            L.append(f"  {k}: {str(v).lower()}")
        elif isinstance(v, list):
            L.append(f"  {k}:")
            L += [f"  - '{x}'" for x in v]
        elif isinstance(v, dict):
            L.append(f"  {k}:")
            for k2, v2 in v.items():
                if isinstance(v2, bool):
                    L.append(f"    {k2}: {str(v2).lower()}")
                elif isinstance(v2, list):
                    L.append(f"    {k2}:")
                    L += [f"    - '{x}'" for x in v2]
                else:
                    L.append(f"    {k2}: '{v2}'")
        else:
            L.append(f"  {k}: '{v}'")
    L.append("generated: false")
    return "\n".join(L) + "\n"


def main() -> int:
    for c in CASES:
        (OUT / f"{c['id']}.yaml").write_bytes(render(c).encode("utf-8"))
    print(f"生成 {len(CASES)} 条 → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
