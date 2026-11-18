# RAG 指标可测性修复与验证记录（2026-11-04）

## 范围

这次修复针对 RAG faithfulness 的证据范围：版本沿革问题由 `query_revision_chain` 提供答案依据，但旧指标只检查 `search_regulations` 检索条款，导致 TC-RAG-003 被错误标成未测。修复把成功、非空且答案可见的版本链工具结果只加入 faithfulness 证据；recall/precision 仍只根据检索结果和显式 gold 计算，没有补造标签。

## 当前运行与结果

- 完整证据健康运行：[`runs/contest-20261104-ragchainfaith-safe.json`](../runs/contest-20261104-ragchainfaith-safe.json)，run_id `c52fd15bd10d`，`evidence_policy=all`，192/192 通过。
- 源代码提交：`ce67172d889100bfbe531ec15cccd3a71a14db9b`；工作区标记为 dirty，运行保留完整 source/config/corpus 指纹。语料为 1,440 个文件、7,457 个 chunks。
- 独立 provenance 核验为 `ok`：27 项比对、12 项运行区间/现场字段按设计跳过；本次变异健康档及 F01–F15 共 16 个 run-level 产物也全部核验为 `ok`。
- 外部 LLM/Judge 未启用；运行时 `DEEPSEEK_API_KEY` 置空。

| 指标 | 可测数 | 可测样本均值 | 解释 |
|---|---:|---:|---|
| context recall | 18/22 | 1.0000 | 18 个 gold 用例全部可测；4 个非 gold 用例保留未测 |
| context precision | 18/22 | 1.0000 | 使用 answer-grade 最终上下文和显式正负标签 |
| faithfulness | 22/22 | 1.0000 | 检查可验证数值/条号是否由同一证据项支持，不等于完整语义蕴含 |
| answer relevance | 22/22 | 0.5327 | 字符 bigram 词面代理，不纳入 RAG 复合分或 ARS |

recall/precision 保持未测的四例是 TC-RAG-003（版本沿革查询，没有适用的搜索 gold）、TC-RAG-005（语料没有成绩复核截止日期）、TC-RAG-021 与 TC-RAG-027（来源只有标题、不能从标题推断正文）。不把这些情况改成 0 分或满分，也不虚构 gold。

TC-RAG-003 的答案中，当前文号与生效日期由成功的 `query_revision_chain#3` 返回结果支持；回归还确认伪造年份无法得到支持、空结果和错误结果保持无证据。该证据不会进入 recall/precision，也不会扩大到未成功或不可见的工具输出。

## 原始检索候选和盲审

完整 trace 重建出 164 行（163 个去重候选 + 1 行未检索状态），21/22 个用例观察到 `search_regulations` 结果，163/163 个候选均匹配语料定位信息。原始候选 precision 只有 3/22 个用例具备完整正负标签，均值 0.3889；这是局部样本诊断，不代表整池 precision。

新候选表为 [`contest-20261104-ragchainfaith-safe-ragtrace-candidates.csv`](../runs/contest-20261104-ragchainfaith-safe-ragtrace-candidates.csv)。与 2026-11-03 版本逐字段对比，除来源 run id 外其余内容完全相同。新生成的 82 条盲审队列（76 条未标注、6 条旧标签待核）与旧队列的全部题目、正文、review key 逐行完全一致；未合并或代填标签。字段对照、候选 SHA 与 queue 标签空白状态记录于[机器可读审计](contest-20261104-ragtrace-refresh-audit.json)。当前 RAG 口径和标注限制详见[指标证据文档 §11](RAG指标口径与证据.md)。

## 回归与其他质量证据

- RAG 指标/聚合专项回归：53 项通过；版本链证据回归覆盖支持、伪造年份、空结果、错误结果。
- 完整 AgentGuard pytest：609 项收集，608 passed、1 条 `.env` 条件跳过、0 failed；测试在核对后的 C 盘快照运行，`DEEPSEEK_API_KEY` 置空。
- SUT-B canonical gate：12 项通过；8/8 个固定场景通过，23/23 条断言带 evidence。
- 当前健康评分：192/192，ARS 100.00（本地确定性档）；F01–F15 变异检出 14/15，适用故障 14/14、FPR 0%、维度覆盖 7/7。

## 未覆盖范围

本结果不能证明自然语言语义蕴含、在线 LLM/Judge 稳定性或真人盲评质量。faithfulness 仍是数值/条号同证据词面支持规则，answer relevance 仍是词面代理。原始候选中 82 项仍待盲审，且当前完整候选 precision 只有 3/22 个用例可测。公网上线容量与生产负载也未由本次评估证明。
