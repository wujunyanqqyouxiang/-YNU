# 传智杯竞赛提交包：云小助与 AgentGuard

**交付包版本：rev52（2026-11-13）**  
**主评测证据批次：rev52**

本包包含校园服务与活动助手“云小助”、AgentGuard 全链路测试平台、192 条核心评分用例、脱敏知识库、活动快照、运行证据、复现脚本和参赛材料。rev52 增加 RAG 正负例标签 ID 的非空、去空格和唯一性校验；没有改动人工标签，也没有借此提高主基准分数。

## 从这里开始

1. 阅读 `文档/03-赛题参赛说明-当前批次.md` 与 `文档/06-参赛包增补说明-rev52.md`。
2. 演示讲解稿位于 `文档/02-视频讲解脚本.md`。Word/PDF 作品介绍保留 rev50 的版式，rev52 的源码、测试与核验信息以增补说明为准。
3. 在 `项目/` 查看源码、用例、脱敏语料和运行证据。
4. 使用 `提交包工具/verify_contest_package.py` 核验归档、SHA-256 清单、完整测试和来源指纹。

## rev52 核验摘要

- 云小助固定健康档：192/192 通过，确定性 ARS 100.00（A）；不是开放域语义准确率。
- 故障注入：14/15 检出（93.3%），误报率 0%，覆盖 7/7 个测试维度。F12 在确定性无 LLM 档不适用，仍保留在 15 项登记分母中。
- rev52 健康、全证据及 F01–F15 的 17 份来源指纹均通过核验。
- UniPolicy 第二被测对象：8/8 条通过，ARS 36.99（D）；覆盖 3/7 个维度，已覆盖维度权重 45%，按已测指标折算的总权重覆盖为 40.29%。这只是小型离线基准。
- RAG 金标完整性审计已检查正负标签 ID 非空、无首尾空格且不重复；78 条双人盲审记录仍未完成人工标注。
- 活动目录快照日期 2026-11-13，含 2,188 条记录（2,141 项活动、47 条亮点）和 658 条来源描述。
- 完整回归：668 项，667 通过、1 项预期跳过、0 失败、0 错误；跳过项需要未随脱敏包分发的内部检测词表。独立解压和来源核验详情随 ZIP 以 `.zip.verification.json` 配套提供。

## 目录说明

- `项目/yxy-agent/`：校园服务、制度检索和活动推荐智能体。
- `项目/agentguard/`：评测器、192 条 YAML 用例、故障注入、运行记录与报告。
- `项目/知识库-脱敏/`、`项目/方案/知识库/`：可复现的脱敏检索语料。
- `项目/unipolicy/`：配套制度检索及离线合成索引。
- `文档/`：作品介绍、演示脚本、参赛说明、验收边界与版本增补说明。
- `提交包工具/`：安全解压、清单校验、完整回归与来源指纹验证工具。

## 快速复现

需要 Python 3.11，并按 `项目/requirements-lock.txt` 安装锁定依赖。PowerShell 示例（在包根目录执行）：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:DEEPSEEK_API_KEY = ''
Push-Location 项目/yxy-agent
python data/build_mock_db.py
Pop-Location
Push-Location 项目/agentguard
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
python -m agentguard.cli mutate-all --suite campus_assistant --agent local --report all --no-judge --out-prefix reproduce-
Pop-Location
```

虚构测试数据库只在本地生成，不随包分发。复现命令使用新文件名前缀，不覆盖包内证据。不要把 API 密钥放入提交包或 Git。

## 结果边界

ARS 100.00 只表示固定用例在本地确定性配置下通过，不等于语义准确率 100%，也不保证比赛名次。在线 LLM/Judge 尚无有效语义评估；78 条 RAG 盲审记录尚未填写；校园知识库及微信公众号正文覆盖不完整。活动链接不代表正文、地点或报名状态均已核实，缺失信息保留为未知。活动目录只在服务运行期间按 TTL 尝试刷新，ZIP 是固定快照。
