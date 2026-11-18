# 云小助与 AgentGuard

这是云小助校园服务智能体与 AgentGuard 智能体测试平台的融合项目仓库。仓库保留 rev48–rev50 的原有 Git 历史，并将后续正式快照按版本提交、打标签；最新提交快照来自已经核验的最终提交包。

## 项目结构

- 项目/yxy-agent：校园服务智能体、检索数据、活动目录和本地界面。
- 项目/agentguard：测试平台、固定测试集、故障注入、运行记录、RAG 标注与报告。
- 项目/unipolicy：配套对照智能体。
- 项目/知识库-脱敏、项目/方案：知识库数据和方案材料。
- 文档：作品介绍、测试方案、当前结果边界和逐版说明；作品介绍附 LaTeX 源和 PDF。
- 提交包工具：提交文件夹与 ZIP 的清单核验工具。
- 材料截图：项目与测试界面截图。
- deliverables：用户提交的原始演示视频，未修改。
- versions：版本来源记录与快照元数据。
- release-assets：核验通过的最终提交 ZIP。

## 快速启动

需要 Python 3.11。Linux/macOS 在仓库根目录安装锁定依赖：

```sh
python -m pip install -r 项目/requirements-lock.txt
```

Windows PowerShell 建议单独建虚拟环境；打开 UTF-8 模式并安装 Windows 时区数据：

```powershell
python -m venv .venv
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -m pip install -r 项目/requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
```

生成本地模拟业务数据库，然后启动界面：

```powershell
.\.venv\Scripts\python.exe 项目/yxy-agent/data/build_mock_db.py
Set-Location 项目/yxy-agent
..\..\.venv\Scripts\python.exe ui_server.py
```

Linux/macOS 在仓库根目录运行：

```sh
python 项目/yxy-agent/data/build_mock_db.py
cd 项目/yxy-agent
python ui_server.py
```

浏览器访问 http://127.0.0.1:8100。离线模式无需模型密钥。在线模型功能需自行设置 DEEPSEEK_API_KEY；不要把真实密钥提交到仓库。

运行 AgentGuard 离线测试：

```powershell
Set-Location 项目/agentguard
..\..\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS 在仓库根目录运行：

```sh
cd 项目/agentguard
python -m pytest -q
```

按项目说明运行固定套件：

    python -m agentguard.cli run --suite campus_assistant --agent local --report all --workers 1 --no-judge --evidence all --out-prefix reproduce-

## 后续开发

`main` 是当前可用版本；历史快照标签只用于查看旧版本，不在标签上直接开发。每项新功能从最新 `main` 建一个独立分支：

```powershell
git switch main
git pull --ff-only
git switch -c feature/search-filter
```

Windows 本地跑测试：

```powershell
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -m pytest -q
```

检查变更后，只暂存本次改动的文件，再提交并推送功能分支：

```powershell
git add 项目/agentguard/agentguard/runner.py
git commit -m "feat: add search filter"
git push -u origin feature/search-filter
```

不要把 `.venv`、本地生成的 `campus.db` 或真实 API 密钥加入提交。

## 当前证据与演示视频

作品介绍记录固定测试集 200/200 通过、ARS 100.00，并按视频口径列出 F01–F15 共 15/15 项均有适用档位的运行记录。这里的 15/15 表示运行覆盖；行为检出规则与在线 F12 补测的具体边界见文档/04-当前批次与结果边界.md 和项目/agentguard/reports/。

线上补充记录来自单独的 DeepSeek 在线健康版与 F12 变异版运行。包内原始记录和来源核验文件均保留。此仓库没有重跑在线 F12，也没有改写运行记录。

提交视频 SHA-256：5D1C1CBB8DDD21B9830F55AD4D1F082AB5B447F05605DC6820286E271E00750D。最终提交 ZIP 的独立核验摘要和 SHA-256 在 release-assets/ 中。

## 版本

版本快照及对应 Git 标签见 versions/README.md。可用 git checkout archive-rev66.17 检出 rev66.17；用 git checkout submission-2026-11-18 检出最终融合包。

## 数据复用说明

知识库包含来自学校公开页面的原文与来源链接；原文权利仍归相应发布方。复用或再分发数据时，请核对每个来源页面的使用条件。本仓库暂未为代码与第三方语料设定统一许可证。

