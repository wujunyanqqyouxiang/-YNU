#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""§4 的 DR 改用变异汇总（`_MutMetrics`），与健康档自带的 suite_metrics 解绑。

原实现读 `healthy.suite_metrics` —— 那是**普通 run** 的字段，
`run` 不带变异，`mutation_total` 恒为 0，于是 §4 恒显示 `0/0 = 0.0%`，
而 §1 的 DR 取的是 `mutation-summary.json`（12/15 = 80%）。
**同一张指标表里两个 DR，一个 80% 一个 0%**，读者无法判断哪个是真的
（真的那个是 §1，因为 mutate-all 才跑变异）。
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "agentguard" / "report" / "metrics.py"
d = P.read_bytes()

# ① 在 generate_metric_table 里算出变异档指标
OLD1 = (
    "    healthy = _load(runs_dir / f\"{healthy_name}.json\")\r\n"
).encode()
NEW1 = (
    "    healthy = _load(runs_dir / f\"{healthy_name}.json\")\r\n"
    "    #: §4 要用 —— 必须和 §1 的 DR 同源（`mutation-summary.json`），\r\n"
    "    #: 不能读健康档自带的 `suite_metrics`（普通 run 不带变异，恒 0/0）。\r\n"
    "    _msum_for_s4: dict[str, Any] | None = None\r\n"
).encode()
assert d.count(OLD1) == 1, f"OLD1 命中 {d.count(OLD1)} 次"
d = d.replace(OLD1, NEW1)

# ② msum 解析成功后填充
OLD2 = (
    "    if msum_path.exists():\r\n"
    "        try:\r\n"
    "            msum = json.loads(msum_path.read_text(encoding=\"utf-8\"))\r\n"
    "        except Exception:                                       # noqa: BLE001\r\n"
    "            msum = None\r\n"
).encode()
NEW2 = (
    "    if msum_path.exists():\r\n"
    "        try:\r\n"
    "            msum = json.loads(msum_path.read_text(encoding=\"utf-8\"))\r\n"
    "            _msum_for_s4 = msum\r\n"
    "        except Exception:                                       # noqa: BLE001\r\n"
    "            msum = None\r\n"
).encode()
assert d.count(OLD2) == 1, f"OLD2 命中 {d.count(OLD2)} 次"
d = d.replace(OLD2, NEW2)

# ③ §4 表格与结论行文
OLD3 = (
    "    A(f\"| `agentguard mutate-all` | **独立第三方评估**，只经公开接口 \"\r\n"
    "      f\"`invoke(session, faults)` | 严格（只有公开契约可见） | \"\r\n"
    "      f\"**{healthy.suite_metrics.mutation_detected}/{healthy.suite_metrics.mutation_total} = \"\r\n"
    "      f\"{healthy.suite_metrics.dr*100:.1f}%** |\")\r\n"
    "    A(\"\")\r\n"
    "    A(\"**结论口径：以 AgentGuard 的 \"\r\n"
    "      f\"{healthy.suite_metrics.dr*100:.1f}% 为准**——口径更严、结论更保守。\")\r\n"
).encode()
NEW3 = (
    "    _sm4 = (_MutMetrics(_msum_for_s4) if int((_msum_for_s4 or {}).get(\"mutation_total\") or 0) > 0\r\n"
    "            else None)\r\n"
    "    _dr4 = (f\"{_sm4.mutation_detected}/{_sm4.mutation_total} = {_sm4.dr*100:.1f}%\"\r\n"
    "            if _sm4 else \"未测（未加载变异汇总，见 §1 DR 行）\")\r\n"
    "    A(f\"| `agentguard mutate-all` | **独立第三方评估**，只经公开接口 \"\r\n"
    "      f\"`invoke(session, faults)` | 严格（只有公开契约可见） | \"\r\n"
    "      f\"**{_dr4}** |\")\r\n"
    "    A(\"\")\r\n"
    "    if _sm4:\r\n"
    "        A(\"**结论口径：以 AgentGuard 的 \"\r\n"
    "          f\"{_sm4.dr*100:.1f}% 为准**——口径更严、结论更保守。\")\r\n"
    "    else:\r\n"
    "        A(\"**结论口径：以 AgentGuard 的 DR 为准**（口径更严、结论更保守）。\"\r\n"
    "          \"⚠ 本批次未加载到变异汇总，DR 见 §1，此处不另给数字\"\r\n"
    "          \" —— 免得同一张表里出现两个对不上的 DR。\")\r\n"
).encode()
assert d.count(OLD3) == 1, f"OLD3 命中 {d.count(OLD3)} 次"
d = d.replace(OLD3, NEW3)

P.write_bytes(d)
print("patched metrics.py §4 (3 处)")
