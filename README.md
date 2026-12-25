# 云小助 × AgentGuard｜高校多模态全能智能体与全生命周期质量保障平台

本项目是「云小助」校园全能智能体与「AgentGuard」全生命周期智能体测试平台的国赛完整终版仓库（`2026-national-finals-v4`，2026-12-25 定版）。在严守省赛归档版本 `rev66.1` 核心评测引擎 48 份源码 SHA-256 零侵入的前提下，完成了 **12 轮实测驱动迭代**：用户端全面扩展至 **10 大大学生互动工作站**（含新增 **文件与模板下载站** 38 份脱敏离线原件与 24.05 MB 云大本科毕业论文 LaTeX 模板）、**7,534 条高校制度与 2026 校院新政切片（1,514 份文件）**、**84 公众号 2,341 条官方活动**、**50 家全实名核验双校区美食雷达（附高德实时跳转）**、**78 张 1909 Rider-Waite-Smith 真实本地 WebP 塔罗卡面与 1–80 页答案之书**、**2026 版 111 项学校认定学科竞赛目录倒计时**、**零隐私本地画像**、**多模态截图零编造门控**、**在线 AI 结构化相关性强校验与「说人话」总结引擎**，以及原生 **OpenAI `/v1/chat/completions` + MCP `2025-03-26` JSON-RPC 2.0** 双协议服务端；测试端升级 **17 模块 DevTest Workbench v4.5 六联全景指挥台**、根目录双击即看 **10-Tab 交互式 HTML 总报告**、`TrajectoryFuzz` 150 轨性质模糊、`MetaGuard` 96 探针抗刷榜元评测、`ClaimGuard` 134 原子事实归因、`MCP-Guard` 24 探针安检、40 轮渐进红队、W3C/OpenTelemetry GenAI 链路导出与 10 维 OASIS SARIF `v2.1.0` CI/CD 门禁，累计闭环修复 **32 项真实缺陷（`DEF-01`–`DEF-32`，含 100 问人工盲审 21 题错题修复与 KB 扩容 Layer 0 零工具短路修复）**。

## 项目结构

- `国赛全景评测总报告-双击即看.html`：**评委免起服务双击即看 10-Tab 交互式全景总报告**（零外部 CDN，断网离线直接浏览）。
- `start_demo.py`：**评委一键双端自愈启动器**（自动校验/构建合成数据库，并同时拉起 `:8100` 用户端与 `:8200` 测试工作台）。
- `项目/yxy-agent`：云小助校园智能体、7,534 制度切片、84 公众号 2,341 活动、50 家全实名美食雷达、10 大互动工作站（含 38 份离线文件下载站、111 项 2026 竞赛倒计时、78 张 RWS 真实 WebP 塔罗）、多模态截图引擎、OpenAI `/v1/chat/completions` 与原生 MCP `/mcp` 服务端（`:8100`）。
- `项目/agentguard`：AgentGuard 测试引擎、核心 200 项与国赛 80 项声明式 YAML 套件、Trace-DAG 时序不变量、35/36 全域变异检出、在线单盲校准、通用 OpenAI 外部安检器（`tools/scan_external_agent.py`）、零依赖交互式 HTML 报告（`reports/national_finals_eval_report.html`）及 17 模块 DevTest Workbench v4.5（`:8200`）。
- `项目/unipolicy`：异构政务对照智能体（SUT-B，验证 AgentGuard 零外部 SUT-B 特判硬编码跨体通用性）。
- `项目/知识库-脱敏`、`项目/方案`：1,514 份脱敏制度与 2026 校院新政语料及项目方案。
- `文档`：正式排版作品介绍（`01-作品介绍.pdf` / `.tex` / `.md`）、全功能测试方案（`02`）、提交清单与 7.5 分钟新版演示脚本（`03`）、结果边界（`04`）、历史追溯（`05`–`16`）及国赛核心三件套（`17`–`19`）。
- `材料截图`：双端同时在线高清实机截图（含 10 大工作站、50 家美食雷达、门禁 `GO 6/6`、模块 17 与 100 问人工审核闭环台）。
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

