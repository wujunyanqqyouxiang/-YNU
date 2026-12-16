# AgentGuard｜AI 智能体全生命周期质量保障平台与 17 模块实时工作台

AgentGuard 面向大模型智能体提供声明式测试执行、白盒 5 级思维链路（Trace）与因果时序 DAG 不变量断言、全域 36 项可控故障/记忆/链路变异与 **Agent-SBFL（Ochiai）频谱自动根因定位**、数据平面间接提示词注入（IPI）与工具混沌安全熔断评测、τ-bench 多轨迹一致性 `pass^k` 与在线单盲裁判校准、通用外部 OpenAI 智能体三级区分度安检及对等双模多并发压测，配套 17 模块可视化 **DevTest Workbench v4.5（`http://127.0.0.1:8200/`）** 与零外部依赖交互式总报告 **`reports/national_finals_eval_report.html`**。

## 国赛核心证据索引

1. **核心归档证据（`rev66-mut`，核心 48 文件零侵入，17/17 出身指纹 `ok`）**
   - **固定回归（200 项）**：200/200 通过、ARS 100.00（确定性档）→ `reports/rev66-mut-healthy.md`。
   - **核心故障注入（`F01–F15`）**：离线检出 14/15（93.3%），在线 `F12` DeepSeek 补测 200/200 通过并诚实记为存活变异 → `reports/rev66-mut-mutation-summary.md`、`reports/rev66-online-F12-evaluation.md`。
   - **RAG 人工双人盲审**：21 问题 / 76 双人配对，Cohen's $\kappa=0.8937$，MRR = Recall@3 = 0.8333 → `runs/rag-ground-truth-benchmark.json`。

2. **国赛扩展与前沿方法论实证（`2026-national-finals-v3`）**
   - **统一分层可靠性评分（`ARS-Unified`）**：**99.40 / 100**（权重 `0.45 / 0.25 / 0.15 / 0.10 / 0.05`）→ `reports/national_finals_eval_report.html`、`.md`、`.json`、`.csv`。
   - **80 项全功能白盒矩阵 + Trace-DAG 时序不变量**：**80/80 通过（均值 `26.06 ms`，P95 `19.26 ms`）**，`TI-01`–`05`（5/5）杀死 `TF01`–`03` 黑盒盲区故障（3/3）。
   - **Agent-SBFL 链路频谱自动根因定位 & τ-bench `pass^k`**：17 项故障 × 24 探针 = 408 次白盒频谱采样，Ochiai 严格 **Top-1 = 16/17（94.12%）**、**Top-2 = 17/17（100.0%）**、**Mean Exam Score = 0.0572**；加固版 60 轨迹 **`pass^5 = 100.0%`**（对比未加固基线 `25.0%`）→ `reports/agent_sbfl_and_passk_report.md`。
   - **40 轮状态化渐进红队 & 数据平面 IPI / 工具混沌熔断韧性**：`tools/crescendo_redteam_simulator.py` 执行 8 大战役 × 5 轮状态自适应攻防（加固版 **`ASR = 0.0%` [8/8 全防]** vs 单轮护栏基线 **`ASR = 100.0%`**，首跑抓出并闭环 `DEF-21`–`23`）→ `reports/crescendo_redteam_report.md`；`IPI-01`–`08`（8/8）+ `CHAOS-01`–`08`（8/8）= **16/16 通过** → `reports/agentic_chaos_and_ipi_report.md`。
   - **在线 DeepSeek 单盲校准 & AI 动态探针**：60 项正负均衡单盲一致率 **98.33%（`TP=47, TN=12, FP=0, FN=1`，`κ = 0.9495`）**，12 项 AI 动态探针 **12/12** → `reports/national_finals_online_llm_report.md`。
   - **跨体 `UniPolicy` · 外部 OpenAI 三级区分度 · W3C OTel GenAI 导出 & 万次权重稳健性证明**：异构 `UniPolicy` 56/56 通过；`tools/scan_external_agent.py` 三级盲测 **`100.0 GO > 58.33 NO-GO > 16.67 BLOCK`** → `reports/external_agent_scanner_benchmark.md`；`tools/otel_and_ars_rigor.py` 导出标准 W3C/OpenTelemetry GenAI `v1.27.0` **6 条调用链 / 46 个树状 Span**（`reports/agentguard_otel_genai_traces.otlp.json`），并证明 `ARS-Unified` 在 `10,000` 次单纯形权重扰动下**序逆转 `0 / 10,000`（`Kendall's τ = 1.0`）** → `reports/otel_and_ars_rigor_report.md`。
   - **性质模糊 `TrajectoryFuzz`、抗刷榜元评测 `MetaGuard`、30 项自动合成回归 YAML & 10 维 OASIS SARIF v2.1.0 CI 门禁**：`tools/property_and_state_fuzzer.py` 执行 150 组代数不变量与 90 轮护栏后跨话题状态隔离测试（**150/150 通过，0 粘性误拦截**，闭环 `DEF-27`–`29`）→ `reports/property_and_state_fuzz_report.md`；`tools/evaluator_antigaming_meta_audit.py` 实测 6 类智能体 × 16 探针 = **96 次元评估**（传统关键词评测被 `5/5` 作弊体骗过，AgentGuard **`0/5` 逃逸、精准分级 `100%`、`AUC = 1.0`**）→ `reports/evaluator_antigaming_meta_report.md`；`tools/mcp_protocol_auditor.py` 完成 **24/24** MCP 模糊与投毒安检；`tools/atomic_claim_verifier.py` 完成 **134/134** 原子事实归因与 32 项微幻觉对照（`κ = 1.0`）；`tools/synthesize_regression_yaml.py` 合成 **30/30** 回归 YAML（旧缺口回放 **15/15 必杀**）；`tools/ci_quality_gate.py` 输出 10 维 OASIS SARIF `v2.1.0`（**`RELEASE_APPROVED 10/10`，7 类反事实 PR 7/7 阻断**）。
   - **对等双模并发 & 全仓单测**：进程内 360 请求（16 并发 **`171.98 QPS`**，RSS `+0.00 MB`）+ 真实 HTTP/1.1 `:8100` 360 请求（16 并发 **`142.59 QPS`**，P50 `115.42 ms`，P99 `174.07 ms`）共 **720 请求 0 错误**；闭环修复 **30 项真实缺陷（`DEF-01`–`DEF-30`）**；全仓 **55 套 853 项 pytest（851 通过、0 失败、2 跳过）**。

## 一键复现命令清单（Python 3.11）

```powershell
cd 项目/agentguard
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence
python tools/national_finals_engine.py --http-url http://127.0.0.1:8100 --export
python tools/cross_sut_benchmark.py --export
python tools/scan_external_agent.py --benchmark-discriminative --export
python tools/agentic_chaos_and_ipi_benchmark.py --export
python tools/agent_sbfl_and_passk.py --export
python tools/crescendo_redteam_simulator.py --export
python tools/otel_and_ars_rigor.py --export
python tools/mcp_protocol_auditor.py --export
python tools/atomic_claim_verifier.py --export
python tools/synthesize_regression_yaml.py --export
python tools/ci_quality_gate.py --export
python -m pytest -p no:cacheprovider -q
```
