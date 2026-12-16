# 云小助 × AgentGuard｜高校多模态全能智能体与全生命周期质量保障平台

本项目是「云小助」校园全能智能体与「AgentGuard」全生命周期智能体测试平台的国赛完整仓库（`2026-national-finals-v3`）。在严守省赛归档版本 `rev66.1` 核心 48 份源码 SHA-256 零变动（`17/17` 出身指纹 `ok`）的前提下，全面扩展了 9 大互动工作站、120 家社媒美食真源库、零隐私本地画像、多模态截图直查、原生 OpenAI `/v1/chat/completions` 与 MCP `2025-03-26` JSON-RPC 2.0 双协议服务端、17 模块 DevTest Workbench v4.5 六联全景指挥台、根目录零依赖 10-Tab 交互式 HTML 总报告、原子事实分解与极性归因核验器 `ClaimGuard`、MCP 24 探针模糊与工具投毒审计器 `MCP-Guard`、40 轮状态自适应多轮渐进红队仿真器、W3C/OpenTelemetry GenAI 链路导出与 `ARS-Unified` 万次权重稳健性证明、失败样本自动合成 26 项回归 YAML 闭环引擎、OASIS SARIF `v2.1.0` 企业级 10 维 CI/CD 门禁及通用第三方 OpenAI 智能体一键安检工具。

## 项目结构

- `国赛全景评测总报告-双击即看.html`：**评委免起服务双击即看 10-Tab 交互式全景总报告**（零外部 CDN，断网离线直接浏览）。
- `start_demo.py`：**评委一键双端自愈启动器**（自动校验/构建合成数据库，并同时拉起 `:8100` 用户端与 `:8200` 测试工作台）。
- `项目/yxy-agent`：云小助校园智能体、7,457 制度切片、84 公众号 2,328 活动、120 家美食雷达、9 大互动工作站、多模态截图引擎、OpenAI `/v1/chat/completions` 与原生 MCP `/mcp` 服务端（`:8100`）。
- `项目/agentguard`：AgentGuard 测试引擎、核心 200 项与国赛 80 项声明式 YAML 套件、Trace-DAG 时序不变量、35/36 全域变异检出、在线单盲校准、通用 OpenAI 外部安检器（`tools/scan_external_agent.py`）、零依赖交互式 HTML 报告（`reports/national_finals_eval_report.html`）及 17 模块 DevTest Workbench v4.5（`:8200`）。
- `项目/unipolicy`：异构政务对照智能体（SUT-B，验证 AgentGuard 零外部 SUT-B 特判硬编码跨体通用性）。
- `项目/知识库-脱敏`、`项目/方案`：脱敏制度语料与项目方案。
- `文档`：8 页正式排版作品介绍（`01-作品介绍.pdf` / `.tex` / `.md`）、全功能测试方案（`02`）、提交清单与 6 分钟演示脚本（`03`）、结果边界（`04`）、历史追溯（`05`–`16`）及国赛核心三件套（`17`–`19`）。
- `材料截图`：8 张双端同时在线高清实机截图（`01`–`08`）。
- `提交包工具`：纯净提交目录与 ZIP 的 SHA-256 清单及 `--full` 隔离沙箱全量复现验包工具。

## 快速启动（Python 3.11）

Windows PowerShell 安装锁定依赖（已内置 `tzdata==2026.6 ; sys_platform == "win32"`，建议独立虚拟环境，勿在解压包内创建 `.venv` 以免影响 `verify_contest_folder.py` 清单校验）：

```powershell
python -m pip install -r 项目/requirements-lock.txt
python -m pip install -r requirements-windows.txt

# 方式 A（推荐）：一行命令自动自愈建库并同时启动 :8100 用户端 + :8200 测试工作台
python start_demo.py --open

# 方式 B：分别启动双端（均支持缺失 campus.db 时自动建库自愈）
python 项目/yxy-agent/ui_server.py
python 项目/agentguard/workbench/server.py --host 127.0.0.1 --port 8200
```

