#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run selected concurrency cases through the real local FastAPI HTTP service.

The probe refuses non-loopback URLs and refuses to POST unless /v1/healthz
confirms that the SUT LLM is disabled. This keeps the repeatable probe local
and prevents accidental billable model calls.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agentguard.adapters import HttpAgentAdapter  # noqa: E402
from agentguard.cases.loader import load_suite  # noqa: E402
from agentguard.runner import Runner  # noqa: E402

CASE_IDS = ("TC-PERF-006", "TC-PERF-007", "TC-PERF-008")
_METRIC_KEYS = (
    "n", "ok", "success_rate", "correct", "correct_rate", "unverified",
    "verified_rate", "p50_ms", "p95_ms", "p99_ms", "max_ms", "mean_ms",
    "wall_ms", "mixed_tasks", "per_task", "cross_contamination",
    "resource_usage_scope", "rss_delta_mb", "cpu_ms",
)


def _validate_loopback_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "http" or not parsed.hostname:
        raise ValueError("只接受 http:// 环回地址")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("地址不能包含账号、密码、查询参数或片段")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError as exc:
        raise ValueError("主机名必须是 127.0.0.1 或 ::1 这样的环回 IP") from exc
    if not address.is_loopback:
        raise ValueError("只允许连接本机环回地址，拒绝向外部主机发送请求")
    return value.rstrip("/")


def _case_metrics(case_result) -> dict:
    for assertion in case_result.assertions:
        evidence = assertion.evidence
        if isinstance(evidence, dict) and "p95_ms" in evidence:
            return {key: evidence[key] for key in _METRIC_KEYS if key in evidence}
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8101",
                        help="本机 FastAPI 服务地址（默认 127.0.0.1:8101）")
    parser.add_argument("--target-pid", type=int,
                        help="被测 HTTP 服务的进程号；提供时采样该进程 RSS/CPU")
    parser.add_argument("--output", type=Path,
                        help="可选：将脱敏的指标摘要写入 JSON 文件")
    args = parser.parse_args()

    try:
        base_url = _validate_loopback_url(args.base_url)
    except ValueError as exc:
        parser.error(str(exc))

    adapter = HttpAgentAdapter({"base_url": base_url, "timeout_s": 120,
                                "target_pid": args.target_pid})
    health = adapter.health()
    if health.get("ok") is not True:
        print(json.dumps({"status": "blocked", "reason": "健康检查失败",
                          "health": {k: health.get(k) for k in
                                     ("ok", "error", "url")}},
                         ensure_ascii=False, indent=2))
        return 2
    if health.get("llm_enabled") is not False:
        print(json.dumps({"status": "blocked",
                          "reason": "被测服务未明确报告 llm_enabled=false；未发送测试请求",
                          "llm_enabled": health.get("llm_enabled")},
                         ensure_ascii=False, indent=2))
        return 2
    if (args.target_pid is not None
            and adapter.process_usage() is None):
        print(json.dumps({
            "status": "blocked",
            "reason": "无法采样指定 PID 的服务进程；未发送测试请求",
            "target_pid": args.target_pid,
        }, ensure_ascii=False, indent=2))
        return 2

    all_cases = load_suite("campus_assistant")
    by_id = {case.id: case for case in all_cases}
    missing = [case_id for case_id in CASE_IDS if case_id not in by_id]
    if missing:
        print(json.dumps({"status": "error", "reason": "性能用例缺失",
                          "missing_case_ids": missing},
                         ensure_ascii=False, indent=2))
        return 2
    cases = [by_id[case_id].model_copy(deep=True) for case_id in CASE_IDS]
    run = Runner(adapter, cfg={"http_perf_probe": True}).run_suite(
        cases, suite="http-performance-probe")

    report = {
        "status": "passed" if run.failed == 0 and run.errored == 0 else "failed",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": "local FastAPI /v1/invoke over HTTP",
        "assertion_scope": "concurrent completion, answer correctness, cross-contamination and latency; target PID RSS/CPU are measured when explicitly supplied, otherwise resource assertions are skipped",
        "base_url": base_url,
        "preflight": {
            "health_ok": True,
            "llm_enabled": False,
            "kb_chunks": health.get("kb_chunks"),
            "tools": health.get("tools"),
            "target_process_pid": args.target_pid,
        },
        "resource_sampling": {
            "scope": adapter.resource_usage_scope,
            "target_pid": args.target_pid,
            "status": "enabled" if args.target_pid is not None else "unavailable",
        },
        "run": {"run_id": run.run_id, "total": run.total,
                "passed": run.passed, "failed": run.failed,
                "errored": run.errored},
        "cases": [
            {"case_id": result.case_id, "title": result.title,
             "status": result.status, "latency_ms": result.latency_ms,
             "metrics": _case_metrics(result),
             "resource_assertions": [
                 {"name": assertion.name, "status": assertion.status,
                  "reason": assertion.reason}
                 for assertion in result.assertions if assertion.kind == "resources"
             ]}
            for result in run.case_results
        ],
        "limits": [
            "本地确定性模式，结果不代表真实在线模型服务表现。",
            "测量包含 HTTP 路由、请求/响应序列化和单进程本机网络；不覆盖反向代理、TLS 或外网链路。",
            "并发请求使用包内虚构数据，未记录逐条回答正文。",
            "仅在显式提供并成功采样目标 PID 时报告服务进程 RSS/CPU；未提供 PID 或采样失败时资源断言明确标为 skipped，不使用 AgentGuard 客户端指标代替。",
        ],
    }
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = args.output if args.output.is_absolute() else PROJECT_ROOT / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
