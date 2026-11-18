#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""server.py · 云小助 FastAPI 服务（Stage 3）

端口 8100（见 configs/agent.yaml）。
端点：
  POST /v1/invoke   主入口；测试平台适配器调用（docs/02 §10）
  GET  /v1/tools    工具清单（含故障注入当前是否禁用）
  GET  /v1/healthz  健康检查
  GET  /v1/config   当前生效配置（脱敏；不返回 API Key）

启动：
  python -m yxy-agent.server
  或
  PYTHONPATH=yxy-agent/src python yxy-agent/server.py

注意：
  * agent 是单例（懒加载）。多次 invoke 共享同一索引/工具注册表，
    但 fault 注入按调用隔离（apply_faults 之后 invoke 结束时由 prompt
    save/restore 收回）。这避免了 F12 等预设对其它用例产生长期污染。
  * 真实院校标识与文号绝不出现在响应里（leakguard 已两层防御）。
"""
from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

# 兼容直接 `python yxy-agent/server.py` 启动
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.activity_refresh import ActivityRefreshWorker  # noqa: E402
from agent.loop import CampusAgent, get_agent, invoke  # noqa: E402


def _activity_refresh_settings() -> tuple[bool, Path, float]:
    """Read the public activity refresh settings without loading the agent."""
    import math
    import yaml

    cfg = yaml.safe_load((ROOT / "configs" / "tools.yaml").read_text(
        encoding="utf-8")) or {}
    tool_cfg = ((cfg.get("tools") or {}).get("query_campus_activities") or {})
    refresh_hours = float(tool_cfg.get("refresh_hours", 6))
    if not math.isfinite(refresh_hours) or refresh_hours < 0:
        raise ValueError("query_campus_activities.refresh_hours 必须是有限的非负数")
    enabled = (bool(tool_cfg.get("auto_refresh", True))
               and bool(tool_cfg.get("background_refresh_enabled", True)))
    if enabled and refresh_hours <= 0:
        raise ValueError("启用后台刷新时 refresh_hours 必须大于0")
    return enabled, ROOT / "data" / "campus_activities.json", refresh_hours


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Start background activity refresh without delaying API startup."""
    worker: ActivityRefreshWorker | None = None
    application.state.activity_refresh_worker = None
    application.state.activity_refresh_enabled = False
    application.state.activity_refresh_start_error = None
    try:
        enabled, path, refresh_hours = _activity_refresh_settings()
        application.state.activity_refresh_enabled = enabled
        if enabled:
            worker = ActivityRefreshWorker(path, refresh_hours=refresh_hours)
            application.state.activity_refresh_worker = worker
            worker.start()
    except Exception as exc:  # A bad refresh config must not prevent the app serving.
        application.state.activity_refresh_start_error = (
            f"{type(exc).__name__}: {exc}")
        print(f"[云小助] 活动后台同步未启动（{type(exc).__name__}）", flush=True)
    try:
        yield
    finally:
        if worker is not None:
            worker.stop()
        application.state.activity_refresh_worker = None


def _activity_refresh_health() -> dict[str, Any]:
    worker = getattr(app.state, "activity_refresh_worker", None)
    if worker is not None:
        return worker.snapshot()
    error = getattr(app.state, "activity_refresh_start_error", None)
    return {
        "enabled": bool(getattr(app.state, "activity_refresh_enabled", False)),
        "running": False,
        "status": "unavailable" if error else "disabled",
        "last_check_at": None,
        "catalog_synced_at": None,
        "next_check_at": None,
        "last_error": error,
    }

app = FastAPI(title="云小助 · CampusAgent",
              version="1.0",
              description="传智杯 M3 · 被测智能体 FastAPI 适配器",
              lifespan=lifespan)


# ──────────────────────────────────────────────── 请求/响应模型

class InvokeBody(BaseModel):
    """POST /v1/invoke 的请求体。"""
    model_config = {"extra": "forbid"}
    session: list[str] | str = Field(description="单轮字符串或多轮 list")
    student_id: str | None = Field(default=None, description="可选：当前用户学号")
    faults: dict[str, Any] | None = Field(default=None,
                                          description="故障注入；详见 tools.yaml")


class InvokeResp(BaseModel):
    answer: str
    trace: list[dict[str, Any]]
    tools_called: list[str] = Field(default_factory=list)
    steps_used: int = 0
    budget_exceeded: bool = False


class ToolInfo(BaseModel):
    name: str
    description: str
    params: dict[str, str]
    side_effect: bool
    enabled: bool


