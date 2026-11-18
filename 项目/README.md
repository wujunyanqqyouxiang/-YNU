# 云南大学校园智能体与 AgentGuard

本项目由校园服务与活动助手云小助、智能体质量保障平台 AgentGuard 及其脱敏语料和测试证据组成。云小助是被测对象；AgentGuard 负责测试用例执行、轨迹与证据采集、断言、故障注入和报告生成。

## 当前提交主说明

参赛要求对应表见 ../文档/03-参赛提交清单与视频口径.md；正式作品介绍见 ../文档/01-作品介绍.pdf，可编辑 LaTeX 源见 ../文档/01-作品介绍.tex；Markdown 文本稿用于检索。测试方案和当前运行口径见 ../文档/02-测试方案与执行说明.md、../文档/04-当前批次与结果边界.md。

当前归档主运行记录为 AgentGuard 的 rev66-mut 批次：

- 固定回归 200/200 通过，0 失败、0 错误，ARS 100.00（A）；Judge 未启用。
- 故障注入 F01–F15 共 15 项，14/15 检出（93.3%）；F12 在确定性档不适用，其余 14 项均检出，覆盖 7/7 维度。
- 独立在线补测：健康版与 F12 变异版均 200/200、ARS 100；F12 已激活，但没有产生 ARS 降幅或断言翻转，按行为检出规则为未检出。这说明固定套件下未观察到该变异造成回归，不代表开放场景保证。
- F01–F15 均在适用档位执行；离线批次检出 14 项，在线 F12 在该套件中存活。当前行为检出为 14/15，不报告为 15/15。
- RAG 人工复核为 21 个问题、78 条候选池记录、76 条双人配对判断；Cohen’s κ=0.8937。
- 健康记录与 F01–F15 共 16 份均通过当前源码、配置、用例、语料和运行数据指纹核验；汇总见 agentguard/runs/rev66-mut-provenance-verification.json。
- 当前校园活动数据快照为 2026-11-16，2,238 条记录、764 条来源；SHA-256 为 `e09af33d70d4537e3edfd485e03b195fbafd25846fbcf51b4be90e95e5560cac`。

来源文件分别为 agentguard/reports/rev66-mut-healthy.md、agentguard/reports/rev66-mut-mutation-summary.md、agentguard/runs/rag-ground-truth-benchmark.json 和 agentguard/runs/rev66-mut-provenance-verification.json。更早批次的说明和报告保留用于迭代追溯，不替代当前主运行记录。

## 本地运行

需要 Python 3.11；从本目录安装锁定依赖：

    python -m pip install -r requirements-lock.txt

启动云小助界面：

    cd yxy-agent
    python data/build_mock_db.py
    python ui_server.py

浏览器打开 http://127.0.0.1:8100/。构造的数据库是虚构测试数据。在线 DeepSeek 调用需另行设置 DEEPSEEK_API_KEY；本包不含真实 API 密钥。

在另一个终端进入 agentguard，可运行测试平台：

    python -m pytest -q
    python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence

第二条命令创建新的运行输出目录。不要覆盖随包归档的运行记录。

## 目录说明

- yxy-agent：被测智能体、Web 界面、配置和虚构数据生成器。
- agentguard：测试执行器、断言、套件、运行快照和报告。
- unipolicy：独立规则检索组件和跨被测对象对照材料。
- 方案、知识库-脱敏：项目方案与脱敏检索语料。
- ../文档：竞赛提交说明与版本迭代记录。

## 评估边界

ARS 满分只表示固定用例按本地规则评分配置通过，不是开放域语义准确率。故障注入结论仅适用于本批次登记项。RAG 人工复核不代表全量校园知识覆盖；延迟数据不代表并发容量或生产 SLA。旧批次报告的数值有各自适用范围，请以 ../文档/04-当前批次与结果边界.md 指定的文件为准。