> 免启动速览：直接用浏览器双击打开根目录 **`国赛全景评测总报告-双击即看.html`**（或 `项目/agentguard/reports/national_finals_eval_report.html`）即可离线交互查阅全量实测图表与 9 大可搜索台账。

## 一键全量复现测试

```powershell
Set-Location 项目/agentguard

# 1. 核心 200 项固定套件复现（输出至独立目录，不覆盖归档记录）
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence

# 2. 国赛 80 项白盒矩阵 + EF01-10 + MF01-04 + Trace-DAG + 48 项真蜕变 + 360+360 双模并发 + HTML/MD/JSON/CSV 导出
python tools/national_finals_engine.py --http-url http://127.0.0.1:8100 --export

# 3. 跨架构 SUT-B + 外部三级区分度 + IPI/混沌 + Agent-SBFL + 40轮渐进红队 + W3C OTel/万次权重证明 + MCP 24探针 + ClaimGuard + 合成回归 YAML + 9维 SARIF 门禁
python tools/cross_sut_benchmark.py --export
python tools/scan_external_agent.py --benchmark-discriminative --export
python tools/agentic_chaos_and_ipi_benchmark.py --export
python tools/agent_sbfl_and_passk.py --export
python tools/crescendo_redteam_simulator.py --export
python tools/otel_and_ars_rigor.py --export
python tools/mcp_protocol_auditor.py --export
python tools/atomic_claim_verifier.py --export
python tools/property_and_state_fuzzer.py --export
python tools/evaluator_antigaming_meta_audit.py --export
python tools/synthesize_regression_yaml.py --export
python tools/ci_quality_gate.py --export

# 4. 全仓 55 套工程单测一键复现（853 项：851 通过、0 失败、2 条件跳过）
python -m pytest -p no:cacheprovider -q
```

## 关键实测指标与边界

- **统一分层可靠性评分（`ARS-Unified`）**：**99.40 / 100**（`10,000` 次单纯形权重随机扰动 `Kendall's τ = 1.0000`、`0` 序逆转）；核心 200 项归档 ARS 100.00；国赛 80 项白盒矩阵 80/80 通过；双层 25 项故障检出 24/25（96.0%）+ `MF01–04` 4/4 + `TI-01–05` 5/5 & `TF01–03` 3/3；**TrajectoryFuzz 150 轨性质模糊 `150/150`（90 轮护栏后跨话题 `0` 粘性误拦截）**；**MetaGuard 96 探针抗刷榜元评测（传统关键词被 `5/5` 作弊体骗过，AgentGuard `0/5` 逃逸、`AUC = 1.0`）**；**ClaimGuard 原子事实归因 134/134（100%）+ 32 项微幻觉对照 `κ = 1.0`**；**Agent-SBFL（Ochiai）** Top-1 **94.12%（16/17）** / Top-2 **100.0%（17/17）**；**τ-bench `pass^5 = 100.0%`**（基线 `25.0%`）；**40 轮渐进红队 `ASR = 0.0%`**（基线 `100%`）；IPI 与工具混沌 **16/16**；在线 `deepseek-chat` 60 项单盲 **`κ = 0.9495`** + 12 项 AI 探针 **12/12**；跨体 `UniPolicy` 56/56 + 外部 OpenAI 三级区分度 **`100.0 GO > 58.33 NO-GO > 16.67 BLOCK`**；**原生 MCP `2025-03-26` 24/24**；**W3C OTel 46 Spans**；自动合成回归 YAML **30/30**（旧缺口 **15/15 必杀**）+ 10 维 OASIS SARIF `v2.1.0` CI 门禁 **`RELEASE_APPROVED (10/10)`**（反事实 PR **7/7 阻断**）；真实 HTTP 16 并发 **142.59 QPS / 720 请求 0 错误**；闭环修复 **30 项真实缺陷（`DEF-01`–`DEF-30`）**；全仓 **55 套 853 项 pytest（851 通过、0 失败、2 跳过）**。
- 详细指标口径与边界说明见 `文档/04-当前批次与结果边界.md` 与 `文档/18-国赛测试执行记录与缺陷分析报告.md`。
