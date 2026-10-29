#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ui_server.py · 云小助的带界面启动器（在 server.py 之上加一层静态页面）

为什么单独一个文件
------------------
`server.py` 是被测对象的对外服务契约（`/v1/invoke` 等），AgentGuard 的 http
适配器与 e2e 都对着它。把界面塞进去会让「被测对象」掺进与测试无关的东西，
也让 `scripts/e2e_service.py` 的覆盖面变模糊。
所以这里**只做挂载**：复用 `server.app` 的全部路由，再加一个静态目录和
根路径重定向。被测对象的业务代码一行未动。

启动
----
    python yxy-agent/ui_server.py
    浏览器打开  http://127.0.0.1:8100/

端口/地址读自 `configs/agent.yaml :: server`，与 server.py 保持一致。
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml                                            # noqa: E402
from fastapi.responses import FileResponse, RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles            # noqa: E402

from server import app                                 # noqa: E402  复用全部 /v1/*

UI_DIR = ROOT / "ui"
if not (UI_DIR / "index.html").exists():
    raise SystemExit(f"✗ 找不到界面文件：{UI_DIR / 'index.html'}")


# ──────────────────────────────────────────── 代码指纹（防「界面新、API 旧」）
# 为什么必须有这一层：静态页面是**每次请求从磁盘读**的，而 Python 模块是
# **进程启动时导入一次**的。改了 agent/*.py 却忘了重启，就会出现
# 「页面是新版、回答按老逻辑走」——界面看着完全正常，找不到毛病。
# 真实踩过：做完身份无关判定后没重启，界面上每一个问题（连纯制度问题）都在
# 要学号，排查了很久才想到是进程陈旧。
# 做法：启动时拍一次指纹（此刻已 import 完被测对象），每次请求再拍一次，
# 不一致就告诉前端「后端代码已更新，请重启」。
_CODE_GLOBS = ("agent/*.py", "server.py", "ui_server.py", "configs/*.yaml")


def _code_files() -> dict[str, int]:
    out: dict[str, int] = {}
    for pat in _CODE_GLOBS:
        for p in sorted(ROOT.glob(pat)):
            if "__pycache__" in p.parts:
                continue
            out[str(p.relative_to(ROOT)).replace("\\", "/")] = p.stat().st_mtime_ns
    return out


def _digest(files: dict[str, int]) -> str:
    blob = "\n".join(f"{k}:{v}" for k, v in sorted(files.items()))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


#: 进程启动、模块导入完成那一刻的代码状态。之后磁盘上再变都算「陈旧」。
_BOOT_FILES = _code_files()
_BOOT_DIGEST = _digest(_BOOT_FILES)

app.mount("/ui", StaticFiles(directory=str(UI_DIR), html=True), name="ui")


@app.get("/ui", include_in_schema=False)
@app.get("/ui/", include_in_schema=False)
def _ui_index():
    """`/ui` 与 `/ui/` 显式回 `index.html`。

    ⚠ 为什么不能只靠 `StaticFiles(html=True)`：
      根路径 `/` 会 307 重定向到 `/ui/`，而在本机实测
      `/ui/` 返回 **404**、`/ui/index.html` 返回 200 ——
      新版 Starlette 的 `html=True` 只在目录请求时找 `index.html`，
      而 `/ui/` 被 `app.mount` 规范化后没有落到那个分支。
      后果是"后端好好的、浏览器打开一片白"，极难定位。
    """
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/", include_in_schema=False)
def _root():
    """根路径**直接返回界面**，不做 307 跳转。

    ⚠ 为什么不跳 `/ui/`：实测本机 Starlette 下 `GET /ui/` 会被
      `app.mount("/ui", ...)` 接走并返回 404（`curl -L` 显示
      「307 → /ui/ → 404」）。于是"根路径打不开、/ui/index.html 却正常"，
      看起来像服务挂了，其实只是重定向目标不对。
      直接回文件最省事，也少一跳。
    """
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/ui-config", include_in_schema=False)
def _ui_config():
    """给界面用的最小配置（不含任何密钥）+ 代码新鲜度。"""
    cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8")) or {}
    srv = cfg.get("server") or {}
    cur = _code_files()
    changed = sorted(k for k, v in cur.items() if _BOOT_FILES.get(k) != v)
    return {
        "title": "云小助",
        "server": {"host": srv.get("host", "127.0.0.1"), "port": srv.get("port", 8100)},
        "code": {
            "boot_fingerprint": _BOOT_DIGEST,
            "current_fingerprint": _digest(cur),
            "stale": bool(changed),
            "changed": changed,
        },
    }


def main() -> int:
    cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text(encoding="utf-8")) or {}
    srv = cfg.get("server") or {}
    host = str(srv.get("host", "127.0.0.1"))
    port = int(srv.get("port", 8100))

    import uvicorn
    cur = _code_files()
    changed = sorted(k for k, v in cur.items() if _BOOT_FILES.get(k) != v)
    print(f"云小助界面已启动 → http://{host}:{port}/")
    print(f"代码指纹 {_BOOT_DIGEST}（改动代码后必须重启本进程，否则界面会提示「后端陈旧」）")
    if changed:
        print(f"⚠ 启动期间检测到代码变动：{'、'.join(changed)}")
    print("（停止服务：Ctrl+C）")
    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
