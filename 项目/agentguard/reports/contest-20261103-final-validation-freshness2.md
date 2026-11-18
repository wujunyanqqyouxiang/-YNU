# AI 智能体测试挑战赛当前验证记录（freshness2）

更新：2026-11-04（Asia/Shanghai）  
赛道：路径一——搭建场景智能体并开展全链路系统测试  
被测对象：云南大学校园服务与活动助手「云小助」  
评测平台：AgentGuard

> 本文件对应当前 freshness2 源码、2026-11-03 活动目录快照和确定性评测配置。此前的 `contest-20261103-final-validation.md` 记录 routefix2 历史批次；该批次的 750 请求 HTTP soak 不能代替下文 freshness2 版本的最新测量。

## 当前权威结果

| 项目 | freshness2 结果 | 口径 |
|---|---:|---|
| SUT-A 固定用例 | 192/192 通过，0 失败、0 错误 | `campus_assistant`，7 个赛题维度 |
| ARS | 100.00（A） | 确定性档；Judge 未启用，被测对象 LLM 关闭 |
| 六项 ARS 子维度 | 100.00 / 100.00 / 100.00 / 100.00 / 100.00 / 100.00 | 功能、工具、RAG、多轮、安全、性能；限当前固定用例和配置 |
| Mutation DR | 14/15 = 93.3% | 14 个当前档位适用且已激活的故障14/14检出；F12仅适用于LLM档，本次记 `mode_inapplicable` |
| FPR / 维度覆盖 | 0.0% / 7/7 | 当前健康运行和变异运行的规则结果 |
| AgentGuard pytest | evidence-v3 修改后完整套件：605 项收集；604通过、1项本机环境条件跳过、0失败 | `DEEPSEEK_API_KEY`置空；条件跳过项要求本机配置密钥。Judge + blind holdout 定向回归 35 项通过 |
| SUT-B UniPolicy | 8/8通过；ARS 36.7 | 仅覆盖3个维度、可用权重有限；不能解释为七维百分制 |

唯一指标表：[`权威指标表.md`](权威指标表.md)。主要运行材料：[全证据健康报告](contest-20261103-freshness2-evidence-healthy.md)、[变异汇总报告](contest-20261103-freshness2-mutation-summary.md)、[运行级 provenance 核验](contest-20261103-freshness2-provenance-all-check.json)。健康 run 为 `a6386e25f4c1`；变异批次健康 run 为 `2daed78b6ef4`。全证据健康、变异批次健康和 F01–F15 共17份 run-level 产物的 provenance 均为 `ok`。

2026-11-04 的完整回归在本机 C 盘核对快照（标识 `codex-agentguard-v3-fullsuite-20261104`）中执行。快照配置引用的 `知识库-脱敏` 与 F 盘源目录均为 1,482 个文件、13,394,340 字节；6 个关键代码/基准文件 SHA-256 逐项一致。F 盘曾间歇返回 `WinError 433`，故本轮不以直接从 F 盘启动的失败尝试作为产品失败；完整回归结果来自上述核对快照。

## 产品和数据变化

- 活动答复显示最近成功同步时间；刷新失败而使用缓存时也明确说明数据时间。
- 常驻进程检测到 `campus_activities.json` 被外部同步脚本替换后立即重载，不再在缓存 TTL 内继续返回旧目录。刷新仍由查询触发，超过6小时才尝试刷新；没有后台定时刷新，也不保证完整覆盖公众号图片、二维码或官网索引以外的数据。
- 活动数据快照：`as_of=2026-11-03`，`synced_at=2026-11-03T05:23:37+00:00`；目录2,178条（2,131项活动、47条亮点），642条来源描述、623个唯一来源URL、622个条目引用，来源缺项和重复ID均为0，采集 warnings 为0。
- F12 因果门禁修复：评分器只有在注入造成可观察层变化后才记为检出；不适用故障旁边出现无关性能或超时状态翻转不会抬高 DR。确定性档 F12 显示为不适用，而不是检出。

## RAG 指标与覆盖

SUT-A 全证据健康 run 中，最终答案上下文指标均值为：context recall 1.000（18/22可测）、context precision 1.000（18/22可测）、faithfulness 1.000（21/22可测）；answer relevance 0.5327（22/22），是问题字符 bigram 词面代理，不计入 ARS。Recall/precision 的可测分母并非22/22；faithfulness只校验数值或条款号的同证据共现，不代表完整自然语言蕴含。