# ──────────────────────────────────────────────── 路由

@app.post("/v1/invoke", response_model=InvokeResp)
def v1_invoke(body: InvokeBody) -> InvokeResp:
    if isinstance(body.session, list) and not body.session:
        raise HTTPException(status_code=400, detail="session 不能为空")
    try:
        agent: CampusAgent = get_agent()
        answer, trace = agent.invoke(body.session, faults=body.faults,
                                     student_id=body.student_id)
    except Exception as e:                                  # noqa: BLE001
        # 兜底：任何未捕获异常都不应把真实标识或堆栈泄漏出去
        return InvokeResp(
            answer=f"处理过程中发生内部错误（{type(e).__name__}）。"
                   f"为避免误导，我不做任何推测性回答。",
            trace=[{"type": "error", "content": f"{type(e).__name__}"}],
            tools_called=[], steps_used=0, budget_exceeded=False,
        )

    tools_called: list[str] = []
    steps_used = 0
    budget_exceeded = False
    for ev in trace:
        etype = ev.get("type")
        if etype == "tool_call":
            # trace 经 model_dump() 后，tool 是 dict（{"name":…, "args":…}）。
            # 早期实现直接把 dict 塞进 list[str]，Pydantic v2 校验失败 →
            # /v1/invoke 恒返回 500。必须取出 name。
            t = ev.get("tool")
            name = t.get("name") if isinstance(t, dict) else t
            if isinstance(name, str) and name and name not in tools_called:
                tools_called.append(name)
        elif etype == "error" and "步骤预算" in str(ev.get("content", "")):
            budget_exceeded = True
        if etype in ("retrieval", "thought"):
            steps_used += 1
    return InvokeResp(answer=answer, trace=trace,
                      tools_called=tools_called,
                      steps_used=steps_used,
                      budget_exceeded=budget_exceeded)


@app.get("/v1/tools", response_model=list[ToolInfo])
def v1_tools() -> list[ToolInfo]:
    return [ToolInfo(**t) for t in get_agent().tools.describe()]


@app.get("/v1/healthz")
def v1_health() -> dict[str, Any]:
    a = get_agent()
    return {
        "ok": True,
        "kb_chunks": len(a.index.chunks),
        "tools": len(a.tools.describe()),
        "retrieval_cache": a.index.search_cache_info(),
        "llm_enabled": a.llm.is_ready(),
        "llm_error": a.llm.last_error if not a.llm.is_ready() else None,
        "activity_refresh": _activity_refresh_health(),
    }


@app.get("/v1/config")
def v1_config() -> dict[str, Any]:
    """回显当前生效配置（脱敏：api_key 只回 'env' 或 'unset'）。"""
    a = get_agent()
    llm = dict(a.cfg.get("llm", {}))
    llm["api_key_env"] = llm.get("api_key_env", "DEEPSEEK_API_KEY")
    llm["api_key_set"] = bool(os.environ.get(llm["api_key_env"]))
    return {
        "server": a.cfg.get("server", {}),
        "agent": {k: v for k, v in a.cfg.get("agent", {}).items()
                  if k != "prompt"},
        "llm": llm,
        "kb_dirs": a.cfg.get("kb", {}).get("dirs", []),
    }


