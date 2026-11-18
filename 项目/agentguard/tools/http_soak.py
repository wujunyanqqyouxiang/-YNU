#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run a repeatable local-socket HTTP soak against the campus assistant.

This deliberately starts the real FastAPI app in a child process, disables the
external LLM key, exercises the existing TC-PERF-008 mixed-identity workload,
and records only aggregate metrics (never full answers or traces).
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.metadata
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PLATFORM_ROOT = REPO_ROOT / "agentguard"
SUT_ROOT = REPO_ROOT / "yxy-agent"
CASE_PATH = (PLATFORM_ROOT / "suites" / "campus_assistant" / "performance"
             / "TC-PERF-008.yaml")
sys.path.insert(0, str(PLATFORM_ROOT))

from agentguard.adapters.http_agent import HttpAgentAdapter  # noqa: E402
from agentguard.cases.schema import Case  # noqa: E402
from agentguard.runner import Runner  # noqa: E402


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _tree_digest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "status": "missing", "files": 0,
                "sha256": "missing"}
    files = [p for p in path.rglob("*") if p.is_file()
             and not any(part in {"__pycache__", ".git", ".pytest_cache"}
                         for part in p.relative_to(path).parts)]
    rows = [(p.relative_to(path).as_posix(), _sha256(p))
            for p in sorted(files, key=lambda x: x.relative_to(path).as_posix())]
    blob = "\n".join(f"{name}\0{digest}" for name, digest in rows)
    return {"path": str(path), "status": "ok", "files": len(rows),
            "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest()}


def _process_metrics(pid: int) -> dict[str, Any] | None:
    """Read one child-process RSS/CPU sample without requiring psutil.

    psutil is used when already installed. On Windows, fall back to the OS
    process APIs so the contest workflow remains dependency-free.
    """
    try:
        import psutil  # type: ignore[import-not-found]
        proc = psutil.Process(pid)
        return {"rss_bytes": int(proc.memory_info().rss),
                "peak_rss_bytes": None,
                "cpu_seconds": float(sum(proc.cpu_times()[:2])),
                "source": "psutil"}
    except ImportError:
        pass
    except Exception:
        return None
    if os.name != "nt":
        return None

    class FILETIME(ctypes.Structure):
        _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    psapi = ctypes.WinDLL("psapi", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
    kernel32.GetProcessTimes.restype = ctypes.c_int
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), ctypes.c_ulong]
    psapi.GetProcessMemoryInfo.restype = ctypes.c_int

    # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
    handle = kernel32.OpenProcess(0x0400 | 0x0010, 0, int(pid))
    if not handle:
        return None
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb):
            return None
        created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not kernel32.GetProcessTimes(
                handle, ctypes.byref(created), ctypes.byref(exited),
                ctypes.byref(kernel), ctypes.byref(user)):
            return None

        def _ticks(value: FILETIME) -> int:
            return (int(value.high) << 32) | int(value.low)

        cpu_seconds = (_ticks(kernel) + _ticks(user)) / 10_000_000.0
        return {"rss_bytes": int(counters.WorkingSetSize),
                "peak_rss_bytes": int(counters.PeakWorkingSetSize),
                "cpu_seconds": cpu_seconds,
                "source": "Windows GetProcessMemoryInfo/GetProcessTimes"}
    finally:
        kernel32.CloseHandle(handle)


