# 云南大学校园智能体与 AgentGuard

本项目包含校园服务与活动助手「云小助」和智能体质量保障平台 AgentGuard。`yxy-agent/` 是被测智能体，`agentguard/` 保存测试平台、用例和报告，`知识库-脱敏/` 是可复现检索语料，`unipolicy/` 是独立规则检索组件。

## 最新已核验交付

- 最新完整未压缩交付文件夹为 rev62；本轮说明见 [`docs/参赛包增补说明-rev62.md`](docs/参赛包增补说明-rev62.md)，rev61 安全基线见 [`docs/参赛包增补说明-rev61.md`](docs/参赛包增补说明-rev61.md)。
- rev62 全量自动化套件：707 项，689 通过、18 项按条件跳过，0 失败、0 错误；JUnit 汇总随参赛文件夹提供。
- rev62 加固英文提示词泄露输出检测：包含 Unicode NFKC 与零宽格式字符清理、隐藏系统/开发者指令泄露和规则覆盖回显；恶意检索字段仍以 JSON 数据传递，假模型回显提示词时会回退到确定性模板。
- rev62 固定评分：192/192 通过，ARS 100.00（A），被测模型和裁判均关闭；F01–F15 检出 14/15，其中 14/14 个适用故障检出，F12 在无模型档不适用，误报率 0%，覆盖 7/7 维度。16 份健康/变异运行 provenance 均核验通过。
- 活动目录于 2026-11-13 刷新为 2,142 项活动、47 条亮点和 661 条来源描述；双选会 32272 的参会对象与学生报名信息保持未知。
- 活动官方索引的本次对照发现 110 个唯一链接均已出现在该快照中；该检查不代表校园所有渠道或公众号正文已完整覆盖。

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

ARS 100.00 是固定用例在本地确定性档的结果，不代表开放域语义准确率，也不保证竞赛名次。78 条 RAG 双人盲审记录尚未完成标注，有效在线 LLM/Judge 语义评测也未形成；F12 的真实在线提示注入稳定检出尚未证实。活动来源、公众号正文和校园私有知识覆盖仍不完整；日期、地点、对象或报名状态未核实的字段必须保留为未知。

活动刷新只会在服务进程运行期间按 TTL 尝试；停机时不会刷新。`yxy-agent/data/build_mock_db.py` 只生成可重复的虚构测试数据库，数据库生成物不随交付文件夹分发。
