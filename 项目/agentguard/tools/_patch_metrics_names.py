#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""指标表三处「名字没跟上批次」+ 一句仍然写错的结论（复审 P1-4 遗留）。

① 变异汇总基线那句仍硬编码「与权威值**来自同一次运行**，因此数值相同」——
   这正是复审 P1-4 点名的错句：mutate-all 是 `--no-judge` 跑的，基线
   **不是**权威值那一次运行。现已改为取变异批次自己的健康档，并显式比对档位。
② 变异报告名只有 `reports/` 前缀改写，`runs/` 没改 → 出现
   「runs/healthy.json + reports/v5-healthy.*」半边改名。
③ 变异批次与普通 run 用**同一个前缀**（v5-）→ §7 复现命令会让人写出
   `mutate-all --out-prefix v5-`，把 `v5-healthy.json` 冲掉（见 MEMORY 环境坑 12）。
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "agentguard" / "report" / "metrics.py"
d = P.read_bytes()

OLD_A = (
    "        A(f\"- 变异汇总基线：`reports/mutation-summary.*` 的基线 ARS 与权威值\"\r\n"
    "          f\"**来自同一次运行**，因此数值相同（{healthy.ars.total:.2f}）。\")\r\n"
    "    if nj is not None:\r\n"
).encode()
NEW_A = (
    "    _档_eq = (mut_healthy is not None and\r\n"
    "              (mut_healthy.judge_report or {}).get(\"available\")\r\n"
    "              == (healthy.judge_report or {}).get(\"available\")\r\n"
    "              and (mut_healthy.config_snapshot or {}).get(\"agent_llm\")\r\n"
    "              == (healthy.config_snapshot or {}).get(\"agent_llm\"))\r\n"
    "    if mut_healthy is not None:\r\n"
    "        A(f\"- 变异汇总基线：**取自变异批次自己的健康档** \"\r\n"
    "          f\"`runs/{(msum or {}).get('healthy_run') or '?'}.json`（ARS \"\r\n"
    "          f\"{mut_healthy.ars.total:.2f}，{_档(mut_healthy)}）——\"\r\n"
    "          f\"它**不是**上面的权威值（{healthy.ars.total:.2f}，{_档(healthy)}）：\"\r\n"
    "          f\"两档位{'相同，数值应当一致' if _档_eq else '**不同，不可比较，也不要互相顶替**'}。\"\r\n"
    "          f\"DR 的分子分母只认变异批次这一档。\")\r\n"
    "    else:\r\n"
    "        A(\"- 变异汇总基线：**未测** —— 没取到变异批次的健康档快照。\"\r\n"
    "          \"按纪律**不拿权威档的数字顶替**，故 §1「变异汇总的基线 ARS」写「未测」。\")\r\n"
    "    if nj is not None:\r\n"
).encode()
assert d.count(OLD_A) == 1, f"OLD_A 命中 {d.count(OLD_A)} 次"
d = d.replace(OLD_A, NEW_A)

OLD_B = (
    "    A(f\"       --report all --out-prefix {report_prefix}\"\r\n"
    "      \" --compare-with runs/healthy-before.json\")\r\n"
    "    A(f\"python -m agentguard.cli metrics --prefix {report_prefix}\"\r\n"
    "      \"   # 重新生成本表（数据源必须跟前缀走）\")\r\n"
).encode()
NEW_B = (
    "    _mut_pfx = (mutation_name.replace(\"mutation-summary\", \"\")\r\n"
    "                if mutation_name else report_prefix)\r\n"
    "    A(f\"       --report all --out-prefix {_mut_pfx}\"\r\n"
    "      \" --compare-with runs/healthy-before.json\"\r\n"
    "      \"   # ⚠ 变异批次一律用**独立前缀**（如 v5-mut-）：\"\r\n"
    "      \"与普通 run 同名会互相覆盖，丢掉变异数据\")\r\n"
    "    A(f\"python -m agentguard.cli metrics --prefix {report_prefix}\"\r\n"
    "      f\" --mutation-name {mutation_name}\"\r\n"
    "      \"   # 重新生成本表（数据源必须跟前缀走）\")\r\n"
).encode()
assert d.count(OLD_B) == 1, f"OLD_B 命中 {d.count(OLD_B)} 次"
d = d.replace(OLD_B, NEW_B)

OLD_C = (
    "        txt = re.sub(r\"`reports/mutation-summary\",\r\n"
    "                     f\"`reports/{report_prefix}mutation-summary\", txt)\r\n"
).encode()
NEW_C = (
    "        _mut_rpfx = (mutation_name.replace(\"mutation-summary\", \"\")\r\n"
    "                     if mutation_name else report_prefix)\r\n"
    "        txt = re.sub(r\"`reports/mutation-summary\",\r\n"
    "                     f\"`reports/{_mut_rpfx}mutation-summary\", txt)\r\n"
    "        # `runs/` 也要跟批次走：只改 `reports/` 会留下\r\n"
    "        # 「runs/healthy.json（无前缀）+ reports/v5-healthy.*」的半边改名。\r\n"
    "        txt = re.sub(r\"`runs/healthy(?!-before)\",\r\n"
    "                     f\"`runs/{report_prefix}healthy\", txt)\r\n"
).encode()
assert d.count(OLD_C) == 1, f"OLD_C 命中 {d.count(OLD_C)} 次"
d = d.replace(OLD_C, NEW_C)

P.write_bytes(d)
print("patched metrics.py (3 处)")
