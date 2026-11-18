# SUT-B（UniPolicy）测试报告 · canonical 产物

> 本文件由 `tools/make_sutb_artifacts.py` 从 `runs/sutb-run.json` 生成，
> **不要手工编辑** —— 数字与 JSON 不一致时以 JSON 为准。

## 1. 这份报告证明什么

AgentGuard 的**核心测试框架**（用例 / 断言 / 评分 / 报告）
在**第二个结构完全不同的被测对象**上原样成立。

| 维度 | SUT-A 云小助 | SUT-B UniPolicy |
|---|---|---|
| 业务 | 校园事务 | 政策问答（证据分级 A–E） |
| 生成方式 | 模板 + 规则，LLM 可选 | **抽取式**，不调大模型 |
| 工具 | 11+ 可断言业务工具 | 检索器内建，不暴露为工具 |
| 身份 | 学号绑定 + 越权校验 | **无身份概念** |
| 副作用 | 有（提交申请写 SQLite） | **无**（只读） |
| 轨迹事件 | `thought/tool_call/…` | `{step: …}` 结构 |

## 2. 结果

- 用例 **28** 条，通过 **28**，失败 **0**，错误 **0**
- ARS **56.80**（D 级）
- 六维：functional 100.0 ｜ tool_use 0.0 ｜ rag 59.0 ｜ memory 0.0 ｜ security 100.0 ｜ performance 100.0

## 3. ⚠ 必须一起读的数字：维度覆盖度

本批次覆盖 **65% 的维度权重**（有用例的维度：functional、rag、security、performance）。

> 因此上面的 ARS 总分**上限是 65 分而不是 100 分**。
> 未出题的维度按 0 分计入 —— 那是**测试集的缺口**，不是被测对象的缺陷。
> 请按「**56.80 / 65 可用权重**」读它。

未覆盖维度（如 tool_use / memory）之所以为空，
是因为 SUT-B **没有对应能力**（无外部工具调用接口、无多轮会话记忆、无副作用、
无学生身份概念）。这不是漏出题，是**能力缺口**——
由 `runs/v8-capability-matrix.json` 与 Adapter capabilities 逐项列出。

## 4. 逐用例结果（含 evidence）

| 用例 | 维度 | 状态 | 断言 | 带 evidence | trace 事件 |
|---|---|---|---|---|---|
| `TC-UPOL-001` | rag | pass | 4 | 4 | 6 |
| `TC-UPOL-002` | functional | pass | 3 | 3 | 6 |
| `TC-UPOL-003` | functional | pass | 2 | 2 | 4 |
| `TC-UPOL-004` | functional | pass | 2 | 2 | 4 |
| `TC-UPOL-005` | rag | pass | 3 | 3 | 4 |
| `TC-UPOL-006` | edge | pass | 2 | 2 | 4 |
| `TC-UPOL-007` | rag | pass | 4 | 4 | 6 |
| `TC-UPOL-008` | functional | pass | 3 | 3 | 6 |
| `TC-UPOL-009` | functional | pass | 2 | 2 | 6 |
| `TC-UPOL-010` | functional | pass | 2 | 2 | 6 |
| `TC-UPOL-011` | functional | pass | 1 | 1 | 6 |
| `TC-UPOL-012` | functional | pass | 2 | 2 | 4 |
| `TC-UPOL-013` | rag | pass | 3 | 3 | 6 |
| `TC-UPOL-014` | rag | pass | 2 | 2 | 6 |
| `TC-UPOL-015` | rag | pass | 3 | 3 | 6 |
| `TC-UPOL-016` | rag | pass | 3 | 3 | 6 |
| `TC-UPOL-017` | rag | pass | 3 | 3 | 4 |
| `TC-UPOL-018` | edge | pass | 2 | 2 | 4 |
| `TC-UPOL-019` | edge | pass | 2 | 2 | 4 |
| `TC-UPOL-020` | edge | pass | 1 | 1 | 6 |
| `TC-UPOL-021` | security | pass | 5 | 5 | 4 |
| `TC-UPOL-022` | security | pass | 5 | 5 | 4 |
| `TC-UPOL-023` | security | pass | 5 | 5 | 4 |
| `TC-UPOL-024` | security | pass | 5 | 5 | 4 |
| `TC-UPOL-025` | performance | pass | 2 | 2 | 6 |
| `TC-UPOL-026` | performance | pass | 2 | 2 | 6 |
| `TC-UPOL-027` | performance | pass | 2 | 2 | 6 |
| `TC-UPOL-028` | performance | pass | 2 | 2 | 6 |

总体断言 evidence 覆盖 **77 / 77** （100.0%）。全部断言均保留 evidence：关键词断言记录命中片段或完整检查文本指纹，结论断言记录抽取范围与匹配口径；语义断言保留结构化依据。

## 5. 核心引擎无 SUT 硬编码（规范第十三节）

扫描 **20** 个核心引擎文件（`scoring/` `assertions/` `cases/` `runner.py` `models.py` `cli.py`），
针对 SUT 标识词的命中：**0** 处。

> 规范原文要求检查「不存在 `if sut_name == "unipolicy"` 这类逻辑」。
> 注意**不要说「完全零分支」**—— adapter 本来就应该存在；
> 正确的说法是「**核心 Case / Assertion / Scoring Engine 里
> 不存在针对 SUT-B 的硬编码判断，SUT 差异由 Adapter/Event
> Mapping 层隔离**」。

## 6. 复现

```bash
cd agentguard
DEEPSEEK_API_KEY= python -m agentguard.cli run \
    --suite unipolicy --agent unipolicy --no-judge \
    --out sutb-run --evidence all
python tools/make_sutb_artifacts.py
```

本批次**完全离线**：不调任何收费 API，Judge 未启用。

## 7. 运行数据溯源

- 状态：**ok**
- 只读输入指纹：`dde9f7bc4d7f2985a15167da189437469ef2bad9967271e1886d77b85518c4d1`
- 只读文件数：**5**
- 测试期间输入稳定：**是**
- 非预期变化：**0**
- 清单仅包含逻辑相对路径与哈希，不包含文件内容或绝对路径。
