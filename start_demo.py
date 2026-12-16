#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""start_demo.py · 云小助 × AgentGuard 国赛评委跨平台一键双端启动与自检入口

功能说明：
1. 自动核验 Python 3.11+ 运行环境与核心依赖（缺失时给出精确一行安装提示）；
2. 自动幂等初始化 `项目/yxy-agent/data/campus.db`（解压纯净包后无需手动先跑建库脚本）；
3. 并行拉起被测智能体 `云小助 (:8100, 含 OpenAI /v1/chat/completions 网关)` 与
   测试平台 `AgentGuard DevTest Workbench v4.5 (:8200)`，全程设置 `PYTHONDONTWRITEBYTECODE=1` 零缓存污染；
4. 直连回环探活（免疫系统代理）直至双端 HTTP 200 就绪，支持 `--open` 自动打开浏览器与 `--check-only` 冒烟核验。
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parent
YXY_DIR = ROOT / "项目" / "yxy-agent"
AG_DIR = ROOT / "项目" / "agentguard"
DB_PATH = YXY_DIR / "data" / "campus.db"
DB_BUILDER = YXY_DIR / "data" / "build_mock_db.py"


def _check_dependencies() -> list[str]:
    required = ("fastapi", "uvicorn", "yaml", "jieba", "rank_bm25", "pydantic")
    missing = [mod for mod in required if importlib.util.find_spec(mod) is None]
    if sys.platform == "win32" and importlib.util.find_spec("tzdata") is None:
        missing.append("tzdata")
    return missing


def _is_port_listening(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((host, port)) == 0


def _wait_http_ok(url: str, timeout_s: float = 45.0) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=10.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            time.sleep(0.4)
    return False


def ensure_mock_database(quiet: bool = False) -> Path:
    if not DB_PATH.is_file():
        if not quiet:
            print("[1/3] 首次运行自动初始化合成校园业务数据库 campus.db ...", flush=True)
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        subprocess.run([sys.executable, "-B", str(DB_BUILDER)], cwd=str(YXY_DIR), env=env, check=True)
    elif not quiet:
        print(f"[1/3] 合成业务数据库已就绪：{DB_PATH.name} ({DB_PATH.stat().st_size:,} bytes)", flush=True)
    return DB_PATH


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="一键启动云小助 (:8100) 与 AgentGuard 测试工作台 (:8200)")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--yxy-port", type=int, default=8100, help="云小助用户端端口（默认 8100）")
    parser.add_argument("--wb-port", type=int, default=8200, help="AgentGuard 工作台端口（默认 8200）")
    parser.add_argument("--open", action="store_true", help="就绪后自动在默认浏览器打开双端页面")
    parser.add_argument("--check-only", action="store_true", help="启动探活成功后立即优雅退出（用于自动化冒烟自检）")
    args = parser.parse_args(argv)

    missing = _check_dependencies()
    if missing:
        print(f"✗ 缺少运行依赖：{', '.join(missing)}")
        print("请先在项目根目录执行：python -m pip install -r 项目/requirements-lock.txt")
        return 2

    ensure_mock_database(quiet=False)

    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"

    procs: list[subprocess.Popen[bytes]] = []
    yxy_url = f"http://{args.host}:{args.yxy_port}"
    wb_url = f"http://{args.host}:{args.wb_port}"

    try:
        print("[2/3] 正在启动双端服务进程 ...", flush=True)
        if _is_port_listening(args.host, args.yxy_port):
            print(f"  • 检测到 {yxy_url} 已在线，直接复用现有云小助实例")
        else:
            p_yxy = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "uvicorn",
                    "ui_server:app",
                    "--host",
                    args.host,
                    "--port",
                    str(args.yxy_port),
                    "--log-level",
                    "warning",
                ],
                cwd=str(YXY_DIR),
                env=env,
            )
            procs.append(p_yxy)

        if _is_port_listening(args.host, args.wb_port):
            print(f"  • 检测到 {wb_url} 已在线，直接复用现有 AgentGuard 工作台实例")
        else:
            p_wb = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "workbench/server.py",
                    "--host",
                    args.host,
                    "--port",
                    str(args.wb_port),
                ],
                cwd=str(AG_DIR),
                env=env,
            )
            procs.append(p_wb)

        ok_yxy = _wait_http_ok(f"{yxy_url}/v1/healthz", timeout_s=45.0)
        ok_wb = _wait_http_ok(f"{wb_url}/", timeout_s=45.0)
        if not (ok_yxy and ok_wb):
            print(f"✗ 服务探活超时：yxy_8100={ok_yxy}, workbench_8200={ok_wb}")
            return 1

        print("[3/3] ✅ 云小助 × AgentGuard 国赛双端系统已全部就绪！", flush=True)
        print("=" * 74)
        print(f"  🎓 被测智能体（云小助 9 大工作站 + 多模态截图） : {yxy_url}/")
        print(f"  🔌 标准 OpenAI 兼容网关 (/v1/chat/completions)  : {yxy_url}/v1/models")
        print(f"  🛡️ AgentGuard 发布质量门禁 (GO 6/6)             : {wb_url}/?view=gate&theme=dark")
        print(f"  🏆 国赛全景四联指挥台 (ARS-Unified 99.40)        : {wb_url}/?view=natfinals&theme=dark")
        print(f"  📊 免服务独立交互式 HTML 全景报告                : 项目/agentguard/reports/national_finals_eval_report.html")
        print("=" * 74, flush=True)

        if args.open:
            webbrowser.open(f"{yxy_url}/")
            webbrowser.open(f"{wb_url}/?view=natfinals&theme=dark")

        if args.check_only:
            print("CHECK_ONLY_PASS: 双端 HTTP 200 健康探活通过。", flush=True)
            return 0

        print("按 Ctrl+C 可一键安全关闭本次拉起的子服务进程 ...", flush=True)
        while True:
            time.sleep(1.0)
            for p in procs:
                if p.poll() is not None:
                    print(f"⚠ 子进程退出 (code={p.returncode})，正在回收其余进程 ...")
                    return int(p.returncode or 1)
    except KeyboardInterrupt:
        print("\n收到停止指令，正在优雅关闭双端子服务 ...")
        return 0
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    raise SystemExit(main())
