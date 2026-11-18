#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start a local-only, no-LLM API service for the HTTP performance probe.

This test entry point leaves the packaged agent configuration untouched. It
forces the service process into deterministic no-LLM mode and disables only the
background activity refresh so the probe cannot trigger unrelated network work.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

AGENTGUARD_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = AGENTGUARD_ROOT.parent
SUT_ROOT = PROJECT_ROOT / "yxy-agent"
if str(SUT_ROOT) not in sys.path:
    sys.path.insert(0, str(SUT_ROOT))

# The key is cleared inside this process even if the parent shell has a key.
os.environ["DEEPSEEK_API_KEY"] = ""

import server  # noqa: E402
import uvicorn  # noqa: E402


def _disabled_refresh_settings() -> tuple[bool, Path, float]:
    return False, SUT_ROOT / "data" / "campus_activities.json", 6.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18101,
                        help="本机测试端口，默认 18101")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1 到 65535 之间")

    # Patch only this test process; the source config remains unchanged.
    server._activity_refresh_settings = _disabled_refresh_settings
    print(f"HTTP 性能测试服务：127.0.0.1:{args.port}；PID={os.getpid()}；"
          "LLM 与后台活动刷新均关闭。", flush=True)
    uvicorn.run(server.app, host="127.0.0.1", port=args.port,
                log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
