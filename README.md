# 云南大学校园智能体与 AgentGuard

本项目包含校园服务与活动助手「云小助」和智能体质量保障平台 AgentGuard。交付目录按用途分为：`yxy-agent/`（被测智能体）、`agentguard/`（测试平台与证据）、`知识库-脱敏/`（可复现检索语料）、`unipolicy/`（独立规则检索组件）及 `方案/`（设计材料）。

## 当前批次

批次 `contest-20261113-rev47-` 的确定性健康档为 192/192 通过，ARS 100.00（A）；AgentGuard 全套测试 660 项中 659 通过、1 项跳过，0 失败、0 错误。故障注入检出 14/15（93.3%），当前模式适用故障 14/14，误报率 0%，覆盖 7/7 维度。

活动目录快照 `as_of=2026-11-13`，含 2,141 项活动、47 条亮点和 658 条来源描述。目录哈希及评测指标见 `agentguard/reports/权威指标表.md` 与 `agentguard/赛题参赛说明-当前批次.md`。

## 快速运行

需要 Python 3.11 和 `requirements-lock.txt` 中的锁定依赖。确定性复现：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:DEEPSEEK_API_KEY = ''
cd agentguard
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
```

如需使用 HTTP 服务或活动助手，按 `yxy-agent/README.md` 配置本地环境。密钥只能通过本地环境变量提供；不要写入提交目录。

## 结果与数据边界

ARS 100.00 是固定用例在本地确定性规则档的得分，不代表开放域语义准确率，也不保证比赛名次。在线模型与 Judge 未形成可报告的语义评估；`answer_relevance` 为字符 bigram 代理，RAG 候选池 precision 只有 4/22 个用例具备完整标签，78 条人工盲审记录尚未标注。校园活动来源和知识库覆盖不完整，日期、地点及报名字段缺失时保留为未知。

本包的 `yxy-agent/data/build_mock_db.py` 只生成可重复的虚构测试数据库；生成物不随包分发。活动数据在服务进程运行时按 TTL 尝试刷新；停机期间不更新，已解压的本包保持固定快照。