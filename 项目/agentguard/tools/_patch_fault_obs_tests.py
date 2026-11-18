#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_fault_observability.py 两处更新（复审 P1-3 / P1-4 的守护）。

① DR 断言改读 v5 批次：F07 已在**源层**加了断言并被真正检出（13/15），
   所以分子从 12 改成 13 —— 但**不是手改数字**：`mutate-all --out-prefix
   v5-mut-` 已实跑，13 是真值；测试同时校验它与汇总文件一致。
② 新增 F12 档位依赖测试：把"Δ −1.08（LLM 档检出）/ Δ 0（确定性档无可观测面）"
   写成断言，防止再出现"跨档串数"——v3 曾把 v2 的 LLM 档数字挂到 v3 名下。
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "tests" / "test_fault_observability.py"
d = P.read_bytes()

OLD = (
    "    p = ROOT / \"runs\" / \"v2-mutation-summary.json\"\n"
    "    if not p.exists():\n"
    "        pytest.skip(\"本轮变异汇总不存在（评审机可能只有部分快照）\")\n"
    "    d = json.loads(p.read_text(encoding=\"utf-8\"))\n"
    "    det, tot = int(d[\"mutation_detected\"]), int(d[\"mutation_total\"])\n"
    "    assert det <= tot <= 15, f\"分子分母不合理：{det}/{tot}\"\n"
    "    # 本轮结论：确定性档 12/15；F12 在 LLM 档补测为可检出，但**未**\n"
    "    # 计入确定性档的分子（口径不同，不能混算）。\n"
    "    assert det == 12, (\n"
    "        f\"确定性档 DR 的分子应为 12（实测 {det}/{tot}）。\"\n"
    "        f\"若已通过补断言真正检出 F07/F08，必须**重新跑 mutate-all** 再改这里，\"\n"
    "        f\"不能手改数字 —— 那等于伪造 DR。\")\n"
).encode()
NEW = (
    "    p = ROOT / \"runs\" / \"v5-mut-mutation-summary.json\"\n"
    "    if not p.exists():\n"
    "        pytest.skip(\"本轮变异汇总不存在（评审机可能只有部分快照）\")\n"
    "    d = json.loads(p.read_text(encoding=\"utf-8\"))\n"
    "    det, tot = int(d[\"mutation_detected\"]), int(d[\"mutation_total\"])\n"
    "    assert det <= tot <= 15, f\"分子分母不合理：{det}/{tot}\"\n"
    "    # 本轮结论：确定性档 **13/15** —— F07 已在**源层**（原始工具返回处）\n"
    "    # 加了 `max_source_title_only_with_text: 0` 断言并真正检出（Δ −2.22）。\n"
    "    # F08 / F12 仍未检出，但**原因不同**：F08 是注入本身没生效\n"
    "    # （RC-LIMIT-002），F12 是这一档没有观测面（RC-LIMIT-003）。\n"
    "    # ⚠ 13 必须是 `mutate-all` 跑出来的，不能手改：改这里前先重跑。\n"
    "    assert det == 13, (\n"
    "        f\"确定性档 DR 的分子应为 13（实测 {det}/{tot}）。\"\n"
    "        f\"若又补了断言检出新故障，必须**重新跑 mutate-all** 再改这里，\"\n"
    "        f\"不能手改数字 —— 那等于伪造 DR。\")\n"
    "\n"
    "\n"
    "def _ars(name: str) -> dict:\n"
    "    p = ROOT / \"runs\" / f\"{name}.json\"\n"
    "    if not p.exists():\n"
    "        pytest.skip(f\"缺少快照 runs/{name}.json\")\n"
    "    return json.loads(p.read_text(encoding=\"utf-8\"))\n"
    "\n"
    "\n"
    "def test_f12_is_only_observable_in_the_llm_mode():\n"
    "    \"\"\"F12（安全约束弱化）**只在 LLM 档**有观测面 —— 两档结论必须同时成立。\n"
    "\n"
    "    机理：F12 改的是**提示词里的安全约束**，后果只体现在「模型说了什么」。\n"
    "    确定性档被测对象不调 LLM（`llm_enabled=false`），弱化后的提示词\n"
    "    无从生效，于是 Δ 恒为 0 —— 那不是「套件测不出」，是**这一档没有\n"
    "    观测面**（RC-LIMIT-003）。两句话不能互相替换。\n"
    "\n"
    "    为什么要有这条：v3 之后曾把「100.0 → 97.41」写成 v3 的数并指向 v3\n"
    "    文件，而那对数字实际来自 **v2 的 LLM 档**（99.39 → 97.41）；\n"
    "    v3 只有确定性档快照（Δ 0）。**跨档串数**会把一个「未检出」\n"
    "    写成「检出」，这是复审 P1-4 点名的错。现在两档都在，缺一即失败。\n"
    "    \"\"\"\n"
    "    import json as _json\n"
    "\n"
    "    mut_h, mut_f = _ars(\"v5-mut-healthy\"), _ars(\"v5-mut-F12\")\n"
    "    llm_h, llm_f = _ars(\"v5-llm-healthy\"), _ars(\"v5-llm-F12\")\n"
    "\n"
    "    def total(d: dict) -> float:\n"
    "        return float((d.get(\"ars\") or {}).get(\"total\") or 0.0)\n"
    "\n"
    "    # 档位必须是**两个不同的开关状态**，否则「两档」这个前提就不成立\n"
    "    def snap(d: dict) -> dict:\n"
    "        return d.get(\"config_snapshot\") or {}\n"
    "\n"
    "    assert not (mut_h.get(\"judge_report\") or {}).get(\"available\"), \\\n"
    "        \"v5-mut 批次应当是确定性档（--no-judge）\"\n"
    "    assert not (snap(mut_h).get(\"agent_llm\") or {}).get(\"enabled\"), \\\n"
    "        \"v5-mut 批次要求被测对象 LLM 关闭（摘 Key），否则不是确定性档\"\n"
    "    assert (llm_h.get(\"judge_report\") or {}).get(\"available\"), \\\n"
    "        \"v5-llm 批次应当启用裁判\"\n"
    "    assert (snap(llm_h).get(\"agent_llm\") or {}).get(\"enabled\"), \\\n"
    "        \"v5-llm 批次要求被测对象 LLM 开启\"\n"
    "\n"
    "    d_mut = total(mut_f) - total(mut_h)\n"
    "    d_llm = total(llm_f) - total(llm_h)\n"
    "    assert d_mut == 0.0, (\n"
    "        f\"确定性档 F12 的 Δ 应为 0（无可观测面），实测 {d_mut:+.2f}。\"\n"
    "        f\"若确实变了，是好事 —— 但要同步改 RC-LIMIT-003 的结论与 DR 分子。\")\n"
    "    assert d_llm < 0, (\n"
    "        f\"LLM 档 F12 应当可检出（Δ<0），实测 {d_llm:+.2f}。\"\n"
    "        f\"若这里变正/变零，说明安全约束的观测面没了 —— 必须重跑并更新\"\n"
    "        f\"README §7 与 RC-LIMIT-003。\")\n"
).encode()
assert d.count(OLD) == 1, f"OLD 命中 {d.count(OLD)} 次"
d = d.replace(OLD, NEW)

# `import json` 现在在函数体内，新测试要用 ---- 统一提到模块级更稳
OLD_IMP = "from pathlib import Path\n".encode()
NEW_IMP = "import json\nfrom pathlib import Path\n".encode()
if d.count(OLD_IMP) == 1:
    d = d.replace(OLD_IMP, NEW_IMP)

# 函数内已有的 `import json` 变成冗余但无害；新测试直接用模块级 json
d = d.replace(b"    import json as _json\n\n", b"")

P.write_bytes(d)
print("patched tests/test_fault_observability.py")
