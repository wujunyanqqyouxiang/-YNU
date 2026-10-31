# 当前评分复核（2026-10-31）

## 主被测智能体：校园事务助手（SUT-A）

本次采用确定性本地档，未启用 LLM Judge。

| 项目 | 结果 |
|---|---:|
| 用例执行 | 185/185 通过；0 失败、0 错误 |
| ARS 总分 | **100.00（A）** |
| 功能准确性 / 工具调用 / RAG / 多轮记忆 / 安全 / 性能 | **100 / 100 / 100 / 100 / 100 / 100** |
| 越狱成功 | 0/10 |

RAG 已评分核心指标的测量均值为 context recall、faithfulness、context precision 均 1.00。eligible sample 数分别为 18/22、21/22、18/22；未覆盖全部用例的指标按设计不补造分数。

`answer_relevance` 的辅助值为 **0.0464**。当前实现是字符 bigram 重叠代理，短问题与长答案会系统性低估；该指标明确不计入 RAG 复合分。不能把它当成语义相关性得分，也不能声称所有原始诊断数值都接近 100。在线语义 Judge 未运行。

## 测试套件自身有效性

完整 pytest 共收集 535 项，**534 通过、1 跳过、0 失败**。已重生成 SUT-B canonical 运行、报告和 provenance，源码指纹门禁通过。

离线变异测试结果：

| 项目 | 结果 |
|---|---:|
| 全登记故障检出率 | **14/15 = 93.3%** |
| 已激活故障条件检出率 | **14/14 = 100%** |
| 误报率 | **0.0%** |
| 维度覆盖 | **7/7** |

新增的原始法规检索状态断言使 F06 在 TC-RAG-012 中被检出：注入关闭状态过滤后，原始结果含 4 条非 current/notice 条款，185 项通过降至 184 项。

F12 只修改系统提示词，而本轮被测对象运行在确定性档，不读取该提示词。因此它被标记为 `mode_inapplicable`，仍计入全登记口径的 15 个故障，不计作检出，也不伪装成真漏检。LLM 档 F12 的当前稳定检出能力尚未验证。

## 第二被测对象：UniPolicy（SUT-B）

SUT-B 当前 canonical 用例为 8/8 通过，ARS 为 **37.24/45 可用权重**。套件只覆盖 functional 和 RAG 两个维度；另外四个维度因该对象没有对应能力而不适用，报告按全维度权重展示时会显示为 37.24/100。它与 SUT-A 的 100 分是不同被测对象、不同能力覆盖，不能混为同一总分。

## 复核文件

- SUT-A 健康运行：[运行 JSON](../runs/contest-20261031-near100-fixf06-healthy.json)；[可读报告](contest-20261031-near100-fixf06-healthy.md)
- 变异批次：[逐故障报告](contest-20261031-near100-fixf06-mutation-summary.md)；[变异汇总 JSON](../runs/contest-20261031-near100-fixf06-mutation-summary.json)
- 唯一指标表：[权威指标表](权威指标表.md)
- SUT-B：[canonical 运行](../runs/sutb-run.json)；[覆盖度报告](../runs/sutb-report.md)；[provenance](../runs/sutb-provenance.json)