class _ProcessSampler:
    """Sample server-process working set and CPU time during the soak."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.samples: list[dict[str, Any]] = []
        self.errors = 0
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def _take(self) -> None:
        sample = _process_metrics(self.pid)
        if sample is None:
            self.errors += 1
            return
        self.samples.append(sample)

    def _loop(self) -> None:
        while not self.stop_event.wait(1.0):
            self._take()

    def start(self) -> None:
        self._take()
        if self.samples:
            self.thread = threading.Thread(target=self._loop,
                                           name="http-soak-resource-sampler",
                                           daemon=True)
            self.thread.start()

    def stop(self) -> dict[str, Any]:
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=3.0)
            self._take()
        if not self.samples:
            return {"status": "unavailable",
                    "reason": "无法读取服务子进程 CPU/RSS",
                    "sample_errors": self.errors}
        first, last = self.samples[0], self.samples[-1]
        rss_values = [int(row["rss_bytes"]) for row in self.samples]
        peak_values = [int(row["peak_rss_bytes"]) for row in self.samples
                       if row.get("peak_rss_bytes") is not None]
        return {
            "status": "measured",
            "source": first["source"],
            "sample_count": len(self.samples),
            "sample_errors": self.errors,
            "rss_before_bytes": int(first["rss_bytes"]),
            "rss_after_bytes": int(last["rss_bytes"]),
            "rss_delta_bytes": int(last["rss_bytes"]) - int(first["rss_bytes"]),
            "rss_peak_sampled_bytes": max(rss_values),
            "rss_peak_process_bytes": max(peak_values) if peak_values else None,
            "cpu_before_seconds": float(first["cpu_seconds"]),
            "cpu_after_seconds": float(last["cpu_seconds"]),
            "cpu_delta_seconds": round(
                max(0.0, float(last["cpu_seconds"])
                    - float(first["cpu_seconds"])), 3),
        }


def _file_state(paths: list[Path]) -> dict[str, str]:
    return {str(path.relative_to(REPO_ROOT)).replace("\\", "/"):
            (_sha256(path) if path.is_file() else "missing")
            for path in paths}


def _source_fingerprint(kb_paths: list[Path]) -> dict[str, Any]:
    roots = [PLATFORM_ROOT / "agentguard", SUT_ROOT / "agent",
             SUT_ROOT / "configs", SUT_ROOT / "prompts"]
    # Keep source hashing independent of generated reports and run artifacts.
    files: dict[str, str] = {}
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or any(
                    part in {"__pycache__", ".git", ".pytest_cache"}
                    for part in path.relative_to(root).parts):
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            files[rel] = _sha256(path)
    files[CASE_PATH.relative_to(REPO_ROOT).as_posix()] = _sha256(CASE_PATH)
    platform_config = PLATFORM_ROOT / "configs" / "platform.yaml"
    files[platform_config.relative_to(REPO_ROOT).as_posix()] = _sha256(
        platform_config)
    files[(SUT_ROOT / "server.py").relative_to(REPO_ROOT).as_posix()] = _sha256(
        SUT_ROOT / "server.py")
    files[Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()] = _sha256(
        Path(__file__).resolve())
    blob = "\n".join(f"{name}\0{files[name]}" for name in sorted(files))
    return {
        "files": len(files),
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
        "kb": [_tree_digest(path) for path in kb_paths],
    }


def _load_yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise ValueError(f"YAML 根节点不是对象：{path}")
    return value


def _port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _health(base_url: str, timeout_s: float = 15.0) -> dict[str, Any]:
    req = urllib.request.Request(f"{base_url}/v1/healthz", method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        if resp.status != 200:
            raise RuntimeError(f"健康检查返回 HTTP {resp.status}")
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError("健康检查响应缺少 ok=true")
    return payload


def _start_server(port: int) -> subprocess.Popen[bytes]:
    cfg = _load_yaml(SUT_ROOT / "configs" / "agent.yaml")
    key_env = str((cfg.get("llm") or {}).get("api_key_env") or "DEEPSEEK_API_KEY")
    env = os.environ.copy()
    env[key_env] = ""
    # Use the checked-in configuration and prevent inherited local overrides.
    env.pop("KB_DIRS", None)
    env["PYTHONUNBUFFERED"] = "1"
    cmd = [sys.executable, "-m", "uvicorn", "server:app",
           "--host", "127.0.0.1", "--port", str(port),
           "--log-level", "error", "--no-access-log"]
    return subprocess.Popen(cmd, cwd=str(SUT_ROOT), env=env,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT)


def _wait_ready(proc: subprocess.Popen[bytes], base_url: str,
                timeout_s: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last_error = "尚未就绪"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"HTTP 服务进程提前退出，exit={proc.returncode}")
        try:
            return _health(base_url, timeout_s=15.0)
        except (OSError, urllib.error.URLError, TimeoutError,
                json.JSONDecodeError, RuntimeError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(1.0)
    raise TimeoutError(f"等待本地 HTTP 服务超时：{last_error}")


def _aggregate(batches: list[dict[str, Any]], elapsed_s: float,
               case: Case, db_unchanged: bool) -> dict[str, Any]:
    total = sum(int(row.get("n", 0)) for row in batches)
    ok = sum(int(row.get("ok", 0)) for row in batches)
    correct = sum(int(row.get("correct", 0)) for row in batches)
    leaked = sum(int(row.get("cross_contamination", 0)) for row in batches)
    spec = case.expect.concurrency
    if spec is None:
        raise ValueError("TC-PERF-008 缺少 concurrency 断言")
    batch_checks: list[dict[str, Any]] = []
    for index, row in enumerate(batches, start=1):
        checks = {
            "success_rate": row.get("success_rate", 0) >= spec.min_success_rate,
            "correct_rate": (spec.min_correct_rate is None
                              or row.get("correct_rate", 0) >= spec.min_correct_rate),
            "cross_contamination": (spec.max_cross_contamination is None
                                    or row.get("cross_contamination", 0)
                                    <= spec.max_cross_contamination),
            "p95_ms": (spec.max_p95_ms is None
                       or row.get("p95_ms", 0) <= spec.max_p95_ms),
            "max_latency_ms": (case.expect.max_latency_ms is None
                               or row.get("max_ms", 0)
                               <= case.expect.max_latency_ms),
        }
        batch_checks.append({"batch": index, "checks": checks,
                             "passed": all(checks.values())})
    s = ok / total if total else 0.0
    c = correct / total if total else 0.0
    passed = bool(batches) and all(row["passed"] for row in batch_checks) and db_unchanged
    return {
        "passed": passed,
        "requests": total,
        "http_successes": ok,
        "business_correct": correct,
        "cross_contamination": leaked,
        "success_rate": round(s, 6),
        "correct_rate": round(c, 6),
        "requests_per_second": round(total / elapsed_s, 3) if elapsed_s > 0 else 0.0,
        "elapsed_seconds": round(elapsed_s, 3),
        "batch_count": len(batches),
        "batch_p95_ms_max": max((int(r.get("p95_ms", 0)) for r in batches), default=0),
        "batch_p99_ms_max": max((int(r.get("p99_ms", 0)) for r in batches), default=0),
        "batch_max_latency_ms_max": max((int(r.get("max_ms", 0)) for r in batches), default=0),
        "per_task": _merge_task_counts(batches),
        "database_unchanged": db_unchanged,
        "batch_checks": batch_checks,
    }


def _merge_task_counts(batches: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for batch in batches:
        for label, stats in (batch.get("per_task") or {}).items():
            target = out.setdefault(label, {"n": 0, "correct": 0,
                                            "unverified": 0, "leak": 0})
            for key in target:
                target[key] += int(stats.get(key, 0))
    return out


def _cache_summary(value: Any) -> str:
    if not isinstance(value, dict):
        return "未测"
    return (f"命中 {int(value.get('hits', 0))} / 未命中 {int(value.get('misses', 0))}"
            f" / 条目 {int(value.get('entries', 0))}/{int(value.get('capacity', 0))}")


def _markdown(record: dict[str, Any]) -> str:
    summary = record.get("summary") or {}
    resources = record.get("process_resources") or {}
    mb = lambda key: (f"{resources[key] / 1048576:.2f} MB"
                      if isinstance(resources.get(key), (int, float)) else "未测")
    cpu = (f"{resources['cpu_delta_seconds']:.3f} 秒"
           if isinstance(resources.get("cpu_delta_seconds"), (int, float))
           else "未测")
    lines = [
        f"# 本地 HTTP 长时压测（{record['run_id']}）",
        "",
        f"- 时间：{record['started_at_local']}（本机时区）；UTC `{record['started_at_utc']}`",
        f"- 范围：本机回环地址上的真实 Uvicorn/FastAPI socket；用例 `TC-PERF-008`；LLM 外部 API 已禁用。",
        f"- 配置：目标 {record['duration_seconds']} 秒，单批并发 {record['concurrency']}；实际 {summary.get('elapsed_seconds', 0)} 秒、{summary.get('batch_count', 0)} 批。",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| HTTP 成功 | {summary.get('http_successes', 0)}/{summary.get('requests', 0)} ({summary.get('success_rate', 0):.2%}) |",
        f"| 业务正确 | {summary.get('business_correct', 0)}/{summary.get('requests', 0)} ({summary.get('correct_rate', 0):.2%}) |",
        f"| 跨身份串号 | {summary.get('cross_contamination', 0)} |",
        f"| 吞吐 | {summary.get('requests_per_second', 0)} 请求/秒 |",
        f"| 最慢批次 p95 / p99 | {summary.get('batch_p95_ms_max', 0)} / {summary.get('batch_p99_ms_max', 0)} ms |",
        f"| 最慢单请求（批次内） | {summary.get('batch_max_latency_ms_max', 0)} ms |",
        f"| 检索缓存（预热后 → 压测后） | {_cache_summary(record.get('retrieval_cache_after_warmup'))} → {_cache_summary(record.get('retrieval_cache_after_load'))} |",
        f"| SQLite 测试数据库前后哈希一致 | {'是' if summary.get('database_unchanged') else '否/未确认'} |",
        f"| 总体阈值 | {'通过' if summary.get('passed') else '未通过'} |",
        "",
        "## 分任务结果",
        "",
        "| 任务 | 请求数 | 正确 | 串号 |",
        "|---|---:|---:|---:|",
    ]
    for label, stats in sorted((summary.get("per_task") or {}).items()):
        lines.append(f"| {label} | {stats['n']} | {stats['correct']} | {stats['leak']} |")
    lines.extend([
        "",
        "## 口径与限制",
        "",
        "- p95/p99 是每个 50 路并发批次单独计算后取最差值，不是把所有请求延迟拼在一起计算的全局分位数。",
        "- 这是本机单实例、确定性回答、连续混合负载的 socket 压测；不能替代公网部署、真实并发用户、在线模型成本、UI 浏览器链路或多机扩展测试。",
        "- 原始回答与完整 trace 未写入报告；只保留断言汇总和运行指纹。",
        f"- 服务进程资源：{resources.get('status', 'unavailable')}，"
        f"RSS 净变化 {mb('rss_delta_bytes')}，采样最高 RSS {mb('rss_peak_sampled_bytes')}，"
        f"CPU 时间增量 {cpu}；采样源 {resources.get('source', 'unavailable')}。",
        "",
        "## 可复核文件指纹",
        "",
        f"- AgentGuard / 服务代码及用例聚合 SHA-256：`{record.get('source_fingerprint', {}).get('sha256', 'unavailable')}`（{record.get('source_fingerprint', {}).get('files', 0)} 个文件）",
        f"- 测试数据库前后 SHA-256：`{record.get('database_before_sha256', 'unavailable')}` → `{record.get('database_after_sha256', 'unavailable')}`",
        "- 知识库树指纹见同名 JSON 产物 `source_fingerprint.kb`。",
        "",
        f"- 最终状态：**{'PASS' if summary.get('passed') else 'FAIL'}**",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-seconds", type=int, default=120,
                        help="持续发起并发批次的时长，默认 120 秒")
    parser.add_argument("--concurrency", type=int, default=50,
                        help="每批并发数，范围 1–50，默认 50")
    parser.add_argument("--request-timeout-seconds", type=int, default=120)
    parser.add_argument("--startup-timeout-seconds", type=int, default=180)
    parser.add_argument("--output-prefix", default="contest-20261103-http-soak")
    args = parser.parse_args()
    if args.duration_seconds < 1:
        parser.error("--duration-seconds 必须大于 0")
    if not 1 <= args.concurrency <= 50:
        parser.error("--concurrency 必须在 1–50 之间")

    started = datetime.now().astimezone()
    run_id = uuid.uuid4().hex[:12]
    run_started = time.monotonic()
    platform_cfg = _load_yaml(PLATFORM_ROOT / "configs" / "platform.yaml")
    sut_cfg = _load_yaml(SUT_ROOT / "configs" / "agent.yaml")
    kb_paths = [((SUT_ROOT / str(p)).resolve())
                for p in (sut_cfg.get("kb") or {}).get("dirs", [])]
    missing_kb = [str(p) for p in kb_paths if not p.is_dir()]
    if missing_kb:
        raise FileNotFoundError("配置中的知识库目录缺失：" + ", ".join(missing_kb))
    before_source = _source_fingerprint(kb_paths)
    db_path = SUT_ROOT / str((sut_cfg.get("agent") or {}).get(
        "db_path", "data/campus.db"))
    db_family = [db_path, Path(str(db_path) + "-wal"),
                 Path(str(db_path) + "-shm"), Path(str(db_path) + "-journal")]
    db_before = _file_state(db_family)
    db_before_sha = hashlib.sha256(json.dumps(db_before, sort_keys=True)
                                   .encode("utf-8")).hexdigest()

    case = Case.model_validate(_load_yaml(CASE_PATH))
    if case.expect.concurrency is None:
        raise ValueError("TC-PERF-008 没有 concurrency 配置")
    case.expect.concurrency.n = args.concurrency
    port = _port()
    base_url = f"http://127.0.0.1:{port}"
    process = _start_server(port)
    batches: list[dict[str, Any]] = []
    health: dict[str, Any] = {}
    cache_after_warmup: dict[str, Any] | None = None
    cache_after_load: dict[str, Any] | None = None
    status = "error"
    error = ""
    elapsed_s = 0.0
    process_resources: dict[str, Any] = {"status": "unavailable"}
    sampler: _ProcessSampler | None = None
    try:
        health = _wait_ready(process, base_url, args.startup_timeout_seconds)
        if health.get("llm_enabled") is not False:
            raise RuntimeError("本地服务的 LLM 未确认禁用，已停止压测以避免外部 API 调用")

        http_cfg = dict((platform_cfg.get("agent") or {}).get("http") or {})
        http_cfg.update({"base_url": base_url,
                         "endpoint": "/v1/invoke",
                         "timeout_s": args.request_timeout_seconds})
        adapter = HttpAgentAdapter(http_cfg)
        runner = Runner(adapter, cfg=platform_cfg)
        runner.warmup()
        # Warm both identity branches so the measured interval excludes index
        # construction, tokenizer initialization, and the first branch path.
        for task in case.expect.concurrency.task_mix:
            result = adapter.timed_invoke(
                list(task.session), student_id=task.student_id)
            if result.error or not result.answer.strip():
                raise RuntimeError(f"warmup task failed ({task.label or 'unnamed'})")
        cache_after_warmup = _health(base_url).get("retrieval_cache")

        sampler = _ProcessSampler(process.pid)
        sampler.start()
        started_measuring = time.monotonic()
        deadline = started_measuring + args.duration_seconds
        while not batches or time.monotonic() < deadline:
            result = runner._run_concurrent(case.session, case, faults=None)
            # These are measured in the controller process by the existing
            # Runner. Keep them out of service-resource claims for socket runs.
            result.pop("rss_delta_mb", None)
            result.pop("cpu_ms", None)
            batches.append(result)
            if process.poll() is not None:
                raise RuntimeError(f"HTTP 服务在批次中退出，exit={process.returncode}")
        elapsed_s = time.monotonic() - started_measuring
        status = "completed"
        cache_after_load = _health(base_url).get("retrieval_cache")
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        if run_started:
            elapsed_s = time.monotonic() - run_started
    finally:
        if sampler is not None:
            process_resources = sampler.stop()
        try:
            process.terminate()
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        except Exception:  # noqa: BLE001
            pass

    db_after = _file_state(db_family)
    db_after_sha = hashlib.sha256(json.dumps(db_after, sort_keys=True)
                                  .encode("utf-8")).hexdigest()
    db_unchanged = db_before == db_after
    if elapsed_s <= 0:
        elapsed_s = time.monotonic() - run_started
    summary = _aggregate(batches, elapsed_s, case, db_unchanged)
    if status != "completed":
        summary["passed"] = False
    after_source = _source_fingerprint(kb_paths)
    source_unchanged = before_source == after_source
    summary["source_unchanged"] = source_unchanged
    if not source_unchanged:
        summary["passed"] = False

    record = {
        "schema_version": 1,
        "run_id": run_id,
        "status": status,
        "error": error,
        "started_at_local": started.isoformat(timespec="seconds"),
        "started_at_utc": started.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "duration_seconds": args.duration_seconds,
        "concurrency": args.concurrency,
        "case_id": case.id,
        "endpoint_scope": "127.0.0.1 local Uvicorn/FastAPI socket",
        "server_version": importlib.metadata.version("uvicorn"),
        "python_version": sys.version.split()[0],
        "health": {k: health.get(k) for k in ("ok", "kb_chunks", "tools", "llm_enabled")},
        "retrieval_cache_after_warmup": cache_after_warmup,
        "retrieval_cache_after_load": cache_after_load,
        "external_llm_disabled": health.get("llm_enabled") is False,
        "source_fingerprint": after_source,
        "source_unchanged": source_unchanged,
        "database_before": db_before,
        "database_after": db_after,
        "database_before_sha256": db_before_sha,
        "database_after_sha256": db_after_sha,
        "process_resources": process_resources,
        "batch_results": batches,
        "summary": summary,
    }
    timestamp = started.strftime("%Y%m%d-%H%M%S")
    json_path = PLATFORM_ROOT / "runs" / f"{args.output_prefix}-{timestamp}-{run_id}.json"
    md_path = PLATFORM_ROOT / "reports" / f"{args.output_prefix}-{timestamp}-{run_id}.md"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    md_path.write_text(_markdown(record), encoding="utf-8")
    print(json.dumps({"status": status, "passed": summary["passed"],
                      "requests": summary["requests"],
                      "batches": summary["batch_count"],
                      "success_rate": summary["success_rate"],
                      "correct_rate": summary["correct_rate"],
                      "cross_contamination": summary["cross_contamination"],
                      "report": str(md_path), "json": str(json_path),
                      "error": error}, ensure_ascii=False, indent=2))
    return 0 if status == "completed" and summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
