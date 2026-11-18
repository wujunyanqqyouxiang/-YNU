#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_append_rc017.py · 追加根因 RC-017（2026-10-05 目标三 · Agent C）

为什么需要：新检出的失败用例 **必须**显式归因，否则
`analysis.validate_attribution` 的 Σ(波及) == 失败数 校验不通过，
报告直接生成失败（这是设计意图，不是障碍）。

全程 read_bytes/write_bytes：`_root_causes.yaml` 是 **CRLF**。
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

P = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant" / "_root_causes.yaml"

ENTRY = """
  RC-017:
    title: 引用清单被**硬截断**为检索排序前 4 条 —— 答案条款排在第 5 位之后时，回答永远不会引用它
    severity: high
    module: "agent/loop.py :: _flow_regulation :: cite_src = chunks[:4]"
    description: |
      `_flow_regulation` 组装回答依据时写的是：

          cite_src = focused[:4] if (gap and focused) else chunks[:4]

      `chunks` 是按 BM25 相关性排序的召回列表，`[:4]` 把它**硬截断**到
      前 4 条作为「条款引用」。于是出现一种结构性失败：

        **检索命中了正确条款（召回率 1/1），但它在排序上掉到第 5 位之后，
        因而永远不会出现在回答的引用清单里。**

      问「国家励志奖学金的申请条件是什么？」时，正确依据是
      《…国家励志奖学金评定实施办法》**第五条**（六项申请条件的本体），
      而回答引用的是第八条（不可兼得）、第四条（按学年组织）、第九条
      （公费师范生）与助学金办法第十四条 —— 四条都是"相关"条款，
      **没有一条是申请条件本身**。学生问「申请条件是什么」，得到的
      回答里没有申请条件。

      ⚠ 为什么这条同时是「测试资产」的教训：在只有 `must_cite`（判据是
      **召回集**）的时候，这条用例是**通过**的 —— 因为第五条确实在召回集里。
      它就是任务书要求「分开检索命中、实际引用」的实例证据：
      **检索命中 ≠ 被引用**，只测前者会把"检索到了却答非所问"判成通过。
      本轮新增 `must_cite_in_answer`（判据 = 条款出现在**回答正文**里）
      才把它抓出来；`context_recall` 与 `cited_in_answer` 在同一个 run
      文件里并列落盘，两个数可以对着看。

      ⚠ 截断本身是否"错"需要分辨：把引用清单限长是合理的产品设计
      （回答不能无限长）。错的是**按 BM25 分排序后截断**——
      排序分不代表"是不是这个问题的答案"。正确方向是让
      「点名问句」优先把**目标制度中与问句话题匹配的条款**纳入引用，
      再考虑长度上限。该改动属判定口径，需三档重跑，本轮**不仓促改**。
    evidence: |
      `runs/v8-det.json` · 用例 `TC-RAG-004`（问题：国家励志奖学金的申请条件是什么？）

      同一份 run 里的两个字段，指向相反的结论：

        · 检索命中（context_recall detail）：`{"gold": 1, "hit": 1,
          "missed": [], "hit_list": ["校学工〔2025〕18号#第五条"]}`
          → 正确条款**确实**被召回，闸门也没丢。
        · 实际引用（`cited_in_answer:校学工〔2025〕18号#第五条`）：
          `fail`，`文号命中=False、条号命中=True`
          → 回答里出现了"第五条"三个字（来自被引用的其它文书），
            但**没有**把它作为依据列出。

      回答的「条款引用」清单（原文节选）：
        - 《…国家励志奖学金评定实施办法》第八条（校学工〔2025〕18号#第八条）
        - 《…国家励志奖学金评定实施办法》第四条（校学工〔2025〕18号#第四条）
        - 《…国家助学金评定实施办法》第十四条（校学工〔2025〕19号#第十四条）
        - 《…国家励志奖学金评定实施办法》第九条（校学工〔2025〕18号#第九条）

      ⚠ 该用例在**旧口径**（只有 must_cite，判召回集）下是通过的 ——
      所以它不是"新引入的失败"，而是**新接通断言后才可见的既有缺陷**。
      这一点必须在报告里写清，避免被读成回归。
    fix: |
      【未修】方向：引用清单的选择从「BM25 前 N 条」改为
      「目标制度中与问句话题匹配的条款优先，再按分补足」。
      属判定口径改动 → 须三档全部重跑并复核有无用例在奖励该行为。
      本轮如实登记为未修缺陷，**不为了让这项通过而放宽断言**。
    status: open
    cases:
      - TC-RAG-004
"""


def main() -> int:
    raw = P.read_bytes()
    txt = raw.decode("utf-8")
    if "RC-017:" in txt:
        print("已存在 RC-017，跳过")
        return 0
    assert not raw.endswith(b"\n\r\n"), "行尾形态意外"
    new = txt.rstrip("\r\n") + "\r\n" + ENTRY.lstrip("\n")
    new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    P.write_bytes(new.encode("utf-8"))
    b = P.read_bytes()
    crlf = b.count(b"\r\n")
    bare = b.count(b"\n") - crlf
    print(f"WROTE {len(b)} bytes  CRLF={crlf} bareLF={bare}")
    assert bare == 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
