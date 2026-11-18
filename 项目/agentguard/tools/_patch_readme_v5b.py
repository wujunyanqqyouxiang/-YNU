#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""README 其余三处与本轮实测对齐（复现命令 + 两处陈旧结论）。"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "README.md"
raw = P.read_bytes()
assert raw.count(b"\r\r\n") > 800
d = raw.decode("utf-8")
NL = "\r\r\n"

# ① 复现命令：mutate 现在也要前缀（它原先硬编码写 runs/healthy.json + runs/F07.json）
R1_OLD = "agentguard mutate     --fault F07 --suite campus_assistant --report html"
R1_NEW = NL.join([
    "agentguard mutate     --fault F07 --suite campus_assistant --report html \\",
    "                      --out-prefix v5-mut-   # ⚠ 必带前缀：默认名会覆盖 runs/healthy.json",
])
assert d.count(R1_OLD) == 1, f"R1 命中 {d.count(R1_OLD)}"
d = d.replace(R1_OLD, R1_NEW)

# ② 「只剩 F08」：F07 也已转为可检出；F12 是档位问题
R2_OLD = ("| **F08 不可观测** | F02 / F12 已在 W1.5 转为可观测并检出，"
          "只剩 F08。根因与改进方向见 §7 |")
R2_NEW = ("| **F08 不可观测** | F07 已改为在**源层**观测并被真正检出（Δ −2.22）；"
          "F12 仅在 LLM 档可观测（Δ −1.08，确定性档无观测面）。"
          "确定性档现在只剩 F08 未检出，且属**注入设计问题**"
          "（默认开着版本过滤，注入点惰性）。根因见 §7 与 "
          "`_root_causes.yaml :: RC-LIMIT-002/003` |")
assert d.count(R2_OLD) == 1, f"R2 命中 {d.count(R2_OLD)}"
d = d.replace(R2_OLD, R2_NEW)

# ③ 遗留风险表：F07 已出列
R3_OLD = ("| F02/F08/F12 | 预期可检出 | **实测不可观测**（根因见 §6） "
          "| 被测对象实现细节所致，非测试套件缺陷。如实记录，不掩盖 |")
R3_NEW = ("| F08 / F12 | 预期可检出 | **实测不可观测**（根因见 §6/§7） "
          "| F08 = 注入点惰性（**注入设计问题**）；F12 = **仅 LLM 档有观测面**，"
          "确定性档不可测。二者都不是「套件测不出」，如实记录、不掩盖。"
          "F07 已出列（源层断言生效，Δ −2.22） |")
assert d.count(R3_OLD) == 1, f"R3 命中 {d.count(R3_OLD)}"
d = d.replace(R3_OLD, R3_NEW)

P.write_bytes(d.encode("utf-8"))
print("patched README.md (3 处)")
