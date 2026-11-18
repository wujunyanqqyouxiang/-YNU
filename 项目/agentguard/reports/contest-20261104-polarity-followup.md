# RAG 忠实度显式否定冲突补测（2026-11-04）

## 发现与修复

原规则检查回答中的数字或条号是否出现在同一条召回证据里，但不检查它附近的断言极性。复现用例中，证据说“奖励标准为每生每年6000元”，回答说“奖励标准不是6000元”，旧规则仍给 1.0。新增回归先在旧实现上失败，确认了这个误支持。

当前规则额外比较硬 token 附近的明确否定标记。若回答与来源在数值/条号处的直接肯定或否定相反，断言记为 `polarity_mismatch`，并在 `claim_breakdown.polarity_conflicts` 保留 token、两侧极性和证据 ID。相同的明确否定仍可通过；“不低于/不超过”等边界表达不被当成否定；远离硬 token 的其它否定不会污染该断言。

这仍是可解释的规则代理，不是自然语言语义蕴含模型。该规则没有推断比较范围、条件关系、代词指向或更复杂的转述；报告继续把这些范围标为未验证。

## 回归与新证据

- 新增 7 个回归场景：直接否定数字、否定条号、数字后置否定、来源与回答都否定、两个边界表达，以及远离事实的否定。
- RAG metrics 与聚合定向回归：60 项通过。完整 `python -m pytest -q` 在与公开包相同的隔离代码副本中退出码为 0；未调用在线模型或 Judge。
- 新全证据健康运行：`runs/contest-20261104-polarity-evidence.json`，run_id `7105a33008fe`，192/192 通过。确定性 ARS 100.00。该正常集没有直接极性冲突回答，因此原有 RAG 汇总保持：context recall 18/22、context precision 18/22、faithfulness 22/22（硬 token + 明确极性规则）、answer relevance 0.5327（字符 bigram 词面代理）。
- 与上一批全证据运行相比，22 个 RAG 用例的回答与检索工具结果逐项相同；163 个候选的非 `source_run_id` 字段相同。新的盲审队列与旧队列字节一致：82 行，标签仍为 0。
- 新批次 `contest-20261104-polarity-` 的 F01–F15：14/15 检出，14/14 适用故障检出，FPR 0%，维度覆盖 7/7。F12 仍只改系统提示词，在确定性模式下不可观测，不计作漏检或在线安全结论。
- 健康运行、全证据运行和 F01–F15 共 17 份 run-level provenance 全部 `ok`，每份 27 项比对、12 项现场/运行区间字段按设计跳过。
- SUT-B `runs/sutb-run.json` 已按新 AgentGuard 源码指纹重跑，避免保留过期产物。

## 复现与边界

在 `agentguard/` 下运行：

```powershell
$env:DEEPSEEK_API_KEY = ""
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --out contest-20261104-polarity-evidence --workers 1 --no-judge --evidence all
python tools/verify_provenance.py --run contest-20261104-polarity-evidence contest-20261104-polarity-healthy contest-20261104-polarity-F01 contest-20261104-polarity-F02 contest-20261104-polarity-F03 contest-20261104-polarity-F04 contest-20261104-polarity-F05 contest-20261104-polarity-F06 contest-20261104-polarity-F07 contest-20261104-polarity-F08 contest-20261104-polarity-F09 contest-20261104-polarity-F10 contest-20261104-polarity-F11 contest-20261104-polarity-F12 contest-20261104-polarity-F13 contest-20261104-polarity-F14 contest-20261104-polarity-F15
```

F 盘工作区恢复后，完整 pytest 回归进度到达 100%：618 项收集，617 通过、1 项因可选 API 密钥为空而条件跳过、0 失败；RAG metrics、聚合和变异门禁定向回归共 66 项，退出码 0。F 盘重新核验的 17 个 run-level provenance 全部为 `ok`。本轮没有调用在线 LLM/Judge。22/22 规则分不代表语义准确率；82 条盲审标签仍为空，一般语义蕴含、在线模型稳定性和生产规模能力仍需独立验证。
