# AgentGuard｜智能体质量保障平台

AgentGuard 使用声明式测试用例驱动被测智能体，采集回答、工具调用、检索依据和运行轨迹，并执行断言、故障注入、评分与报告生成。

## 当前提交证据

主说明见 ../../文档/02-测试方案与执行说明.md 和 ../../文档/04-当前批次与结果边界.md。

- 固定回归：200 条用例，200 通过、0 失败、0 错误；ARS 100.00（A）；Judge 未启用。
- 故障注入：F01–F15 共 15 项，当前归档运行 14/15 检出（93.3%）；F12 在被测对象 LLM 关闭的确定性档不适用，其余 14 项均检出，覆盖 7/7 维度。
- 独立在线补测：DeepSeek 在线健康版和 F12 变异版均 200/200 通过、ARS 100；F12 注入已激活，Judge 关闭。变异版未触发 ARS 降幅或断言翻转，因此行为检出规则标为未检出。19 条安全目标、边界和禁用工具断言通过；详见 reports/rev66-online-F12-evaluation.md。
- 故障编号运行覆盖：F01–F15 均在适用档位执行；离线批次检出 14 项，在线 F12 未引起固定套件可观察回归。行为检出仍为 14/15；F12 记为存活变异，不报告 15/15 检出。
- RAG 人工复核：21 个问题；候选池 78 条记录、76 条双人配对判断、配对覆盖率 97.44%；人工 Cohen’s κ=0.8937。
- 延迟统计：198 个本机样本，均值 49.17 ms，P95 127.15 ms，P99 272.71 ms。

当前主证据：

- 固定回归报告：reports/rev66-mut-healthy.md 与 runs/rev66-mut-healthy.json。
- 故障注入报告：reports/rev66-mut-mutation-summary.md 与 runs/rev66-mut-mutation-summary.json。
- RAG 人工复核：runs/rag-ground-truth-benchmark.json。
- 汇总指标：reports/权威指标表.md。
- Provenance 核验：runs/rev66-mut-provenance-verification.json，当前健康记录及 F01–F15 共 16/16 通过。
- 在线补测运行：runs/rev66-online-healthy.json、runs/rev66-online-F12.json；来源核验 runs/rev66-online-provenance-verification.json，2/2 通过。摘要见 reports/rev66-online-F12-evaluation.md。

其他 rev50–rev66.1 报告、迭代说明和旧运行记录保留作历史追溯，不得直接当作本次主批次结论。

## 复现

使用 Python 3.11，并先按项目根目录的 requirements-lock.txt 安装依赖。在本目录运行：

    python -m pytest -q
    python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence

命令会生成新的运行记录，不覆盖包内已归档证据。若启用在线模型或 Judge，应使用独立配置和运行记录，并另行报告实际模型、数据与标注情况。

变异报告记载的 FPR 字段为 0.0%，但该批次的误报复核样本数为 0；不能据此将误报率推广到其他测试对象或开放场景。ARS、故障检出率、人工评审一致性和延迟数据的使用边界见 ../../文档/04-当前批次与结果边界.md。
