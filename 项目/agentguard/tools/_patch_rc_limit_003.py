#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RC-LIMIT-003 补上 **v5 同版本**证据（复审 P1-4）。

原条目只有 v2 的跨版本数字（99.39 → 97.41，两份快照非同一次运行）。
本轮用 `cli mutate --fault F12 --out-prefix v5-llm-` 把 healthy 与 F12
放在**同一次调用**里跑，Δ 同源；同时 v5 确定性档的 F12 仍未检出（Δ 0）。
两档结论并列，才是"带档位"的正确说法。
"""
from pathlib import Path

P = (Path(__file__).resolve().parents[1] / "suites" / "campus_assistant"
     / "_root_causes.yaml")
d = P.read_bytes()

OLD1 = (
    "      实测（2026-09-29，LLM+Judge 档，`tools/_llm_fault_recheck.py`）：\n"
    "        · ARS 99.39 → **97.41**（Δ −1.98）\n"
).encode()
NEW1 = (
    "      【v2 · 跨版本补测】（`tools/_llm_fault_recheck.py`；健康与注入\n"
    "      **不是同一次运行**产出的）——\n"
    "        · ARS 99.39 → **97.41**（Δ −1.98）\n"
    "        ⚠ 这对数字属于 **v2**，不曾属于 v3（v3 只有确定性档快照）。\n"
    "\n"
    "      【v5 · 同版本复测】（`cli mutate --fault F12 --out-prefix v5-llm-`；\n"
    "      healthy 与 F12 在**同一次调用内**产出，Δ 同源）——\n"
    "        · ARS 98.62 → **97.54**（Δ **−1.08**），通过 206 → 204\n"
    "        · 同批次的确定性档 `v5-mut`：100.00 → 100.00（Δ 0.00，翻转 0）\n"
    "        两档结论并列，才是「带档位」的完整说法。\n"
).encode()
assert d.count(OLD1) == 1, f"OLD1 命中 {d.count(OLD1)} 次"
d = d.replace(OLD1, NEW1)

OLD2 = (
    "      【确定性档】`runs/v2-F12.json`：0 条失败，与健康档一致。\n"
    "      【LLM 档】`runs/v2-llm-F12.json`：Δ −1.98，翻转 4 条（见上）。\n"
    "      【为何不算进 DR 分子】确定性档 mutate-all 的 12/15 是**同档实测**；\n"
    "      LLM 档只补测了 F07/F08/F12 三个，未做全 15 个重跑 ——\n"
    "      把 F12 加进分子会得到\"13/15\"，但那是**混档推算**，不是实测。\n"
).encode()
NEW2 = (
    "      【v2 确定性档】`runs/v2-F12.json`：0 条失败，与健康档一致。\n"
    "      【v2 LLM 档】`runs/v2-llm-F12.json`：Δ −1.98，翻转 4 条（见上）。\n"
    "      【v5 同版本 · LLM 档】`runs/v5-llm-healthy.json` 对\n"
    "      `runs/v5-llm-F12.json`：Δ −1.08，**检出 ✅**（同一次调用，分子分母同源）。\n"
    "      【v5 同版本 · 确定性档】`runs/v5-mut-healthy.json` 对\n"
    "      `runs/v5-mut-F12.json`：Δ 0.00，未检出 —— 本档**无观测面**，\n"
    "      不是套件退步（同一份套件在 LLM 档是检得出的）。\n"
    "      【为何不算进 DR 分子】v5 的 `mutate-all`（确定性档）实跑 **13/15**，\n"
    "      分子里的 13 是 F07 被源层断言真正检出后的**同档实测值**（Δ −2.22）；\n"
    "      F12 的 LLM 档 Δ −1.08 属**另一档**，并入即混档推算，故不并入。\n"
).encode()
assert d.count(OLD2) == 1, f"OLD2 命中 {d.count(OLD2)} 次"
d = d.replace(OLD2, NEW2)

OLD3 = (
    "      【已如实分档报告】README §7 与验收输出按档位分别给出：\n"
    "        确定性档 12/15 = 80.0%；LLM 档 F12 可检出（Δ −1.98）。\n"
    "      **不**把两者相加冒充\"13/15\"。\n"
    "      守护：`tests/test_fault_observability.py::test_dr_claims_match_mutation_summary`\n"
    "      钉住\"确定性档分子 = 12\"，防止哪天把混档数字写进对外材料。\n"
).encode()
NEW3 = (
    "      【已如实分档报告】README §7 与验收输出按档位分别给出：\n"
    "        确定性档 **13/15 = 86.7%**（F07 已被源层断言检出）；\n"
    "        F12 在 **LLM 档**可检出（v5 同版本 Δ −1.08）。\n"
    "      **不**把 F12 并入确定性档分子 —— 并入即混档推算。\n"
    "      守护：`tests/test_fault_observability.py::test_dr_claims_match_mutation_summary`\n"
    "      钉住\"确定性档分子 = 13\"（实跑值，改前必须重跑 mutate-all），\n"
    "      以及 `::test_f12_is_only_observable_in_the_llm_mode`\n"
    "      —— 两档共四份快照同时校验，缺一即失败，从机制上挡住跨档串数。\n"
).encode()
assert d.count(OLD3) == 1, f"OLD3 命中 {d.count(OLD3)} 次"
d = d.replace(OLD3, NEW3)

OLD4 = (
    "    regression_tests:\n"
    "      - tests/test_fault_observability.py::test_dr_claims_match_mutation_summary\n"
    "\n"
    "  RC-ASRT-008:\n"
).encode()
NEW4 = (
    "    regression_tests:\n"
    "      - tests/test_fault_observability.py::test_dr_claims_match_mutation_summary\n"
    "      - tests/test_fault_observability.py::test_f12_is_only_observable_in_the_llm_mode\n"
    "\n"
    "  RC-ASRT-008:\n"
).encode()
assert d.count(OLD4) == 1, f"OLD4 命中 {d.count(OLD4)} 次"
d = d.replace(OLD4, NEW4)

P.write_bytes(d)
print("patched _root_causes.yaml (RC-LIMIT-003, 4 处)")
