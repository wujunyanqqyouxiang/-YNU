# 云南大学校园智能体与 AgentGuard

本仓库包含校园服务与活动推荐智能体「云小助」，以及面向 2026 年 AI 智能体测试挑战赛的 AgentGuard 全链路评测平台。

## 项目

- [yxy-agent/](yxy-agent/)：校园服务与活动推荐智能体，含工具调用、知识检索、活动数据和蒸馏资料。数据范围与来源说明见 [yxy-agent/README.md](yxy-agent/README.md)。
- [agentguard/](agentguard/)：声明式智能体测试平台，含七维用例、轨迹采集、规则判定、RAG 指标、故障注入与证据报告。参赛结果见 [当前批次说明](agentguard/赛题参赛说明-当前批次.md)。

## 当前已核验状态（2026-11-07）

- 当前完整验收在工作流提交 `8b7d384535e361d135523c5f98791c39c372bb49` 上运行 [42374012051](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051)：Windows 与 Ubuntu 源码回归及 rev48 审计、Ubuntu 规范包构建与独立验收、Windows 同包下载和独立验收均成功。
- 云小助固定套件 192/192 通过，确定性 ARS 100.00（A），Judge 和被测对象 LLM 均关闭；这只代表固定用例与本地确定性配置，不是开放域语义准确率或比赛名次。
- 当前源码变异结果为 14/15 登记故障检出、14/14 适用故障检出、FPR 0%、覆盖 7/7；F12 在确定性模式不适用。
- 规范包为 31,429,688 字节，SHA-256 `f640e64b78e0a7149cc85dab6d15249dd1155a81c92aa6f2c9d62d8f18ce35a1`；2,050 个 payload 文件，清单匹配，禁入文件与重复路径均为 0。包内独立验收 670 项测试（655 通过、15 条条件跳过、0 失败/错误），17 份来源快照通过。Artifacts（预计保留至 2027-02-05）：[规范 Ubuntu 包](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051/artifacts/13574639035)、[Windows 同包验收证明](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051/artifacts/13575855532)、[Ubuntu 源码证据](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051/artifacts/13575705211)、[Windows 源码证据](https://github.com/wujunyanqqyouxiang/-YNU/actions/runs/42374012051/artifacts/13575710679)。
- UniPolicy 第二被测对象 8/8 用例通过、23/23 断言有 evidence、provenance 为 ok；它只覆盖约 45% 的评分权重，ARS 36.99/100，不能与云小助结果直接比较。

- 新增安全提示词契约静态回归：检查生产默认配置、安全锚点与 F12 测试专用提示词的隔离；这不是运行时 LLM 安全评测。

- 新增官方活动源刷新回归：验证 11 月 1–5 日已过的产品体验阶段不会残留，11 月 6–13 日专项赛初赛仍被解析为进行中；这是刷新逻辑测试，不代表内置活动快照已更新。

## 结果边界与待补证据

ARS 100.00 是确定性固定套件分数，不代表语义准确率 100%，也不保证比赛名次。RAG answer relevance 0.5687 是字符 bigram 词面代理。78 条 RAG 双人盲审队列尚未完成人工标注，尚无有效在线 LLM/Judge 语义评测；公众号正文及目标智能体私有知识覆盖不完整。活动目录快照日期为 2026-11-05，后续数据可能变化，已构建参赛包不会自动更新。

## 配置与数据

API 密钥仅通过本地环境变量配置，不要提交密钥文件。活动数据是否更新、校园知识库覆盖到哪里，以 yxy-agent/README.md 和蒸馏资料中的来源索引为准。