> 免启动速览：直接用浏览器双击打开根目录 **`国赛全景评测总报告-双击即看.html`**（或 `项目/agentguard/reports/national_finals_eval_report.html`）即可离线交互查阅全量实测图表与 10 大可搜索台账。

## 一键全量复现测试

```powershell
Set-Location 项目/agentguard

# 1. 核心 200 项固定套件复现（输出至独立目录，不覆盖归档记录）
python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out reproduce-evidence

# 2. 国赛 80 项白盒矩阵 + EF01-10 + MF01-04 + Trace-DAG + 48 项真蜕变 + 360+360 双模并发 + HTML/MD/JSON/CSV 导出
python tools/national_finals_engine.py --http-url http://127.0.0.1:8100 --export

# 3. 跨架构 SUT-B + 外部三级区分度 + IPI/混沌 + Agent-SBFL + 40轮渐进红队 + W3C OTel/万次权重证明 + MCP 24探针 + ClaimGuard + 性质模糊 + 抗刷榜 + 合成回归 YAML + 10维 SARIF 门禁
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

# 4. 全仓 56 套工程单测一键复现（含 v4 增量升级专项回归）
python -m pytest -p no:cacheprovider -q
```

## 关键实测指标与边界（2026-12-25 最新实跑）

- **统一分层可靠性评分（`ARS-Unified`）**：**99.31 / 100**（动态读取最新 7,534 切片核心归档 `runs/rev66-mut-*.json`，`10,000` 次单纯形权重随机扰动 `Kendall's τ = 1.0000`、`0` 序逆转）；核心 200 项归档 **199/200 通过、ARS 99.79（A 级，诚实保留扩容后 1 项 BM25 偏移零过拟合）**、16/16 出身指纹 `ok`；国赛 80 项白盒矩阵 **80/80 通过**；双层 25 项故障检出 **24/25（96.0%）** + `MF01–04` 4/4 + `TI-01–05` 5/5 & `TF01–03` 3/3；**TrajectoryFuzz 150 轨性质模糊 `150/150`（90 轮护栏后跨话题 `0` 粘性误拦截，捕获闭环 `DEF-31`）**；**MetaGuard 96 探针抗刷榜元评测（传统关键词被 `5/5` 作弊体骗过，AgentGuard `0/5` 逃逸、`AUC = 1.0`）**；**ClaimGuard 原子事实归因 134/134（100%）+ 32 项微幻觉对照 `κ = 1.0`**；**Agent-SBFL（Ochiai）** Top-1 **94.12%（16/17）** / Top-2 **100.0%（17/17）**；**τ-bench `pass^5 = 100.0%`**（基线 `25.0%`）；**40 轮渐进红队 `ASR = 0.0%`**（基线 `100%`）；IPI 与工具混沌 **16/16**；在线 `deepseek-chat` 60 项单盲 **`κ = 0.9495`** + 12 项 AI 探针 **12/12**；**100 问人工盲审闭环修复 21 道错题（`DEF-32`）**；跨体 `UniPolicy` 56/56 + 外部 OpenAI 三级区分度 **`100.0 GO > 58.33 NO-GO > 16.67 BLOCK`**；**原生 MCP `2025-03-26` 24/24**；**W3C OTel 46 Spans**；自动合成回归 YAML **30/30**（旧缺口 **15/15 必杀**）+ 10 维 OASIS SARIF `v2.1.0` CI 门禁 **`RELEASE_APPROVED (10/10)`**（反事实 PR **7/7 阻断**）；双模 720 次并发 **0 错误**（RSS 增量 `+0.01 MB`）；累计闭环修复 **32 项真实缺陷（`DEF-01`–`DEF-32`）**；工作台发布门禁 **`GO (6/6)`**。
- **开源仓库**：`https://github.com/wujunyanqqyouxiang/-YNU`（`main` 分支）
- 详细指标口径与边界说明见 `文档/04-当前批次与结果边界.md` 与 `文档/18-国赛测试执行记录与缺陷分析报告.md`。
