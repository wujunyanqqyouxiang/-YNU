# 云小助 · CampusAgent

云小助是一个本地运行的校园服务智能体，支持多轮对话、知识检索、校园活动查询、工具调用和 FastAPI 接口。

## 功能

- 按配置的知识库检索校规与校园服务信息。
- 查询活动目录；目录超过 6 小时后，在用户查询活动时尝试刷新已接入的学校公开来源，刷新失败时继续使用缓存。
- 提供命令行、Web 界面和 HTTP API。
- API Key 只从环境变量读取，不写入仓库。

## 启动

需要 Python 3.11 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python data/build_mock_db.py
$env:DEEPSEEK_API_KEY = "你的 DeepSeek API Key"
python ui_server.py
```

浏览器打开 `http://127.0.0.1:8100/`。配置 `DEEPSEEK_API_KEY` 后启用大模型润色。

命令行示例：

```powershell
python cli.py --query "未来7天有哪些校园活动？"
python cli.py --health
```

## HTTP API

- `GET /v1/healthz`：健康状态、知识库分块数和工具数。
- `GET /v1/tools`：已注册工具。
- `GET /v1/config`：脱敏后的运行配置。
- `POST /v1/invoke`：智能体对话入口。

## 数据与配置

- `data/campus_activity_guide.json`：活动查询辅助资料。
- `data/campus_activities.json`：运行时生成的活动目录缓存，不提交到仓库；首次查询活动时会尝试从已接入的公开来源同步。
- `data/campus.db`：本地 mock 业务数据库，由 `data/build_mock_db.py` 生成，不提交到仓库。
- 模型配置位于 `configs/agent.yaml`，工具与活动自动刷新配置位于 `configs/tools.yaml`。
- 默认知识库路径引用项目上级目录中的 `方案/知识库` 和 `知识库-脱敏`。这些工作区知识库不包含在本仓库；在其他机器上运行前，请提供相应资料或调整 `kb.dirs`。

活动自动刷新依赖可访问云南大学公开网站；来源不可用时使用本地缓存。已接入的公开索引不能保证涵盖所有公众号正文、配图或尚未发布的活动。
