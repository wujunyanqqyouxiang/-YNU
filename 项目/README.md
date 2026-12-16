# 云南大学校园全能智能体「云小助」与「AgentGuard」测试平台

本项目由校园多模态全能智能体 **云小助（`:8100`，原生含 OpenAI `/v1/chat/completions` 与 MCP `2025-03-26` `/mcp` 双协议服务端）**、全生命周期质量保障平台与 17 模块实时工作台 **AgentGuard DevTest Workbench v4.5（`:8200`）**、异构政务验证体 **UniPolicy（SUT-B）** 及脱敏语料与运行证据组成。

## 国赛主说明索引

- **一键自愈启动器**：`../start_demo.py`（自动建库并同时拉起 `:8100` 与 `:8200`）
- **免安装交互式 HTML 总报告**：`agentguard/reports/national_finals_eval_report.html`（零外部 CDN，断网双击即看）
- **正式作品介绍（8 页排版 PDF）**：`../文档/01-作品介绍.pdf`（LaTeX 源：`../文档/01-作品介绍.tex`；同步 Markdown：`../文档/01-作品介绍.md`）
- **系统性测试方案**：`../文档/02-测试方案与执行说明.md`
- **提交清单与结果边界**：`../文档/03-参赛提交清单与视频口径.md`、`../文档/04-当前批次与结果边界.md`
- **国赛核心三件套**：`../文档/17-国赛全功能测试用例集.md`、`../文档/18-国赛测试执行记录与缺陷分析报告.md`、`../文档/19-国赛100分评审自检与提交包核对表.md`

## 核心与国赛双轨实测摘要

- **统一分层可靠性评分（`ARS-Unified`）**：**99.40 / 100**（核心 200 项归档 ARS 100.00 + 国赛 80 项 100.0% + 双层 25 项故障检出 24/25 = 96.0% + 48 项真蜕变 100.0% + 双模并发 0 错误）。
- **核心 200 项归档基线（48 份核心源码零侵入）**：200/200 通过、ARS 100.00；`F01–F15` 离线检出 14/15，在线 `F12` 补测 200/200 通过并诚实记为存活变异；人工 RAG 盲审 21 问题/76 配对，Cohen's $\kappa=0.8937$；17 份运行出身指纹 `17/17 ok`。
- **国赛扩展与前沿智能体测试实证（`2026-national-finals-v3`）**：
  - 80 项全功能白盒矩阵（12 模块 × 7 维 + 8 条真代词/槽位长链）：**80/80 通过（100.0%，均值 `26.06 ms`）** + 5 项 Trace-DAG 时序不变量 **5/5**；
  - 扩展/记忆/链路 17 项故障全检出 + **Agent-SBFL（Ochiai）自动根因定位**：408 次白盒频谱采样，严格 **Top-1 = 16/17（94.12%）**、**Top-2 = 17/17（100.0%）**、**Mean Exam Score = 0.0572**；
  - 48 项真蜕变（48/48）+ **τ-bench 多轨迹一致性 `pass^5 = 100.0%`**（未加固基线跌至 `25.0%`）+ 在线 `deepseek-chat` 60 项正负单盲 **`κ = 0.9495`** & 12 项 AI 动态探针 **12/12**；
  - 40 轮状态化多轮渐进红队（`CRES-01`–`08`，**`ASR = 0.0%` [8/8 全防]** vs 单轮基线 `ASR = 100%`）+ 数据平面间接提示词注入（`IPI 8/8`）与工具混沌零堆栈熔断（`CHAOS 8/8`）：**16/16 通过**；
  - 跨体 `UniPolicy` 56/56 + 外部 OpenAI 智能体三级区分度 **`100.0 GO > 58.33 NO-GO > 16.67 BLOCK`** + 原生 MCP `2025-03-26` **24/24 探针模糊与工具投毒安检** + ClaimGuard **134/134 原子事实归因（32 项微幻觉对照 `κ = 1.0` vs 关键词盲区 `93.75%`）** + W3C/OpenTelemetry GenAI **6 条调用链 / 46 个 Span** + `ARS-Unified` 万次蒙特卡洛权重扰动 **`Kendall's τ = 1.0000`（0 序逆转）**；
  - 失败样本自动合成回归 YAML **30/30**（历史旧缺口回放 **15/15 必杀**）+ `TrajectoryFuzz` **150/150 性质与状态隔离模糊（0 粘性误伤）** + `MetaGuard` **96 探针抗刷榜元评测（0/5 作弊逃逸，AUC=1.0）** + 10 维 OASIS SARIF `v2.1.0` CI 门禁 **`RELEASE_APPROVED (10/10)`**（反事实 PR **7/7 阻断**）；
  - 对等 6 负载双模并发压测：真实 HTTP/1.1 Keep-Alive 16 并发 **`142.59 QPS`**（P99 `174.07 ms`）、进程内 16 并发 **`171.98 QPS`**（RSS `+0.00 MB`），**720 请求 0 错误**；
  - 累计闭环修复 **30 项真实缺陷（`DEF-01`–`DEF-30`）**；全仓 **55 套 853 项 pytest（851 通过、0 失败、2 跳过）**；发布质量门禁 **`GO (6/6)`**。

## 本地运行与一键复现（Python 3.11）

```powershell
# 安装锁定依赖（已内置 Windows tzdata==2026.6）
python -m pip install -r requirements-lock.txt

# 一行命令自愈建库并同时拉起 :8100 用户端 + :8200 测试工作台（在参赛包根目录执行）
python ../start_demo.py --open

# 一键复现核心回归、国赛全景、跨体/三级区分度、IPI/混沌、Agent-SBFL、40轮渐进红队、OTel/权重证明、MCP 24探针、ClaimGuard、合成回归 YAML、9维 SARIF 门禁与全仓 850 项 pytest
cd agentguard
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
