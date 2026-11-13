# 云南大学校园智能体与 AgentGuard

本项目包含校园服务与活动助手「云小助」和智能体质量保障平台 AgentGuard。`yxy-agent/` 是被测智能体，`agentguard/` 是测试平台、用例与报告，`知识库-脱敏/` 是可复现检索语料，`unipolicy/` 是独立规则检索组件。

## 当前批次：rev50

- 固定健康档：192/192 通过，确定性 ARS 100.00（A）。
- 独立全包回归：662 项，661 通过、1 项因内部敏感词表未随脱敏包分发而明确跳过、0 失败、0 错误。
- 故障注入：14/15 检出（93.3%），误报率 0%，覆盖 7/7 维度。F12 只适用于 LLM 提示词路径，本批确定性档标记为 `mode_inapplicable`；不把该项从 15 项登记分母中删除，也不把本批解释为在线安全评估。
- 修复了副作用用例缺少初始数据库状态隔离的问题。新批次中 F12 没有未归因的答案漂移；无关观察仍保存在证据中，且不进入激活率、检出率或击杀矩阵。
- 17 份当前运行来源指纹通过核验。活动快照含 2,141 项活动、47 条亮点、658 条来源描述。

竞赛完整提交包：[`dist/AI智能体测试挑战赛-云小助与AgentGuard-20261113-rev50-final-complete.zip`](dist/AI智能体测试挑战赛-云小助与AgentGuard-20261113-rev50-final-complete.zip)。SHA-256 见 ZIP 旁的 `.zip.sha256` 校验文件。当前作品介绍的 Markdown、Word 和 PDF 版本、参赛说明与独立验收记录位于 `docs/`；最终 ZIP 的逐项验收数据见 [`dist/AI智能体测试挑战赛-云小助与AgentGuard-20261113-rev50-final-complete-verification.json`](dist/AI智能体测试挑战赛-云小助与AgentGuard-20261113-rev50-final-complete-verification.json)。

## 快速运行

需要 Python 3.11 和 `requirements-lock.txt` 中锁定的依赖。确定性复现：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:DEEPSEEK_API_KEY = ''
cd agentguard
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
```

密钥只能通过本地环境变量提供；不要写入提交目录。

## 结果与数据边界

ARS 100.00 是固定用例在本地确定性规则档的得分，不代表开放域语义准确率，也不保证比赛名次。在线模型与 Judge 未形成可报告的语义评估；RAG 候选池 precision 只有 4/22 个用例具备完整标签，78 条人工盲审记录尚未标注。校园活动来源和知识库覆盖不完整，日期、地点及报名字段缺失时保留为未知。活动刷新仅在服务运行期间按 TTL 尝试，ZIP 是固定快照。

`yxy-agent/data/build_mock_db.py` 只生成可重复的虚构测试数据库；生成物不随包分发。
