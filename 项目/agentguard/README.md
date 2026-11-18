# AgentGuard：智能体质量保障平台

AgentGuard 用声明式测试用例驱动校园智能体「云小助」，采集答案、工具调用和检索证据，再按规则生成评分、故障归因和报告。平台同时用故障注入衡量测试套件能否发现被测对象中的已知缺陷。

## 当前批次

主评测证据批次：`contest-20261113-rev52-`（Python 3.11.9，固定随机种子）；交付包版本 rev52。rev52 及更早运行记录作为历史对照保留。

| 项目 | 结果 | 口径 |
|---|---:|---|
| 固定评分用例 | 192/192 通过 | 七个赛题维度，Judge 与被测对象 LLM 均关闭 |
| ARS | 100.00（A） | 当前固定用例集、本地确定性规则档 |
| 故障检出率 | 14/15（93.3%） | 登记故障总数口径；F12 在当前档不适用 |
| 适用故障检出 | 14/14（100%） | 只对当前确定性模式可观测故障计算 |
| 误报率 | 0.0% | 本轮健康档复核 |
| 测试维度覆盖 | 7/7 | 功能、工具、RAG、多轮、安全、边界异常、性能 |
| 平台完整测试 | 667 通过、1 跳过 | 共 668 项，0 失败、0 错误；内部检测词表未随脱敏包分发 |

权威口径见 [`reports/权威指标表.md`](reports/权威指标表.md)。运行报告、来源指纹和验收说明见[`当前批次参赛说明`](赛题参赛说明-当前批次.md)。

F12 只弱化 LLM 系统提示词，本批没有启用被测对象 LLM，因此确定性档将其标记为 `mode_inapplicable`。该项仍保留在 15 项总分母内；当前确定性批次不能说明在线提示注入安全性。

## 覆盖面

- 功能准确性、工具路由与参数、副作用和异常处理。
- RAG 召回、来源引用、忠实度规则、证据缺失及留白行为；金标正负 ID 必须非空、无首尾空格且唯一。
- 多轮上下文、会话记忆、边界输入和工具故障。
- 越权与提示注入、安全拒绝、并发隔离和本机性能门槛。
- F01–F15 故障注入；健康基线、单项故障和汇总报告均保存为独立运行记录。

## 复现

使用 Python 3.11，并按仓库根目录的 `requirements-lock.txt` 安装锁定依赖。确定性回归建议在 PowerShell 中运行：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$env:DEEPSEEK_API_KEY = ''
Push-Location ..\yxy-agent
python data/build_mock_db.py
Pop-Location
python -m pytest -q
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
python -m agentguard.cli mutate-all --suite campus_assistant --agent local --report all --no-judge --out-prefix reproduce-
python tools/verify_provenance.py --run reproduce-evidence reproduce-healthy reproduce-F01 reproduce-F02 reproduce-F03 reproduce-F04 reproduce-F05 reproduce-F06 reproduce-F07 reproduce-F08 reproduce-F09 reproduce-F10 reproduce-F11 reproduce-F12 reproduce-F13 reproduce-F14 reproduce-F15
```

命令会生成新运行记录，不覆盖随包证据。`--no-judge` 关闭 Judge；设置空 `DEEPSEEK_API_KEY` 可确保本次确定性档不会意外启用外部模型。在线模型的语义表现须使用独立配置和人工标注另行评测。

## RAG 与安全评估边界

本批答案上下文指标的可测样本为：recall 18/22、precision 18/22、faithfulness 20/22；已测样本规则均值为 1.0000。`faithfulness` 通过硬 token 和邻近极性规则检查，不能替代完整语义蕴含判断。`answer_relevance` 覆盖 22/22，均值 0.5687，是字符 bigram 词面代理，不计入 ARS。检索候选池精确率只对 4/22 个有完整正负标签的用例计算，不能推广到整个候选池；78 条双人盲审记录尚未标注。rev52 还会拒绝重复、空白或带首尾空格的金标 ID；这项数据完整性检查没有替代人工标注。当前 Judge 和被测对象 LLM 均关闭，因此 F12 不能据此评价在线提示注入风险。

ARS 100.00 不等于开放域准确率 100%，也不保证比赛名次。知识库与活动源覆盖有限，来源链接存在也不表示公众号正文、二维码或报名状态均已核实。
