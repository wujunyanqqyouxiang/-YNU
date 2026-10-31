# 云南大学校园智能体与 AgentGuard

本仓库包含校园智能体及其质量评测平台，面向 2026 年 AI 智能体测试挑战赛。

## 项目

- [`yxy-agent/`](yxy-agent/)：校园服务与活动推荐智能体，包含对话、知识检索、工具调用、活动数据和蒸馏资料。启动方式、数据来源和覆盖边界见 [`yxy-agent/README.md`](yxy-agent/README.md)。
- [`agentguard/`](agentguard/)：智能体测试与评估平台，包含测试用例、断言、评分、报告和可复现工具。使用说明见 [`agentguard/README.md`](agentguard/README.md)。

## 本轮验证材料

- [验证结论与适用范围](agentguard/reports/contest-20261031-near100-validation.md)
- [健康运行报告](agentguard/reports/contest-20261031-near100-fixf06-healthy.md)
- [变异测试报告](agentguard/reports/contest-20261031-near100-fixf06-mutation-summary.md)
- [第二个被测智能体报告](agentguard/runs/sutb-report.md)

报告中标明了未覆盖项、指标口径和当前验证限制；请结合报告理解分数，不要把单一测试批次解释为对所有场景的保证。

## 配置与数据

API 密钥通过本地环境变量配置，不要提交密钥文件。智能体数据来源、自动更新行为和资料覆盖边界以 `yxy-agent/README.md` 及蒸馏资料中的来源索引为准。
