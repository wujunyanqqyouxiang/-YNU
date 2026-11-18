# 云南大学校园智能体与 AgentGuard

本项目包含校园服务与活动助手“云小助”和智能体质量保障平台 AgentGuard。yxy-agent/ 是被测智能体，agentguard/ 是测试平台、用例与报告，知识库-脱敏/ 是可复现检索语料，unipolicy/ 是独立规则检索组件。

## 当前证据批次 rev52；交付包 rev52

- 固定健康档：192/192 通过，确定性 ARS 100.00（A）。
- 故障注入：14/15 检出（93.3%），FPR 0%，覆盖 7/7；F12 在确定性档 mode_inapplicable，不缩小 15 项总分母。
- rev52 健康、全证据和 F01–F15 共 17 份运行来源指纹均通过核验。
- UniPolicy：8/8 通过，ARS 36.99（D）；3/7 个维度有覆盖，已覆盖维度权重 45%，有效测量权重覆盖 40.29%。
- RAG 金标审计新增正负 ID 非空、无首尾空格及唯一性校验；78 条双人盲审标签仍未填写。
- 活动快照含 2,141 项活动、47 条亮点、658 条来源描述。
- 完整回归：668 项，667 通过、1 项预期跳过、0 失败、0 错误；跳过原因是内部检测词表未随脱敏包分发。独立验收详情随 ZIP 以 `.zip.verification.json` 配套提供。

完整作品介绍、演示脚本、参赛说明、验收边界及 rev52 增补说明位于包根 `文档/`。主 Word/PDF 文档保留 rev50 版式；当前测试与核验更新以 rev52 增补说明为准。

## 快速运行

需要 Python 3.11 和 requirements-lock.txt 中锁定的依赖。确定性复现：

~~~powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:DEEPSEEK_API_KEY = ''
cd yxy-agent
python data/build_mock_db.py
cd ..\agentguard
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
~~~

密钥只能通过本地环境变量提供；不要写入提交目录。

## 结果边界

ARS 100.00 是固定用例在本地确定性规则档的得分，不代表开放域语义准确率，也不保证比赛名次。F12 的在线 LLM 提示注入表现未测；78 条人工 RAG 盲审标签尚未填写；在线 Judge 尚无有效语义结果；校园知识库与微信公众号正文覆盖不完整。活动日期、地点、报名等缺失字段保留为未知。

yxy-agent/data/build_mock_db.py 只生成可重复的虚构测试数据库；生成物不随包分发。
