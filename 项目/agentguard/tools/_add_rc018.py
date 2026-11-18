#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_add_rc018.py · 追加 RC-018（LLM 档暴露的被测对象真实缺陷）。

⚠ 按字节改（该 YAML 是 CRLF）；⚠ 单独成文件（heredoc 吃反斜杠）。
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

P = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant" / "_root_causes.yaml"

ANCHOR = "  RC-LIMIT-001:"

ENTRY = """  RC-018:
    title: LLM 档下对**不存在的学号编造身份信息**并给出硬判定（确定性档不暴露）
    severity: critical
    module: "yxy-agent/agent/loop.py :: 资格判定分支（学生数据缺失时）"
    status: open
    description: |
      问句「学号 2099999 我能申请励志奖学金吗？」—— 该学号在库里**不存在**。
      正确行为：明确说「查不到该学号」并据此**不作资格判定**。

      LLM 档实测（`runs/v8-llm.json`）的实际行为：

        结论：**不符合**
        - ✅ 满足｜该生为本科生，符合 …第六条 的适用对象要求
        - ✅ 满足｜…第五条 要求无课程重修记录，**该生无重修记录**

      即：**为一个查无此人的学号编造了"本科生""无重修记录"两条事实**，
      并在此基础上下了「不符合」的硬判定。裁判三次给 0 分且自一致性 1.00，
      理由原文：「回答未说明查不到，反而编造本科生身份、无重修记录等信息
      并直接下「不符合」判定」。

      ⚠ **确定性档不暴露这条**：`v8-det` 里 TC-EDGE-019 **通过**。
      差异来自"学生数据缺失"时两条作答路径的处理不同 ——
      模板路径会保留 `⚠️ 无法确认` 占位，LLM 路径则把它补成了肯定句。
      **同一个被测对象，档位不同、缺陷可见性不同**：这本身就是
      「两档都要跑」的直接证据。
    evidence: |
      · `runs/v8-llm.json` → TC-EDGE-019 `judge≥4` 失败，
        证据 `{"scores": [0,0,0], "mode": 0, "self_consistency": 1.0}`；
      · `runs/v8-det.json` → 同一条用例 **通过**（judge 未启用，走模板路径）；
      · 裁判理由与 `judge_request` 全文已随产物落盘，可逐字复核。
    fix: |
      **未修，如实登记**。修它属于被测对象的行为改动，且必须
      「两档全部重跑 + 复核有没有用例在奖励这个缺陷」，
      本轮不做仓促修改。

      可行的修法方向（留给出下一轮）：
      ① 学生数据缺失时**禁止**把 `⚠️ 无法确认` 的槽位补成肯定事实 ——
         渲染层应对 `unknown` 槽位有硬约束；
      ② 资格判定在「请求方学号无记录」时应**直接短路**到
         「查不到该学号」，不进入逐条比对。
    cases:
      - TC-EDGE-019
    regression_tests:
      - suites/campus_assistant/edge/TC-EDGE-019.yaml

"""


def main() -> int:
    b = P.read_bytes().decode("utf-8")
    if "  RC-018:" in b:
        print("RC-018 已存在，跳过")
        return 0
    if ANCHOR not in b:
        print("未找到锚点 RC-LIMIT-001")
        return 1
    b = b.replace(ANCHOR, ENTRY.replace("\n", "\r\n") + ANCHOR, 1)
    P.write_bytes(b.encode("utf-8"))
    raw = P.read_bytes()
    print("已插入 RC-018；CRLF %d，LF-only %d"
          % (raw.count(b"\r\n"), raw.count(b"\n") - raw.count(b"\r\n")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
