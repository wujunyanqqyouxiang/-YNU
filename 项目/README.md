# 云南大学校园智能体与 AgentGuard

本项目包含校园服务与活动助手「云小助」和智能体质量保障平台 AgentGuard。`yxy-agent/` 是被测智能体，`agentguard/` 保存测试平台、用例和报告，`知识库-脱敏/` 是可复现检索语料，`unipolicy/` 是独立规则检索组件。

## 最新已核验交付

- 最新完整未压缩交付文件夹为 rev57；本轮回归补强说明见 [`docs/参赛包增补说明-rev57.md`](docs/参赛包增补说明-rev57.md)，上一批数据更新见 [`docs/参赛包增补说明-rev56.md`](docs/参赛包增补说明-rev56.md)。
- rev57 文件夹全量回归共 672 项：671 通过、1 项因脱敏包未分发内部检测词表而预期跳过，0 失败、0 错误。
- 活动目录于 2026-11-13 刷新为 2,142 项活动、47 条亮点和 661 条来源描述；双选会 32272 的参会对象与学生报名信息保持未知。
- rev57 没有重新生成评分或故障注入运行证据；这些运行数据仍按 rev52 历史基线标注，不代表 rev57 的在线语义能力。

## 快速运行

需要 Python 3.11 和 `requirements-lock.txt` 中锁定的依赖。确定性复现：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:DEEPSEEK_API_KEY = ''
cd yxy-agent
python data/build_mock_db.py
cd ../agentguard
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
```

先生成的是虚构测试数据库，不要将它作为真实业务数据。复现命令会生成新的运行记录，不覆盖现有证据；分享文件夹前需移走测试数据库和新运行记录并重算清单。API 密钥只从本地环境变量读取，不要写入项目文件。

## 评估边界

ARS 100.00 是历史固定用例在本地确定性档的结果，不代表开放域语义准确率，也不保证竞赛名次。78 条 RAG 双人盲审记录尚未完成标注，有效在线 LLM/Judge 语义评测也未形成。活动来源、公众号正文和校园私有知识覆盖仍不完整；日期、地点、对象或报名状态未核实的字段必须保留为未知。

活动刷新只会在服务进程运行期间按 TTL 尝试；停机时不会刷新。`yxy-agent/data/build_mock_db.py` 只生成可重复的虚构测试数据库，数据库生成物不随交付文件夹分发。
