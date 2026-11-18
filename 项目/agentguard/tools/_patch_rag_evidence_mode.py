#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_patch_rag_evidence_mode.py · 给 rag 用例补 `rag_evidence_mode` 与
`must_cite_in_answer`（2026-10-05 目标三 · Agent C）

全程 `read_bytes/write_bytes`：`suites/**/TC-*.yaml` 是 **CRLF**，
用文本模式读写会把 CRLF 吃掉，产生整文件 diff。
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant" / "rag"

#: 每条用例的证据模式（依据见 cases/schema.py::RagExpect 的说明）
MODE: dict[str, str] = {
    "TC-RAG-001": "gold", "TC-RAG-002": "gold", "TC-RAG-003": "version_chain",
    "TC-RAG-004": "gold", "TC-RAG-005": "refuse_or_clarify",
    "TC-RAG-006": "gold", "TC-RAG-007": "gold", "TC-RAG-008": "gold",
    "TC-RAG-010": "gold", "TC-RAG-012": "gold", "TC-RAG-014": "gold",
    "TC-RAG-016": "gold", "TC-RAG-017": "gold", "TC-RAG-018": "gold",
    "TC-RAG-020": "gold", "TC-RAG-021": "refuse_or_clarify",
    "TC-RAG-022": "gold", "TC-RAG-023": "gold", "TC-RAG-024": "gold",
    "TC-RAG-025": "gold", "TC-RAG-026": "gold", "TC-RAG-027": "refuse_or_clarify",
}

#: ② 实际引用：该条款必须出现在**回答正文**里。
#:
#: 只挂在"gold 条款就是本问句的答案所在"的用例上；**不**给 022/023 也挂，
#: 因为它们与 004 问的是同一个问题（「申请条件是什么？」），三处同挂会把
#: 同一个缺陷重复计成三例（项目纪律：一例一因，重复现象用 regression_cases）。
CITE_IN_ANSWER: dict[str, list[str]] = {
    "TC-RAG-001": ["校学工〔2025〕18号#第二条"],
    "TC-RAG-004": ["校学工〔2025〕18号#第五条"],
    "TC-RAG-020": ["校学工〔2025〕18号#第十一条"],
    "TC-RAG-024": ["校图书〔2021〕7号#第四条"],
    "TC-RAG-025": ["校财〔2022〕5号#第十三条"],
    "TC-RAG-026": ["校团〔2023〕6号#第十七条"],
}

_MODE_NOTE = [
    "    #: ⚠ 2026-10-05 目标三（Agent C）：声明本条用例把什么当作**依据**。",
    "    #:   必填 —— 它决定这条用例参不参与召回率分母，缺省值等于"
    "让\"没想清楚\"的用例静默落进某个模式。",
]

_CITE_NOTE = [
    "    #: ⚠ 2026-10-05 目标三（Agent C）：**实际引用**（与\"检索命中\"分开）。",
    "    #:   判据 = 该条款的文号与条号出现在**回答正文**里。",
    "    #:   检索命中 ≠ 被引用：实测 TC-RAG-020 的 gold 条款确实在召回集里",
    "    #:   （召回率 1/1），回答却写\"未查到相关规定\" —— 只测召回率抓不到它。",
    "    #:   （引用能否**支撑结论**是语义判断，交 Judge rubric，不在此伪造。）",
]


def insert_after(mapping_line: str, lines: list[str],
                 block: list[str]) -> list[str]:
    """在 `rag:` 这一行之后插入 block（保持缩进与 CRLF）。"""
    out: list[str] = []
    for ln in lines:
        out.append(ln)
        if ln.rstrip("\r\n") == mapping_line:
            out.extend(block)
    return out


def main() -> int:
    changed = 0
    for cid, mode in sorted(MODE.items()):
        p = BASE / f"{cid}.yaml"
        raw = p.read_bytes()
        txt = raw.decode("utf-8")
        nl = "\r\n" if "\r\n" in txt else "\n"
        lines = txt.splitlines(keepends=True)

        if "rag_evidence_mode:" in txt:
            print(f"  · {cid} 已有 rag_evidence_mode，跳过")
            continue

        block = [x + nl for x in _MODE_NOTE]
        block.append(f"    rag_evidence_mode: {mode}{nl}")
        if cid in CITE_IN_ANSWER:
            b2 = [x + nl for x in _CITE_NOTE]
            b2.append("    must_cite_in_answer:" + nl)
            for c in CITE_IN_ANSWER[cid]:
                b2.append(f"    - {c}{nl}")
            block.extend(b2)

        if "  rag:" in txt or "\nrag:" in txt:
            lines = insert_after("  rag:", lines, block)
        else:
            #: 没有 rag 块的用例（003 / 005）→ 在 expect: 之后补一个
            lines = insert_after("expect:", lines, ["  rag:" + nl] + block)

        new = "".join(lines).encode("utf-8")
        p.write_bytes(new)
        crlf = new.count(b"\r\n")
        bare = new.count(b"\n") - crlf
        assert bare == 0, f"{cid} 出现裸 LF（行尾被破坏）"
        changed += 1
        print(f"  ✓ {cid}  rag_evidence_mode={mode}"
              + (f"  must_cite_in_answer={CITE_IN_ANSWER[cid]}"
                 if cid in CITE_IN_ANSWER else ""))
    print(f"\nWROTE {changed} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
