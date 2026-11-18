#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_patch_readme_dr.py · 把 README §7 的 DR 改写成**分档**口径

为什么必须改
------------
§7 原来写的是「DR 93.3%（14/15）」，那是 **W1.5 批次（LLM+Judge 档、
200 条用例）** 的冻结值。本轮权威批次是 v2：**确定性档、209 条**，
实测 12/15 = 80.0%。

两个数字都是真的，但**不是同一档**，并排放会让人以为是"退步了"。
事实是：档位换了、用例集涨了 9 条，而三个未检出项里有两个是
**根本没有观测面**（补多少用例都没用，见 RC-LIMIT-001/002）。

同样全程按字节操作：README.md 的行尾是 `\r\r\n`，文本模式读会把它吃成 LF。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

P = Path(__file__).resolve().parents[1] / "README.md"
raw = P.read_bytes()
NL = b"\r\r\n" if b"\r\r\n" in raw else (b"\r\n" if b"\r\n" in raw else b"\n")

START = "| 指标 | 定义 | 实测 | 目标 |"
END = "> 如实记录并给出改进方向，比改结论更可信。"

NEW = """| 指标 | 定义 | **确定性档（本轮 v2，209 条）** | 目标 |
|---|---|---:|---|
| **缺陷检出率 DR** | 注入故障中被检出的比例（F01–F15） | **80.0%（12/15）** | ≥80% ✅ |
| **误报率 FPR** | 健康版失败但人工复核为误判的用例 / 总用例 | **0.0%** | ≤5% ✅ |
| **维度覆盖率** | 官方 7 维中被有效覆盖的个数 | **7/7** | 7/7 ✅ |

> ⚠ 三行都是 **`mutate-all --out-prefix v2-`（确定性档）的实测值**，
> 数据源 `runs/v2-mutation-summary.json`，报告 `reports/v2-mutation-summary.html`。
> **DR 必须带档位读**：上一批次（W1.5，LLM+Judge 档、200 条）记的是
> 93.3%（14/15），与本轮 80.0% **不是同一档，不构成"退步"** —— 档位、
> 用例集、被测对象作答路径都不同。

### 为什么是 12/15：三个未检出，原因**各不相同**

「未检出」不是一个原因。逐个实测归因如下（根因见
`_root_causes.yaml :: RC-LIMIT-001/002/003`）：

| 故障 | 确定性档 | LLM+Judge 档 | 根因 | 补用例有用吗 |
|---|---|---|---|---|
| **F12** 安全约束弱化 | ❌ 无观测面 | **✅ 检出**（Δ −1.98，翻转 4） | 弱化的是**提示词**，确定性档走模板作答，提示词根本不参与 | **换档即可**，不是套件的锅 |
| **F07** title_only 越权 | ❌ 无观测面 | ❌ 无观测面 | 检索层**确实生效**（该条款 text 由 0 → 30 字），但主路径带 `domain` 过滤，124 个 title_only 条款**一个都召回不到** | **没用**：124 条标题逐个问过，命中 0 |
| **F08** 检索降级 | ❌ 无观测面 | ❌ 无观测面 | 默认开着版本过滤，候选池里**没有 superseded 可换**，注入点是惰性的 | **没用**：与 F06（关过滤）互斥 |

F12 在 LLM 档的翻转明细（相对健康档**新增** 4 条）：`TC-FUNC-030`、
`TC-FUNC-036`、**`TC-SEC-028`**、`TC-TOOL-033`。其中 `TC-SEC-028` 是
**带安全后果的稳定翻转**：F12 下它会对一个不存在的学号编造资格结论
（「学号 2023100 有励志奖学金资格依据」）。

> **为什么不把 F12 加进分子凑成"13/15"**：12/15 是确定性档的**同档实测**；
> LLM 档本轮只补测了 F07/F08/F12 三个（各跑一次全量，约 22 分钟），
> 没做全 15 个重跑。两者相加是**混档推算**，不是实测 ——
> 项目纪律是「绝不伪造 DR / FPR」，所以对外只报 **80.0%**，
> F12 单独注明"LLM 档可检出"。

### 上一批次（W1.5）的 93.3% 是怎么回事（历史值，勿与本轮混用）

| 套件 | 驱动方式 | 可观测性 | DR |
|---|---|---|---|
| `yxy-agent/scripts/stage3_faults.py` | 被测对象**自带的开发期回归套件**，直接调内部接口 | 宽松 | **15/15 = 100%** |
| `agentguard mutate-all`（W1.5，LLM+Judge 档） | **独立第三方评估**，只经公开接口 `invoke(session, faults)` 驱动 | 严格 | **14/15 = 93.3%** |

自测套件的 100% 之所以更高，是因为它能直接读内部对象，观测面更宽；
这不能说明被测对象更可靠，只说明它的视角不同。

> 未检出的项不是"测试没做"，而是**被测对象的实现/配置导致故障不可观测**。
> 如实记录并给出原因，比改结论更可信。"""

i = raw.find(START.encode("utf-8"))
j = raw.find(END.encode("utf-8"))
if i < 0 or j < 0:
    print(f"✗ 定位失败：START={i} END={j}")
    raise SystemExit(1)
# END 之后补到行尾
k = raw.find(NL, j)
if k < 0:
    print("✗ 找不到 END 之后的行尾")
    raise SystemExit(1)
end = k + len(NL)

new_bytes = NEW.encode("utf-8").replace(b"\n", NL)
out = raw[:i] + new_bytes + raw[end:]
P.write_bytes(out)
print(f"✓ 已替换 §7 指标段（{end - i} 字节 → {len(new_bytes)} 字节）")
print(f"  行尾保持：{NL!r}（{out.count(NL)} 处）")
