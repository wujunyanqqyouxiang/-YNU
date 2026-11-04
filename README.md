# 云南大学校园智能体与 AgentGuard

本仓库包含校园服务与活动推荐智能体「云小助」，以及面向 2026 年 AI 智能体测试挑战赛的 AgentGuard 全链路评测平台。

## 项目

- [`yxy-agent/`](yxy-agent/)：校园服务与活动推荐智能体，含工具调用、知识检索、活动数据和蒸馏资料。数据范围与来源说明见 [`yxy-agent/README.md`](yxy-agent/README.md)。
- [`agentguard/`](agentguard/)：声明式智能体测试平台，含七维用例、轨迹采集、规则判定、RAG 指标、故障注入与证据报告。参赛结果见[当前批次说明](agentguard/赛题参赛说明-当前批次.md)。

## 当前验证批次（2026-11-05）

- 当前健康回归：192/192 通过，确定性 ARS 100.00（A）；Judge 和被测对象 LLM 均关闭。
- 当前变异测试：14/15 登记故障检出；14/14 适用故障检出；误报率 0%；七维覆盖 7/7。F12 仅适用于 LLM 档，在本批确定性运行中不适用。
- [权威指标表](agentguard/reports/权威指标表.md)、[健康报告](agentguard/reports/contest-20261105-releaseprep-healthy.md)、[全证据 RAG 报告](agentguard/reports/contest-20261105-releaseprep-evidence.md)、[变异报告](agentguard/reports/contest-20261105-releaseprep-mutation-summary.md)与[17 份 provenance 核验](agentguard/reports/contest-20261105-releaseprep-provenance.json)随源码保存在仓库。
- 当前活动目录 `as_of=2026-11-05`，2,176 条记录，SHA-256 `908d787365a5aa5bf8016d5328185fbc6828b20bd4f2bdd3347915dec862be46`。
- 当前已验收参赛包为 rev42，SHA-256 d44c2f7292cd59e5f13c608fa03d5abb549494e5559e93a8800c720a612e3558。GitHub 中的 ZIP 按 .part001–.part007 分卷保存；运行 powershell -ExecutionPolicy Bypass -File dist/assemble-rev42.ps1 可合并并校验，[分卷说明与验收记录](docs/参赛包验收-20261105-rev42.md)列有复原方式。

## 结果边界

ARS 100.00 是固定套件在本地确定性模式下的规则判分，不代表语义准确率 100%，也不保证比赛名次。RAG 的 answer relevance 是字符 bigram 词面代理，原始候选 precision 诊断只覆盖 4/22 个完整标注用例；78 条人工盲审队列尚未标注。在线 Judge 尚无有效语义结果，公众号正文、二维码和报名状态也不是全部核实。详情和复现方法见[当前批次说明](agentguard/赛题参赛说明-当前批次.md)及[权威指标表](agentguard/reports/权威指标表.md)。

## 配置与数据

API 密钥仅通过本地环境变量配置，不要提交密钥文件。活动数据会不会更新、校园知识库覆盖到哪里，以 `yxy-agent/README.md` 和蒸馏资料中的来源索引为准。