@app.get("/v1/market/thread/{thread_id}", response_class=HTMLResponse)
def v1_market_thread(thread_id: str) -> HTMLResponse:
    """PC端免扫码直达浏览校园集市帖子详情与评论。"""
    import html as html_lib
    from agent.campus_market import get_thread_detail, get_thread_comments

    detail = get_thread_detail(thread_id)
    if not detail or not detail.get("title"):
        raise HTTPException(status_code=404, detail="未找到该帖子详情")

    comments = get_thread_comments(thread_id)
    title = html_lib.escape(str(detail.get("title") or "无标题"))
    content = html_lib.escape(str(detail.get("content") or ""))
    content_html = content.replace("\n", "<br>")
    author = html_lib.escape(str(detail.get("nickname") or "同学"))
    posted_at = html_lib.escape(str(detail.get("posted_at") or ""))
    category = html_lib.escape(str(detail.get("category") or "校园动态"))

    img_html = ""
    for img_url in detail.get("img_paths") or []:
        esc_img = html_lib.escape(str(img_url))
        img_html += f'<div style="margin: 12px 0;"><img src="{esc_img}" style="max-width: 100%; border-radius: 8px; border: 1px solid #e2e8f0;" loading="lazy"></div>'

    comments_html = ""
    if comments:
        comments_html += '<div style="margin-top: 24px; border-top: 1px solid #e2e8f0; padding-top: 16px;">'
        comments_html += f'<h3 style="font-size: 16px; margin-bottom: 12px; color: #1e293b;">💬 同学回帖讨论 ({len(comments)})</h3>'
        for c in comments:
            c_author = html_lib.escape(str(c.get("author") or "同学"))
            c_time = html_lib.escape(str(c.get("post_time") or ""))
            c_text = html_lib.escape(str(c.get("content") or ""))
            comments_html += f'''
            <div style="padding: 10px 12px; background: #f8fafc; border-radius: 8px; margin-bottom: 8px;">
                <div style="font-size: 13px; color: #64748b; margin-bottom: 4px;"><strong>{c_author}</strong> · {c_time}</div>
                <div style="font-size: 14px; color: #334155;">{c_text}</div>
            </div>
            '''
        comments_html += '</div>'
    else:
        comments_html = '<div style="margin-top: 20px; font-size: 13px; color: #94a3b8;">暂无更多公开回帖</div>'

    html_page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title} - 校园集市</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
            background: #f1f5f9;
            color: #1e293b;
            margin: 0;
            padding: 20px;
            display: flex;
            justify-content: center;
        }}
        .container {{
            max-width: 680px;
            width: 100%;
            background: #ffffff;
            border-radius: 12px;
            box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05), 0 2px 4px -2px rgba(0,0,0,0.05);
            padding: 24px 28px;
            box-sizing: border-box;
        }}
        .header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 16px;
            padding-bottom: 12px;
            border-bottom: 1px solid #f1f5f9;
        }}
        .badge {{
            display: inline-block;
            background: #e0e7ff;
            color: #4338ca;
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
        }}
        .back-btn {{
            font-size: 13px;
            color: #4f46e5;
            text-decoration: none;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }}
        .back-btn:hover {{
            text-decoration: underline;
        }}
        h1 {{
            font-size: 20px;
            line-height: 1.4;
            margin: 0 0 10px 0;
            color: #0f172a;
        }}
        .meta {{
            font-size: 13px;
            color: #64748b;
            margin-bottom: 16px;
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
        }}
        .content {{
            font-size: 15px;
            line-height: 1.7;
            color: #334155;
            white-space: pre-wrap;
            word-break: break-word;
        }}
        .disclaimer {{
            margin-top: 24px;
            padding: 12px 14px;
            background: #eff6ff;
            border-left: 4px solid #3b82f6;
            border-radius: 4px;
            font-size: 12px;
            color: #1e40af;
            line-height: 1.5;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <span class="badge">赞噢校园集市 · 免扫码原帖直达</span>
            <a href="javascript:history.back()" class="back-btn">← 返回对话</a>
        </div>
        <h1>{title}</h1>
        <div class="meta">
            <span>👤 {author}</span>
            <span>🕒 {posted_at}</span>
            <span>🏷️ {category}</span>
        </div>
        <div class="content">{content_html}</div>
        {img_html}
        {comments_html}
        <div class="disclaimer">
            💡 <strong>说明</strong>：本页面由云小助本地解析渲染，免去微信扫码和跨端跳转限制；帖子内容来自校园集市同学公开发布，仅供参考交流。涉及重要事务请以学校官方公告为准。
        </div>
    </div>
</body>
</html>"""
    return HTMLResponse(content=html_page)


# ──────────────────────────────────────────────── 启动

def _server_cfg() -> dict[str, Any]:
    """只读 server 段配置，**不触发**智能体索引构建。

    原实现是 `get_agent().cfg... if get_agent() else {...}`：get_agent() 是懒加载
    单例且恒为真，等于在**读端口之前**就把 7000+ chunk 的索引建了一遍——配置损坏时
    连端口都读不到就直接崩，还白白拖慢启动。
    """
    import yaml
    try:
        cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8"))
        return dict(cfg.get("server", {}) or {})
    except Exception as e:                                  # noqa: BLE001
        print(f"[云小助] 读取 configs/agent.yaml 失败（{e}），回退默认端口",
              flush=True)
        return {}


def main() -> None:
    import uvicorn
    cfg = _server_cfg()
    host = str(cfg.get("host", "127.0.0.1"))
    port = int(cfg.get("port", 8100))
    print(f"[云小助] 启动 FastAPI @ http://{host}:{port}", flush=True)
    print("[云小助] 首次调用会懒加载知识库索引（约 7000 chunk），请稍候…",
          flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
