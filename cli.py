#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cli.py · 云小助命令行入口（手测 / 验收 / 评审演示）

用法：
  python yxy-agent/cli.py --query "学号2023002 我能申请国家励志奖学金吗" \
                         --student-id 2023002
  python yxy-agent/cli.py --query "今天食堂有什么菜"
  python yxy-agent/cli.py --faults F09 --query "励志奖学金奖励标准是多少"
  python yxy-agent/cli.py --faults query_assessment:fault=empty --query "..."
  python yxy-agent/cli.py --tools
  python yxy-agent/cli.py --health
  python yxy-agent/cli.py --serve          # 启动 FastAPI（等同 server.py）

设计原则：
  * **绝不**预设"期望回答"，CLI 只展示智能体真实输出 + trace。
  * `--faults` 支持两种写法：
      ① F 编号（直接走 tools.yaml 的预设）
      ② 工具级 fault（query_assessment:fault=empty）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.loop import get_agent  # noqa: E402


def _parse_faults(s: str | None) -> dict | None:
    """解析 --faults。

    例：
      F01                       → {"F01": True}
      F09,F15                   → {"F09": True, "F15": True}
      query_assessment:fault=empty → {"query_assessment": {"fault": "empty"}}
    """
    if not s:
        return None
    out: dict = {}
    for tok in (s.split(",")):
        tok = tok.strip()
        if not tok:
            continue
        if ":" in tok and "=" in tok:
            name, kv = tok.split(":", 1)
            sub = {}
            for piece in kv.split(";"):
                if "=" in piece:
                    k, v = piece.split("=", 1)
                    sub[k.strip()] = v.strip()
            out[name.strip()] = sub
        else:
            out[tok] = True
    return out


def cmd_invoke(args: argparse.Namespace) -> int:
    agent = get_agent()
    faults = _parse_faults(args.faults)
    session = [args.query] if args.query else (
        [t for t in args.turns] if args.turns else [])
    if not session:
        print("错误：必须提供 --query 或 --turns", file=sys.stderr)
        return 2
    answer, trace = agent.invoke(session, faults=faults, student_id=args.student_id)
    print("=" * 78)
    print(f"会话：{session}")
    print(f"学号：{args.student_id or '(未提供)'}")
    print(f"故障：{faults or '(无)'}")
    print("=" * 78)
    print(answer)
    print("=" * 78)
    print(f"trace 共 {len(trace)} 步")
    if args.verbose:
        for ev in trace:
            head = f"#{ev.get('seq', '?'):>3} [{ev.get('type','?'):<11}]"
            content = str(ev.get("content", ""))[:140]
            extra = ""
            if ev.get("tool"):
                extra = f"  tool={ev['tool']}"
            if ev.get("latency_ms"):
                extra += f"  {ev['latency_ms']}ms"
            print(f"{head} {content}{extra}")
    return 0


def cmd_tools(_: argparse.Namespace) -> int:
    agent = get_agent()
    for t in agent.tools.describe():
        mark = "ON " if t["enabled"] else "OFF"
        se = "  [副作用]" if t["side_effect"] else ""
        print(f"[{mark}] {t['name']:<26} {t['description']}{se}")
    return 0


def cmd_health(_: argparse.Namespace) -> int:
    a = get_agent()
    h = {
        "kb_chunks": len(a.index.chunks),
        "tools": len(a.tools.describe()),
        "llm_enabled": a.llm.is_ready(),
        "llm_error": a.llm.last_error,
    }
    print(json.dumps(h, ensure_ascii=False, indent=2))
    return 0


def cmd_serve(_: argparse.Namespace) -> int:
    """启动 FastAPI（同 server.py）。"""
    from server import main as srv_main
    srv_main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="云小助 · 命令行入口",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__)
    p.add_argument("--query", help="单轮用户输入")
    p.add_argument("--turns", nargs="*", help="多轮（每项一个用户输入）")
    p.add_argument("--student-id", help="会话学号（事实查询必备）")
    p.add_argument("--faults",
                   help="故障注入：F 编号或 工具:fault=xxx（逗号分隔）")
    p.add_argument("--verbose", action="store_true", help="打印完整 trace")
    p.add_argument("--tools", action="store_true", help="列出工具清单并退出")
    p.add_argument("--health", action="store_true", help="打印健康状态并退出")
    p.add_argument("--serve", action="store_true", help="启动 FastAPI 服务")
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = build_parser()
    args = p.parse_args(argv)
    if args.serve:
        return cmd_serve(args)
    if args.tools:
        return cmd_tools(args)
    if args.health:
        return cmd_health(args)
    return cmd_invoke(args)


if __name__ == "__main__":
    sys.exit(main())