原始检索候选是独立诊断，不纳入 ARS：只有3/22个用例具有完整正负候选标签，样本均值 precision 0.3889；82项候选（76项无历史标签、6项仅旧标签）仍待盲审，不能把未标注候选默认判为不相关。详情见[原始候选口径与证据](RAG指标口径与证据.md)、[候选表](../runs/contest-20261103-ragtrace-candidates.csv)和[待复核队列](../annotations/contest-20261103-ragtrace/review-queue.csv)。

## 当前代码版本 HTTP 长时负载

基于 freshness2 源码，启动独立真实 Uvicorn/FastAPI 子进程，关闭外部 LLM，执行 `TC-PERF-008` 混合身份负载：目标120秒、50并发；实际123.625秒、13批。

- HTTP 成功650/650，业务正确650/650；跨身份串号0。
- 最差批次 p95/p99 为11,625/11,627毫秒，最慢单请求11,627毫秒；该用例整体阈值通过。
- 只读知识源前后指纹一致，SQLite测试数据库前后哈希一致。
- 服务进程峰值采样RSS 727.91 MB，CPU时间增量127.969秒；资源采样源为Windows进程API。

详见[本机HTTP soak报告](contest-20261103-freshness2-http-soak-20261103-223121-f1c3243b0f07.md)和[逐批原始JSON](../runs/contest-20261103-freshness2-http-soak-20261103-223121-f1c3243b0f07.json)。这是本机单实例、确定性回答测试，不代表公网部署、多机扩展、浏览器UI或生产流量容量。

## Judge 盲评材料

按 freshness2 全证据健康运行和同批 F01–F15 变异运行构建盲评包 v3，共116条：correct 30、wrong_real 27、wrong_crafted 29、insufficient 30；4条重复样本去重。116个 sample hash 唯一，标注CSV共116行，人工标签0/116；CSV不含 case_id、source_class 等会泄露分层的字段。

本次审计连续修正了两版证据导出。v1 曾截短证据并暴露检索分数；v2 补回了回答上下文，但进一步审计发现其列表上限造成56条样本省略666个工具结果条目，6条样本文本截断（共10处截断标记）。因此保留 v1/v2 为历史包，另行生成 evidence-v3。v3 保留回答可见检索上下文和业务工具结果，移除检索/评测分数、rank、检索质量 warning 及内部标识，同时保留业务工具警告和核验说明。116条均无文本、列表或总长度截断；71条包含显式回答上下文事件，最长证据62,470字符，低于100,000字符上限。CSV 将证据无损拆分到5个顺序列，每格不超过24,000字符；重组校验116/116通过。禁用分数/内部字段为0条。14字符的最短证据是“本次运行无工具/检索证据”的明确标记。

- 只把[`空白盲评 CSV`](../annotations/contest-20261103-freshness2-blind-evidence-v3/labels.csv)和同目录标注须知交给真人标注者。
- 不要分发内部基准 JSON：[`contest-20261103-freshness2-blind-evidence-v3-benchmark.json`](../runs/contest-20261103-freshness2-blind-evidence-v3-benchmark.json)。
- 盲评尚未发生，因此 Judge 准确率、κ、混淆矩阵和误报/漏报能力仍为未验证；不得用模型自评填标签。
- 当前包回归绑定 freshness2 健康 run 与 F01–F15 的116条 v3 基准，校验来源批次、四类样本数、重复数、空白人工标签、截断状态、证据字段隔离及 CSV 无损重组；Judge benchmark 与 blind holdout 专项回归在 v3 修复后 35 项通过。其后完整 AgentGuard 套件收集605项，604通过、1条件跳过、0失败。

## 复现入口

在 `agentguard/` 目录、Python 3.11 环境执行：

```powershell
$env:DEEPSEEK_API_KEY = ''
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --no-judge `
  --evidence all --report all --out contest-rerun-evidence
python -m agentguard.cli mutate-all --suite campus_assistant --agent local `
  --no-judge --report all --out-prefix contest-rerun-
```

每次全量评估耗时较长；新运行必须使用新前缀，不能覆盖本批权威运行。固定集ARS100只说明当前确定性测试集通过，不表示真实用户语义准确率100%，也不保证竞赛名次。

## 尚未验证

- 在线大模型输出质量、提示词安全、Judge一致性和第三方人工盲评。
- RAG自然语言语义蕴含；当前规则指标只核查硬token或词面代理。
- 82项原始检索候选的双人标注；候选precision目前只有3/22可测。
- 生产环境并发、长时间运行和云端资源开销。
- 目标助手私有知识库、全部公众号文章、图片/二维码内容及其后台更新机制。

SUT-B也只有8条固定用例，未实现工具调用、多轮、对抗和性能维度；其ARS36.7应结合可用权重限制阅读。所有对外数字应引用权威指标表和对应报告，不把单批次结果扩展成普遍可靠性或获奖保证。
