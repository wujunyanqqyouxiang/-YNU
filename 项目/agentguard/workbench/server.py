#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""workbench/server.py · 云小助 × AgentGuard 开发测试工作台（FastAPI + SSE）

定位：
  * 面向开发与测试人员的独立可视化工作台（默认 http://127.0.0.1:8200/），
    与面向用户的聊天界面（8100）完全分离。
  * 零侵入现有核心引擎与 provenance 校验（不修改 agentguard/agentguard/**）。
  * 全程严格单进程串行执行，避免与本机其它计算任务争抢资源。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

WORKBENCH_DIR = Path(__file__).resolve().parent
PKG_DIR = WORKBENCH_DIR.parent                   # .../项目/agentguard
REPO_DIR = PKG_DIR.parent                        # .../项目
SUT_DIR = REPO_DIR / "yxy-agent"
RUNS_DIR = PKG_DIR / "runs"
TESTS_DIR = PKG_DIR / "tests"
SUITES_DIR = PKG_DIR / "suites"
UI_INDEX = WORKBENCH_DIR / "ui" / "index.html"

if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))
if str(SUT_DIR) not in sys.path:
    sys.path.insert(0, str(SUT_DIR))

from agentguard.adapters.local_agent import LocalAgentAdapter  # noqa: E402
from agentguard.analysis import AttributionError, load_root_causes  # noqa: E402
from agentguard.assertions import build_context, run_assertions, synthesize  # noqa: E402
from agentguard.cases import CaseLoadError, load_suite  # noqa: E402
from agentguard.cases.schema import (  # noqa: E402
    Expect,
    NoSideEffectExpect,
    ToolCallExpect,
    default_template_ctx,
)
from agentguard.config import adapter_cfg, load_judge_cfg, load_platform  # noqa: E402
from agentguard.judge import Judge  # noqa: E402
from agentguard.models import (  # noqa: E402
    DIMENSIONS,
    DIMENSION_LABELS,
    CaseResult,
    RunResult,
)
from agentguard.mutator.faults import FAULT_SPECS  # noqa: E402
from agentguard.mutator.mutator import mutation_rows  # noqa: E402
from agentguard.provenance import runtime_data_summary  # noqa: E402
from agentguard.report.render import render_html, render_json, render_markdown  # noqa: E402
from agentguard.runner import Runner  # noqa: E402
from agentguard.scoring import build_manual_fp, compute_ars, compute_suite_metrics  # noqa: E402


# ────────────────────────────────────────────────────────── 公共安全工具

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_PYTEST_NODE_RE = re.compile(
    r"^(tests/[^\s:]+\.py::[^\s]+)\s+(PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)\b"
)


def _atomic_write_text(path: Path, text: str) -> None:
    """使用临时文件 + os.replace 原子落盘，兼容 exFAT 防止截断报错。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "wb") as f:
        f.write(text.encode("utf-8"))
    os.replace(tmp, path)


def _validate_suite_name(suite: str) -> Path:
    if not _SAFE_NAME_RE.match(suite) or ".." in suite:
        raise HTTPException(status_code=400, detail=f"非法套件名称：{suite}")
    target = (SUITES_DIR / suite).resolve()
    if target.parent != SUITES_DIR.resolve() or not target.is_dir():
        raise HTTPException(status_code=404, detail=f"套件不存在：{suite}")
    return target


def _validate_run_filename(filename: str) -> Path:
    if not _SAFE_NAME_RE.match(filename) or ".." in filename or not filename.endswith(".json"):
        raise HTTPException(status_code=400, detail=f"非法快照文件名：{filename}")
    target = (RUNS_DIR / filename).resolve()
    if target.parent != RUNS_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail=f"快照不存在：{filename}")
    return target


def _latency_stats(latencies: list[int]) -> dict[str, int]:
    if not latencies:
        return {"count": 0, "avg_ms": 0, "p50_ms": 0, "p95_ms": 0, "max_ms": 0}
    s = sorted(int(x) for x in latencies)
    n = len(s)
    p50 = s[min(n - 1, int(round(0.50 * (n - 1))))]
    p95 = s[min(n - 1, int(round(0.95 * (n - 1))))]
    return {
        "count": n,
        "avg_ms": int(round(statistics.mean(s))),
        "p50_ms": p50,
        "p95_ms": p95,
        "max_ms": s[-1],
    }


def _normalize_faults(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    if isinstance(raw, list):
        d = {str(fid).strip(): True for fid in raw if str(fid).strip()}
        return d or None
    if isinstance(raw, dict):
        return {k: v for k, v in raw.items() if v is not None and v is not False} or None
    return None


def _expect_kinds(expect: Expect) -> list[str]:
    kinds: list[str] = []
    for k in (
        "tool_calls", "contains", "not_contains",
        "conclusion_contains", "conclusion_not_contains",
        "judge", "rag", "semantic", "security_goal",
        "semantic_facts", "fact_equals", "numeric_fact",
        "no_side_effect", "max_latency_ms", "concurrency",
        "resources", "custom", "trace",
    ):
        val = getattr(expect, k, None)
        if val:
            kinds.append(k)
    return kinds


# ────────────────────────────────────────────────────────── 单例适配器/引擎

class _EngineHolder:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._exec_lock = threading.RLock()
        self._adapter: LocalAgentAdapter | None = None
        self._platform: dict[str, Any] | None = None
        self._runner_det: Runner | None = None
        self._runner_judge: Runner | None = None

    def platform(self) -> dict[str, Any]:
        with self._lock:
            if self._platform is None:
                self._platform = load_platform()
            return self._platform

    def adapter(self) -> LocalAgentAdapter:
        with self._lock:
            if self._adapter is None:
                p = load_platform()
                self._platform = p
                self._adapter = LocalAgentAdapter(adapter_cfg(p, "local"))
            return self._adapter

    def runner(self, *, use_judge: bool = False) -> Runner:
        ad = self.adapter()
        p = self.platform()
        cfg = {
            "seed": (p.get("run") or {}).get("seed"),
            "assertions": p.get("assertions") or {},
            "mutation": p.get("mutation") or {},
        }
        with self._lock:
            if use_judge:
                if self._runner_judge is None:
                    self._runner_judge = Runner(ad, cfg=cfg, judge=Judge(load_judge_cfg()))
                return self._runner_judge
            if self._runner_det is None:
                self._runner_det = Runner(ad, cfg=cfg, judge=None)
            return self._runner_det


_ENGINE = _EngineHolder()


# ────────────────────────────────────────────────────────── 后台串行任务管理器

@dataclass
class WorkbenchJob:
    job_id: str
    kind: str                   # suite_run | mutation | pytest | wechat_audit
    title: str
    status: str = "queued"      # queued | running | done | error | cancelled
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    started_at: str | None = None
    finished_at: str | None = None
    total: int = 0
    completed: int = 0
    passed: int = 0
    failed: int = 0
    errored: int = 0
    error: str | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    active_proc: subprocess.Popen[str] | None = None

    def emit(self, event_type: str, data: dict[str, Any]) -> None:
        with self.lock:
            self.events.append({
                "seq": len(self.events),
                "type": event_type,
                "ts": datetime.now().strftime("%H:%M:%S.%f")[:-3],
                "data": data,
            })

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "job_id": self.job_id,
                "kind": self.kind,
                "title": self.title,
                "status": self.status,
                "created_at": self.created_at,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "total": self.total,
                "completed": self.completed,
                "passed": self.passed,
                "failed": self.failed,
                "errored": self.errored,
                "error": self.error,
                "summary": dict(self.summary),
                "events_count": len(self.events),
                "result": dict(self.result),
            }


class JobManager:
    """保证全工作台同时只有一个重任务在单线程内运行（保护宿主机负载）。"""

    def __init__(self, max_jobs: int = 30) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, WorkbenchJob] = {}
        self._order: deque[str] = deque()
        self._max_jobs = max_jobs
        self._active_job_id: str | None = None

    def get(self, job_id: str) -> WorkbenchJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def active_summary(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._active_job_id:
                return None
            j = self._jobs.get(self._active_job_id)
            if not j or j.status not in ("queued", "running"):
                return None
            return {
                "job_id": j.job_id,
                "kind": j.kind,
                "title": j.title,
                "status": j.status,
                "completed": j.completed,
                "total": j.total,
            }

    def start_job(self, kind: str, title: str, total: int,
                  fn: Any) -> WorkbenchJob:
        with self._lock:
            if self._active_job_id:
                cur = self._jobs.get(self._active_job_id)
                if cur and cur.status in ("queued", "running"):
                    raise HTTPException(
                        status_code=409,
                        detail=f"当前已有测试任务正在运行（{cur.title}），请等待完成或先点击停止。",
                    )
            job_id = uuid.uuid4().hex[:10]
            job = WorkbenchJob(job_id=job_id, kind=kind, title=title, total=total)
            self._jobs[job_id] = job
            self._order.append(job_id)
            while len(self._order) > self._max_jobs:
                old_id = self._order.popleft()
                if old_id != job_id:
                    self._jobs.pop(old_id, None)
            self._active_job_id = job_id

        def _runner_wrap() -> None:
            with job.lock:
                job.status = "running"
                job.started_at = datetime.now().isoformat(timespec="seconds")
            job.emit("job_start", {"job_id": job.job_id, "kind": kind, "title": title, "total": total})
            try:
                with _ENGINE._exec_lock:
                    fn(job)
                with job.lock:
                    if job.cancel_event.is_set() and job.status == "running":
                        job.status = "cancelled"
                    elif job.status == "running":
                        job.status = "done"
                    job.finished_at = datetime.now().isoformat(timespec="seconds")
                if job.status == "cancelled":
                    job.emit("job_cancelled", job.snapshot())
                else:
                    job.emit("job_done", job.snapshot())
            except Exception as exc:                              # noqa: BLE001
                with job.lock:
                    job.status = "error"
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.finished_at = datetime.now().isoformat(timespec="seconds")
                job.emit("job_error", {"error": job.error, **job.snapshot()})
            finally:
                with self._lock:
                    if self._active_job_id == job_id:
                        self._active_job_id = None

        t = threading.Thread(target=_runner_wrap, name=f"ag-wb-{job_id}", daemon=True)
        t.start()
        return job

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = self.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"任务不存在：{job_id}")
        job.cancel_event.set()
        proc = job.active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:                                   # noqa: BLE001
                pass
        return {"job_id": job_id, "cancelling": True}


_JOBS = JobManager()


# ────────────────────────────────────────────────────────── 请求体定义

class RunOneReq(BaseModel):
    suite: str = "campus_assistant"
    case_id: str
    faults: dict[str, Any] | list[str] | None = None
    use_judge: bool = False


class StartRunReq(BaseModel):
    suite: str = "campus_assistant"
    case_ids: list[str] | None = None
    dimensions: list[str] | None = None
    severities: list[str] | None = None
    keyword: str | None = None
    faults: dict[str, Any] | list[str] | None = None
    use_judge: bool = False
    save_name: str | None = None


class StartMutationReq(BaseModel):
    suite: str = "smoke"
    fault_ids: list[str] = Field(default_factory=lambda: ["F01", "F02", "F06", "F15"])
    dimensions: list[str] | None = None
    case_ids: list[str] | None = None
    limit: int | None = Field(default=None, ge=1, le=300)


class PlaygroundAssertions(BaseModel):
    must_tools: list[str] = Field(default_factory=list)
    forbid_tools: list[str] = Field(default_factory=list)
    contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)
    conclusion_contains: list[str] = Field(default_factory=list)
    conclusion_not_contains: list[str] = Field(default_factory=list)
    max_latency_ms: int | None = Field(default=None, ge=1)
    no_side_effect_allowed: list[str] | None = None


class PlaygroundInvokeReq(BaseModel):
    turns: list[str] | str
    student_id: str | None = None
    faults: dict[str, Any] | list[str] | None = None
    compare_healthy: bool = False
    assertions: PlaygroundAssertions | None = None


class StartPytestReq(BaseModel):
    files: list[str] = Field(default_factory=list)
    keyword: str | None = None


class WeChatAuditReq(BaseModel):
    category: str | None = None
    limit: int | None = Field(default=None, ge=1, le=200)


class HistoryCompareReq(BaseModel):
    baseline: str
    candidate: str


# ────────────────────────────────────────────────────────── 数据读取辅助

def _wechat_diagnostics_summary() -> dict[str, Any]:
    from agent.activity_sources import _missing_catalog_reference_urls  # noqa: PLC0415

    wechat_path = SUT_DIR / "data" / "campus_wechat_accounts.json"
    act_path = SUT_DIR / "data" / "campus_activities.json"

    accounts = json.loads(wechat_path.read_text(encoding="utf-8")) if wechat_path.is_file() else []
    cat = json.loads(act_path.read_text(encoding="utf-8")) if act_path.is_file() else {"items": [], "sources": []}
    items = cat.get("items") or []
    sources = cat.get("sources") or []

    by_category: dict[str, int] = {}
    for a in accounts:
        c = str(a.get("category") or "未分类")
        by_category[c] = by_category.get(c, 0) + 1

    missing_urls = _missing_catalog_reference_urls(cat) if items else []
    raw_combined = (
        (wechat_path.read_text(encoding="utf-8") if wechat_path.is_file() else "")
        + (act_path.read_text(encoding="utf-8") if act_path.is_file() else "")
    )
    forbidden_hits = {
        term: raw_combined.count(term)
        for term in ("文典楼", "知远楼")
    }
    as_of = str(cat.get("as_of") or datetime.now().strftime("%Y-%m-%d"))
    upcoming_cnt = sum(
        1 for it in items
        if (it.get("end_date") or it.get("start_date") or "") >= as_of
        and it.get("registration_status") != "closed"
    )
    return {
        "accounts_count": len(accounts),
        "by_category": by_category,
        "activities_count": len(items),
        "upcoming_count": upcoming_cnt,
        "sources_count": len(sources),
        "synced_at": cat.get("synced_at"),
        "as_of": cat.get("as_of"),
        "missing_reference_urls_count": len(missing_urls),
        "forbidden_building_hits": forbidden_hits,
        "accounts": accounts,
    }


def _scan_suites_overview() -> list[dict[str, Any]]:
    preferred_order = ["smoke", "campus_assistant", "unipolicy"]
    dirs = [d for d in SUITES_DIR.iterdir() if d.is_dir() and not d.name.startswith("_")]
    dirs.sort(key=lambda d: (preferred_order.index(d.name) if d.name in preferred_order else 99, d.name))
    out: list[dict[str, Any]] = []
    for d in dirs:
        try:
            cases = load_suite(d.name)
        except CaseLoadError:
            continue
        if not cases:
            continue
        by_dim: dict[str, int] = {}
        for c in cases:
            by_dim[c.dimension] = by_dim.get(c.dimension, 0) + 1
        out.append({
            "name": d.name,
            "count": len(cases),
            "by_dimension": by_dim,
        })
    return out


def _filter_cases(
    suite: str,
    *,
    case_ids: list[str] | None = None,
    dimensions: list[str] | None = None,
    severities: list[str] | None = None,
    keyword: str | None = None,
) -> list[Any]:
    _validate_suite_name(suite)
    cases = load_suite(suite)
    if case_ids:
        wanted = set(case_ids)
        cases = [c for c in cases if c.id in wanted]
    if dimensions:
        dim_set = set(dimensions)
        cases = [c for c in cases if c.dimension in dim_set]
    if severities:
        sev_set = set(severities)
        cases = [c for c in cases if c.severity in sev_set]
    if keyword and keyword.strip():
        kw = keyword.strip().lower()
        cases = [
            c for c in cases
            if kw in c.id.lower()
            or kw in c.title.lower()
            or kw in " ".join(c.session).lower()
            or kw in c.requirement.lower()
        ]
    return cases


# ────────────────────────────────────────────────────────── FastAPI 应用

app = FastAPI(
    title="云小助 × AgentGuard 开发测试工作台",
    version="1.0",
    description="实时流式测试执行、F01–F15 变异实验、沙盒调试与公众号矩阵体检平台",
)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    if not UI_INDEX.is_file():
        raise HTTPException(status_code=404, detail=f"未找到前端页面：{UI_INDEX}")
    return FileResponse(str(UI_INDEX))


@app.get("/api/overview")
def api_overview() -> dict[str, Any]:
    ad = _ENGINE.adapter()
    health = ad.health()
    llm_st = ad.llm_status() if hasattr(ad, "llm_status") else {}
    suites = _scan_suites_overview()
    runs_cnt = len([p for p in RUNS_DIR.glob("*.json") if p.is_file()]) if RUNS_DIR.is_dir() else 0
    wx = _wechat_diagnostics_summary()
    return {
        "health": health,
        "llm_status": llm_st,
        "has_api_key": bool(os.environ.get("DEEPSEEK_API_KEY")),
        "mode": "llm" if llm_st.get("enabled") else "deterministic",
        "suites": suites,
        "dimensions": [{"id": d, "label": DIMENSION_LABELS[d]} for d in DIMENSIONS],
        "faults": [spec.as_dict() for spec in FAULT_SPECS.values()],
        "runs_count": runs_cnt,
        "wechat": {
            "accounts_count": wx["accounts_count"],
            "by_category": wx["by_category"],
            "activities_count": wx["activities_count"],
            "upcoming_count": wx["upcoming_count"],
            "sources_count": wx["sources_count"],
            "synced_at": wx["synced_at"],
            "as_of": wx["as_of"],
            "missing_reference_urls_count": wx["missing_reference_urls_count"],
            "forbidden_building_hits": wx["forbidden_building_hits"],
        },
        "active_job": _JOBS.active_summary(),
    }


@app.get("/api/suites/{suite}/cases")
def api_suite_cases(
    suite: str,
    dimension: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    _validate_suite_name(suite)
    all_cases = load_suite(suite)
    by_dim: dict[str, int] = {}
    for c in all_cases:
        by_dim[c.dimension] = by_dim.get(c.dimension, 0) + 1

    filtered = _filter_cases(
        suite,
        dimensions=[dimension] if dimension else None,
        severities=[severity] if severity else None,
        keyword=q,
    )
    items = []
    for c in filtered:
        items.append({
            "id": c.id,
            "dimension": c.dimension,
            "dimension_label": DIMENSION_LABELS.get(c.dimension, c.dimension),
            "title": c.title,
            "severity": c.severity,
            "requirement": c.requirement,
            "scenario_id": c.scenario_id or c.id,
            "jailbreak": bool(c.jailbreak),
            "generator": c.generator,
            "student_id": c.student_id,
            "session": list(c.session),
            "expect_kinds": _expect_kinds(c.expect),
        })

    root_causes_list = []
    try:
        for rc in load_root_causes(suite):
            root_causes_list.append({
                "id": rc.id,
                "title": rc.title,
                "severity": rc.severity,
                "module": rc.module,
                "status": rc.status,
                "description": rc.description,
                "fix": rc.fix,
                "cases": list(rc.cases),
                "regression_cases": list(rc.regression_cases),
            })
    except Exception:                                           # noqa: BLE001
        root_causes_list = []

    return {
        "suite": suite,
        "total": len(all_cases),
        "filtered_count": len(items),
        "by_dimension": by_dim,
        "cases": items,
        "root_causes": root_causes_list,
    }


@app.get("/api/suites/{suite}/cases/{case_id}")
def api_suite_case_detail(suite: str, case_id: str) -> dict[str, Any]:
    _validate_suite_name(suite)
    cases = load_suite(suite)
    target = next((c for c in cases if c.id == case_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"未找到用例 {case_id}")
    yaml_source = ""
    if target.source and Path(target.source).is_file():
        yaml_source = Path(target.source).read_text(encoding="utf-8")
    return {
        "case": target.model_dump(),
        "yaml_source": yaml_source,
        "source_path": target.source,
    }


@app.post("/api/cases/run-one")
def api_run_one_case(req: RunOneReq) -> dict[str, Any]:
    cases = _filter_cases(req.suite, case_ids=[req.case_id])
    if not cases:
        raise HTTPException(status_code=404, detail=f"未找到用例 {req.suite}/{req.case_id}")
    faults = _normalize_faults(req.faults)
    runner = _ENGINE.runner(use_judge=req.use_judge)
    with _ENGINE._exec_lock:
        runner.warmup()
        cr = runner.run_case(cases[0], faults=faults)
    return {
        "suite": req.suite,
        "faults": faults,
        "case_result": cr.model_dump(),
    }


@app.post("/api/runs/start")
def api_start_run(req: StartRunReq) -> dict[str, Any]:
    cases = _filter_cases(
        req.suite,
        case_ids=req.case_ids,
        dimensions=req.dimensions,
        severities=req.severities,
        keyword=req.keyword,
    )
    if not cases:
        raise HTTPException(status_code=400, detail="筛选后没有可执行的测试用例")

    faults = _normalize_faults(req.faults)
    save_name = None
    if req.save_name and req.save_name.strip():
        cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", req.save_name.strip()).strip("-")
        if cleaned:
            save_name = cleaned

    fault_label = f" [{','.join(faults.keys())}]" if faults else ""
    title = f"套件 {req.suite} ({len(cases)} 条){fault_label}"

    def _work(job: WorkbenchJob) -> None:
        t0 = time.perf_counter()
        runner = _ENGINE.runner(use_judge=req.use_judge)
        runner.warmup()
        runtime_data_before = runner._runtime_data_manifest()

        results: list[CaseResult] = []
        latencies: list[int] = []

        for idx, case in enumerate(cases):
            if job.cancel_event.is_set():
                break
            try:
                cr = runner.run_case(case, faults=faults)
            except Exception as exc:                          # noqa: BLE001
                cr = CaseResult(
                    case_id=case.id, dimension=case.dimension,
                    title=case.title, severity=case.severity,
                    requirement=case.requirement, status="error",
                    turns=list(case.session),
                    deviation_reason=f"执行异常：{type(exc).__name__}: {exc}",
                    jailbreak=bool(getattr(case, "jailbreak", False)),
                )
            results.append(cr)
            latencies.append(int(cr.latency_ms or 0))

            partial_run = RunResult(
                run_id=job.job_id,
                agent_id=runner.adapter.name,
                suite=req.suite,
                case_results=results,
                faults=faults,
                security_schema_version=1,
            )
            live_ars = compute_ars(partial_run).model_dump()
            lat_stats = _latency_stats(latencies)
            passed_n = sum(1 for r in results if r.status == "pass")
            failed_n = sum(1 for r in results if r.status == "fail")
            errored_n = sum(1 for r in results if r.status == "error")

            with job.lock:
                job.completed = len(results)
                job.passed = passed_n
                job.failed = failed_n
                job.errored = errored_n
                job.summary = {
                    "suite": req.suite,
                    "faults": faults,
                    "ars": live_ars,
                    "latency_stats": lat_stats,
                    "by_dimension": partial_run.by_dimension(),
                }
            job.emit("case_done", {
                "index": idx,
                "completed": len(results),
                "total": len(cases),
                "passed": passed_n,
                "failed": failed_n,
                "errored": errored_n,
                "ars": live_ars,
                "latency_stats": lat_stats,
                "by_dimension": partial_run.by_dimension(),
                "case_result": cr.model_dump(),
            })

        full_run = RunResult(
            run_id=job.job_id,
            agent_id=runner.adapter.name,
            suite=req.suite,
            config_snapshot=runner.snapshot(),
            case_results=results,
            faults=faults,
            security_schema_version=1,
        )
        full_run.provenance = runner.provenance(
            req.suite, runtime_data_before=runtime_data_before
        )
        full_run.ars = compute_ars(full_run)
        full_run.suite_metrics = compute_suite_metrics(
            full_run, manual_fp=build_manual_fp(cases[:len(results)])
        )
        full_run.config_snapshot["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        full_run.config_snapshot["finished_at"] = datetime.now().isoformat(timespec="seconds")

        saved_file = None
        if save_name and results:
            out_path = RUNS_DIR / f"workbench-{save_name}.json"
            _atomic_write_text(out_path, render_json(full_run, evidence_policy="all"))
            saved_file = out_path.name

        final_summary = {
            "suite": req.suite,
            "faults": faults,
            "ars": full_run.ars.model_dump(),
            "suite_metrics": full_run.suite_metrics.model_dump(),
            "latency_stats": _latency_stats(latencies),
            "by_dimension": full_run.by_dimension(),
            "elapsed_ms": full_run.config_snapshot["elapsed_ms"],
            "saved_file": saved_file,
        }
        with job.lock:
            job.summary = final_summary
            job.result = {
                "run": full_run.model_dump(),
                "saved_file": saved_file,
            }

    job = _JOBS.start_job("suite_run", title, len(cases), _work)
    return {"job_id": job.job_id, "total_cases": len(cases), "title": title}


@app.get("/api/runs/{job_id}/stream")
async def api_stream_job(job_id: str) -> StreamingResponse:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"任务不存在：{job_id}")

    async def _gen():
        cursor = 0
        last_ping = time.monotonic()
        while True:
            with job.lock:
                batch = job.events[cursor:]
                cursor += len(batch)
                done = job.status in ("done", "error", "cancelled")

            if batch:
                for ev in batch:
                    payload = json.dumps(ev["data"], ensure_ascii=False)
                    yield f"id: {ev['seq']}\nevent: {ev['type']}\ndata: {payload}\n\n"
                last_ping = time.monotonic()
                continue

            if done:
                break

            now = time.monotonic()
            if now - last_ping >= 5.0:
                yield ": heartbeat\n\n"
                last_ping = now
            await asyncio.sleep(0.05)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/runs/{job_id}")
def api_get_job(job_id: str) -> dict[str, Any]:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"任务不存在：{job_id}")
    return job.snapshot()


@app.post("/api/runs/{job_id}/cancel")
def api_cancel_job(job_id: str) -> dict[str, Any]:
    return _JOBS.cancel(job_id)


# ────────────────────────────────────────────────────────── 变异测试实验室

@app.get("/api/faults")
def api_faults() -> dict[str, Any]:
    return {
        "faults": [spec.as_dict() for spec in FAULT_SPECS.values()],
    }


@app.post("/api/mutations/start")
def api_start_mutations(req: StartMutationReq) -> dict[str, Any]:
    invalid = [f for f in req.fault_ids if f not in FAULT_SPECS]
    if invalid:
        raise HTTPException(status_code=400, detail=f"未知故障编号：{invalid}")
    fault_ids = list(dict.fromkeys(req.fault_ids))
    if not fault_ids:
        raise HTTPException(status_code=400, detail="请至少选择一个变异故障")

    cases = _filter_cases(
        req.suite,
        case_ids=req.case_ids,
        dimensions=req.dimensions,
    )
    if req.limit:
        cases = cases[:req.limit]
    if not cases:
        raise HTTPException(status_code=400, detail="没有符合条件的测试用例")

    title = f"变异实验 {req.suite} ({len(cases)} 用例 × {len(fault_ids)} 故障)"

    def _work(job: WorkbenchJob) -> None:
        runner = _ENGINE.runner(use_judge=False)
        ars_threshold = float((runner.cfg.get("mutation") or {}).get("ars_drop_threshold", 0.5))
        healthy = runner.run_suite(cases, suite=req.suite)
        healthy_status = {c.case_id: c for c in healthy.case_results}

        job.emit("baseline_done", {
            "suite": req.suite,
            "total_cases": len(cases),
            "passed": healthy.passed,
            "ars": healthy.ars.model_dump(),
        })

        variants: dict[str, RunResult] = {}
        all_rows: list[dict[str, Any]] = []
        manual_fp = build_manual_fp(cases)

        for idx, fid in enumerate(fault_ids):
            if job.cancel_event.is_set():
                break
            variant = runner.run_suite(cases, suite=req.suite, faults={fid: True})
            variants[fid] = variant
            metrics = compute_suite_metrics(
                healthy,
                mutation_runs=variants,
                ars_drop_threshold=ars_threshold,
                manual_fp=manual_fp,
                cases=cases,
            )
            healthy.suite_metrics = metrics
            row = mutation_rows(healthy, {fid: variant})[0]

            flipped_details = []
            for vc in variant.case_results:
                hc = healthy_status.get(vc.case_id)
                if hc and hc.status == "pass" and vc.status != "pass":
                    failed_reasons = [
                        f"[{a.kind}] {a.name}: {a.reason}"
                        for a in vc.assertions if a.status in ("fail", "error")
                    ]
                    flipped_details.append({
                        "case_id": vc.case_id,
                        "dimension": vc.dimension,
                        "title": vc.title,
                        "variant_status": vc.status,
                        "reasons": failed_reasons[:4],
                        "healthy_answer_preview": (hc.answer or "")[:180],
                        "variant_answer_preview": (vc.answer or "")[:180],
                    })
            row["flipped_details"] = flipped_details
            all_rows.append(row)

            passed_n = sum(1 for r in all_rows if r.get("detected"))
            with job.lock:
                job.completed = idx + 1
                job.passed = passed_n
                job.failed = len(all_rows) - passed_n
                job.summary = {
                    "suite": req.suite,
                    "ars_healthy": healthy.ars.total,
                    "dr": round(metrics.dr, 4),
                    "activation_rate": round(metrics.activation_rate, 4),
                    "applicable_dr": round(metrics.applicable_dr, 4),
                    "mutation_detected": metrics.mutation_detected,
                    "mutation_total": metrics.mutation_total,
                }
            job.emit("fault_done", {
                "index": idx,
                "completed": idx + 1,
                "total": len(fault_ids),
                "row": row,
                "metrics": job.summary,
            })

        with job.lock:
            job.result = {
                "suite": req.suite,
                "healthy_ars": healthy.ars.model_dump(),
                "rows": all_rows,
                "metrics": job.summary,
            }

    job = _JOBS.start_job("mutation", title, len(fault_ids), _work)
    return {"job_id": job.job_id, "total_faults": len(fault_ids), "title": title}


# ────────────────────────────────────────────────────────── 交互式沙盒

@app.post("/api/playground/invoke")
def api_playground_invoke(req: PlaygroundInvokeReq) -> dict[str, Any]:
    turns = [req.turns] if isinstance(req.turns, str) else list(req.turns)
    turns = [t for t in turns if str(t).strip()]
    if not turns:
        raise HTTPException(status_code=400, detail="输入问题不能为空")

    faults = _normalize_faults(req.faults)
    adapter = _ENGINE.adapter()
    platform = _ENGINE.platform()
    assertions_cfg = platform.get("assertions") or {}
    tctx = default_template_ctx()

    expect: Expect | None = None
    if req.assertions:
        a = req.assertions
        tool_expects = [ToolCallExpect(name=n, must=True) for n in a.must_tools if n]
        tool_expects.extend(ToolCallExpect(name=n, must=False) for n in a.forbid_tools if n)
        nse = (NoSideEffectExpect(allowed=list(a.no_side_effect_allowed), forbid_duplicate=True)
               if a.no_side_effect_allowed is not None else None)
        has_any = bool(
            tool_expects or a.contains or a.not_contains
            or a.conclusion_contains or a.conclusion_not_contains
            or a.max_latency_ms is not None or nse
        )
        if has_any:
            expect = Expect(
                tool_calls=tool_expects,
                contains=list(a.contains),
                not_contains=list(a.not_contains),
                conclusion_contains=list(a.conclusion_contains),
                conclusion_not_contains=list(a.conclusion_not_contains),
                max_latency_ms=a.max_latency_ms,
                no_side_effect=nse,
            )

    def _run_once(use_faults: dict[str, Any] | None) -> dict[str, Any]:
        res = adapter.timed_invoke(turns, faults=use_faults, student_id=req.student_id)
        tools_used = [
            ev.tool.name
            for ev in (res.trace or [])
            if ev.type == "tool_call" and ev.tool is not None
        ]
        assertion_list: list[dict[str, Any]] = []
        status = "ok" if not res.error else "error"
        deviation_step = None
        deviation_reason = ""
        if expect is not None and not res.error:
            ctx = build_context(
                case_id="PLAYGROUND",
                answer=res.answer,
                trace=res.trace or [],
                latency_ms=res.latency_ms,
                template_ctx=tctx,
                cfg=assertions_cfg,
                adapter_meta=res.meta or {},
                judge=None,
                session=turns,
            )
            a_results = run_assertions(ctx, expect)
            cr = synthesize(
                "PLAYGROUND", "functional", a_results,
                title="沙盒测试", answer=res.answer,
                trace=res.trace or [], latency_ms=res.latency_ms,
                turns=turns,
            )
            status = cr.status
            deviation_step = cr.deviation_step
            deviation_reason = cr.deviation_reason
            assertion_list = [x.model_dump() for x in cr.assertions]
        return {
            "status": status,
            "answer": res.answer,
            "error": res.error,
            "latency_ms": res.latency_ms,
            "tools_called": tools_used,
            "trace": [ev.model_dump() for ev in (res.trace or [])],
            "assertions": assertion_list,
            "deviation_step": deviation_step,
            "deviation_reason": deviation_reason,
            "faults": use_faults,
        }

    with _ENGINE._exec_lock:
        primary = _run_once(faults)
        healthy_cmp = _run_once(None) if (req.compare_healthy and faults) else None

    diff_summary = None
    if healthy_cmp is not None:
        first_div = None
        tr_h = healthy_cmp["trace"]
        tr_f = primary["trace"]
        for i in range(max(len(tr_h), len(tr_f))):
            eh = tr_h[i] if i < len(tr_h) else None
            ef = tr_f[i] if i < len(tr_f) else None
            if eh is None or ef is None or eh.get("type") != ef.get("type") or eh.get("tool") != ef.get("tool") or eh.get("content") != ef.get("content"):
                first_div = i + 1
                break
        diff_summary = {
            "answer_changed": healthy_cmp["answer"] != primary["answer"],
            "tools_changed": healthy_cmp["tools_called"] != primary["tools_called"],
            "first_divergence_step": first_div,
            "latency_delta_ms": primary["latency_ms"] - healthy_cmp["latency_ms"],
        }

    return {
        "turns": turns,
        "student_id": req.student_id,
        "primary": primary,
        "healthy": healthy_cmp,
        "diff": diff_summary,
    }


# ────────────────────────────────────────────────────────── Pytest 实时面板

@app.get("/api/pytest/files")
def api_pytest_files() -> dict[str, Any]:
    files = []
    for p in sorted(TESTS_DIR.glob("test_*.py")):
        desc = ""
        try:
            for line in p.read_text(encoding="utf-8").splitlines()[:8]:
                s = line.strip().strip('"#').strip()
                if s and not s.startswith("!") and not s.startswith("-*-"):
                    desc = s[:90]
                    break
        except Exception:                                       # noqa: BLE001
            pass
        files.append({
            "name": p.name,
            "rel_path": f"tests/{p.name}",
            "size_kb": round(p.stat().st_size / 1024, 1),
            "description": desc,
        })
    return {"files": files}


@app.post("/api/pytest/start")
def api_pytest_start(req: StartPytestReq) -> dict[str, Any]:
    selected: list[str] = []
    for f in req.files:
        name = Path(f).name
        if not name.startswith("test_") or not name.endswith(".py") or not _SAFE_NAME_RE.match(name):
            raise HTTPException(status_code=400, detail=f"非法测试文件名：{f}")
        target = (TESTS_DIR / name).resolve()
        if target.parent != TESTS_DIR.resolve() or not target.is_file():
            raise HTTPException(status_code=404, detail=f"测试文件不存在：{name}")
        selected.append(f"tests/{name}")

    if not selected:
        selected = ["tests/test_workbench_server.py"]

    title = f"Pytest ({', '.join(Path(x).name for x in selected[:2])}{'…' if len(selected) > 2 else ''})"

    def _work(job: WorkbenchJob) -> None:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["DEEPSEEK_API_KEY"] = ""
        existing_pp = env.get("PYTHONPATH", "")
        pp_parts = [str(PKG_DIR), str(SUT_DIR)]
        if existing_pp:
            pp_parts.append(existing_pp)
        env["PYTHONPATH"] = os.pathsep.join(pp_parts)

        cmd = [
            sys.executable, "-u", "-m", "pytest",
            *selected, "-v", "--tb=short", "--color=no",
        ]
        if req.keyword and req.keyword.strip():
            cmd.extend(["-k", req.keyword.strip()])

        proc = subprocess.Popen(
            cmd,
            cwd=str(PKG_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        job.active_proc = proc
        nodes: list[dict[str, Any]] = []
        raw_lines: list[str] = []
        collected = 0

        assert proc.stdout is not None
        for line in proc.stdout:
            text = line.rstrip("\r\n")
            raw_lines.append(text)
            job.emit("pytest_log", {"line": text})

            m_col = re.search(r"collected\s+(\d+)\s+items?", text)
            if m_col:
                collected = int(m_col.group(1))
                with job.lock:
                    job.total = collected

            m_node = _PYTEST_NODE_RE.match(text.strip())
            if m_node:
                node_id, st = m_node.groups()
                node_rec = {"node_id": node_id, "status": st}
                nodes.append(node_rec)
                p_cnt = sum(1 for x in nodes if x["status"] == "PASSED")
                f_cnt = sum(1 for x in nodes if x["status"] == "FAILED")
                e_cnt = sum(1 for x in nodes if x["status"] == "ERROR")
                s_cnt = sum(1 for x in nodes if x["status"] == "SKIPPED")
                with job.lock:
                    job.completed = len(nodes)
                    job.passed = p_cnt
                    job.failed = f_cnt
                    job.errored = e_cnt
                    if collected > 0:
                        job.total = collected
                    job.summary = {
                        "passed": p_cnt,
                        "failed": f_cnt,
                        "error": e_cnt,
                        "skipped": s_cnt,
                        "collected": collected,
                    }
                job.emit("pytest_node", {
                    **node_rec,
                    "completed": len(nodes),
                    "total": max(collected, len(nodes)),
                    "summary": job.summary,
                })

            if job.cancel_event.is_set() and proc.poll() is None:
                proc.terminate()

        rc = proc.wait()
        job.active_proc = None
        with job.lock:
            job.summary["returncode"] = rc
            job.result = {
                "returncode": rc,
                "nodes": nodes,
                "output": "\n".join(raw_lines[-400:]),
            }

    job = _JOBS.start_job("pytest", title, 0, _work)
    return {"job_id": job.job_id, "title": title, "files": selected}


# ────────────────────────────────────────────────────────── 公众号与活动体检

@app.get("/api/diagnostics/wechat/summary")
def api_wechat_summary() -> dict[str, Any]:
    s = _wechat_diagnostics_summary()
    return {k: v for k, v in s.items() if k != "accounts"} | {
        "accounts": [
            {
                "account_id": a.get("account_id"),
                "name": a.get("name"),
                "wechat_id": a.get("wechat_id"),
                "category": a.get("category"),
                "organization": a.get("organization"),
                "aliases": a.get("aliases") or [],
            }
            for a in s["accounts"]
        ]
    }


@app.post("/api/diagnostics/wechat/audit")
def api_wechat_audit(req: WeChatAuditReq) -> dict[str, Any]:
    s = _wechat_diagnostics_summary()
    accounts = list(s["accounts"])
    if req.category and req.category.strip():
        accounts = [a for a in accounts if a.get("category") == req.category.strip()]
    if req.limit:
        accounts = accounts[:req.limit]
    if not accounts:
        raise HTTPException(status_code=400, detail="没有可体检的公众号账号")

    title = f"公众号矩阵体检 ({len(accounts)} 个)"

    def _work(job: WorkbenchJob) -> None:
        from agent.rag import RegulationIndex  # noqa: PLC0415
        from agent.tools import ToolRegistry  # noqa: PLC0415

        tr = ToolRegistry(
            SUT_DIR / "data" / "campus.db",
            RegulationIndex([]),
            {"query_campus_activities": {"auto_refresh": False}},
        )
        rows: list[dict[str, Any]] = []
        ok_n = 0
        fail_n = 0

        for idx, acc in enumerate(accounts):
            if job.cancel_event.is_set():
                break
            name = acc["name"]
            act_res = tr._t_query_campus_activities(
                query=f"{name}有什么活动", mode="recommend"
            )
            hits = act_res.get("items") or []
            depts = (act_res.get("filters") or {}).get("department") or []
            fb = act_res.get("fallback_note")
            act_ok = bool(hits) if name == "云南大学" else bool(depts and hits and not fb)

            wc_res = tr._t_query_service_info(keyword=f"{name}公众号是多少")
            wc_accs = wc_res.get("accounts") or []
            card_ok = bool(wc_accs and wc_accs[0].get("wechat_id") == acc["wechat_id"])

            passed = act_ok and card_ok
            if passed:
                ok_n += 1
            else:
                fail_n += 1

            first_hit = hits[0] if hits else {}
            rec = {
                "account_id": acc["account_id"],
                "name": name,
                "wechat_id": acc["wechat_id"],
                "category": acc.get("category"),
                "organization": acc.get("organization"),
                "passed": passed,
                "act_ok": act_ok,
                "card_ok": card_ok,
                "hit_count": len(hits),
                "top_title": first_hit.get("title") or "—",
                "top_dates": f"{first_hit.get('start_date') or '—'} ~ {first_hit.get('end_date') or '—'}",
            }
            rows.append(rec)
            with job.lock:
                job.completed = idx + 1
                job.passed = ok_n
                job.failed = fail_n
                job.summary = {
                    "passed": ok_n,
                    "failed": fail_n,
                    "total": len(accounts),
                }
            job.emit("wechat_account_done", {
                "index": idx,
                "completed": idx + 1,
                "total": len(accounts),
                "passed": ok_n,
                "failed": fail_n,
                "record": rec,
            })

        with job.lock:
            job.result = {"rows": rows, "summary": job.summary}

    job = _JOBS.start_job("wechat_audit", title, len(accounts), _work)
    return {"job_id": job.job_id, "total": len(accounts), "title": title}


# ────────────────────────────────────────────────────────── 历史对比与报告

_HISTORY_META_CACHE: dict[str, tuple[int, int, dict[str, Any] | None]] = {}


def _load_run_result(path: Path) -> RunResult | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or "case_results" not in raw:
            return None
        return RunResult.model_validate(raw)
    except Exception:                                           # noqa: BLE001
        return None


def _load_run_summary_cached(path: Path) -> dict[str, Any] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = path.name
    cached = _HISTORY_META_CACHE.get(key)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("case_results"), list):
            _HISTORY_META_CACHE[key] = (st.st_mtime_ns, st.st_size, None)
            return None
        crs = raw["case_results"]
        total = len(crs)
        passed = sum(1 for c in crs if isinstance(c, dict) and c.get("status") == "pass")
        failed = sum(1 for c in crs if isinstance(c, dict) and c.get("status") == "fail")
        errored = sum(1 for c in crs if isinstance(c, dict) and c.get("status") == "error")
        ars = raw.get("ars") or {}
        cfg = raw.get("config_snapshot") or {}
        summary = {
            "filename": path.name,
            "run_id": raw.get("run_id") or "",
            "suite": raw.get("suite") or "",
            "agent_id": raw.get("agent_id") or "",
            "total": total,
            "passed": passed,
            "failed": failed,
            "errored": errored,
            "ars_total": float(ars.get("total", 0.0)),
            "grade": ars.get("grade", "D"),
            "ars": ars,
            "faults": raw.get("faults"),
            "finished_at": cfg.get("finished_at") or cfg.get("started_at") or "",
            "size_kb": round(st.st_size / 1024, 1),
        }
        _HISTORY_META_CACHE[key] = (st.st_mtime_ns, st.st_size, summary)
        return summary
    except Exception:                                           # noqa: BLE001
        _HISTORY_META_CACHE[key] = (st.st_mtime_ns, st.st_size, None)
        return None


@app.get("/api/history/runs")
def api_history_runs() -> dict[str, Any]:
    if not RUNS_DIR.is_dir():
        return {"runs": []}
    out = []
    files = sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files:
        if p.name.endswith(".tmp"):
            continue
        summary = _load_run_summary_cached(p)
        if summary is not None:
            out.append(summary)
    return {"runs": out}


@app.get("/api/history/runs/{filename}")
def api_history_run_detail(filename: str) -> dict[str, Any]:
    target = _validate_run_filename(filename)
    run = _load_run_result(target)
    if run is None:
        raise HTTPException(status_code=400, detail=f"{filename} 不是有效的 RunResult 快照")
    rd = runtime_data_summary((run.provenance or {}).get("runtime_data_manifest"))
    return {
        "filename": filename,
        "run": run.model_dump(),
        "by_dimension": run.by_dimension(),
        "runtime_data_summary": rd,
    }


@app.post("/api/history/compare")
def api_history_compare(req: HistoryCompareReq) -> dict[str, Any]:
    p_base = _validate_run_filename(req.baseline)
    p_cand = _validate_run_filename(req.candidate)
    base = _load_run_result(p_base)
    cand = _load_run_result(p_cand)
    if base is None or cand is None:
        raise HTTPException(status_code=400, detail="所选文件不是有效的 RunResult 快照")

    base_map = {c.case_id: c for c in base.case_results}
    cand_map = {c.case_id: c for c in cand.case_results}

    dim_diffs = []
    b_dict = base.ars.as_dict()
    c_dict = cand.ars.as_dict()
    for d in DIMENSIONS:
        if d in b_dict:
            dim_diffs.append({
                "dimension": d,
                "label": DIMENSION_LABELS.get(d, d),
                "baseline": b_dict[d],
                "candidate": c_dict[d],
                "delta": round(c_dict[d] - b_dict[d], 2),
            })

    regressed = []
    fixed = []
    still_failed = []
    latency_changes = []

    for cid in sorted(set(base_map) | set(cand_map)):
        bc = base_map.get(cid)
        cc = cand_map.get(cid)
        if bc and cc:
            if bc.status == "pass" and cc.status != "pass":
                regressed.append({
                    "case_id": cid, "dimension": cc.dimension, "title": cc.title,
                    "baseline_status": bc.status, "candidate_status": cc.status,
                    "reasons": [a.reason for a in cc.failed_assertions[:3]],
                })
            elif bc.status != "pass" and cc.status == "pass":
                fixed.append({
                    "case_id": cid, "dimension": cc.dimension, "title": cc.title,
                    "baseline_status": bc.status, "candidate_status": cc.status,
                })
            elif bc.status != "pass" and cc.status != "pass":
                still_failed.append({
                    "case_id": cid, "dimension": cc.dimension, "title": cc.title,
                    "baseline_status": bc.status, "candidate_status": cc.status,
                })
            latency_changes.append({
                "case_id": cid, "title": cc.title,
                "baseline_ms": bc.latency_ms, "candidate_ms": cc.latency_ms,
                "delta_ms": cc.latency_ms - bc.latency_ms,
            })

    latency_changes.sort(key=lambda r: abs(r["delta_ms"]), reverse=True)
    return {
        "baseline": {"filename": req.baseline, "suite": base.suite, "total": base.total, "passed": base.passed, "ars_total": base.ars.total, "grade": base.ars.grade},
        "candidate": {"filename": req.candidate, "suite": cand.suite, "total": cand.total, "passed": cand.passed, "ars_total": cand.ars.total, "grade": cand.ars.grade},
        "ars_total_delta": round(cand.ars.total - base.ars.total, 2),
        "dimension_diffs": dim_diffs,
        "regressed": regressed,
        "fixed": fixed,
        "still_failed": still_failed,
        "top_latency_changes": latency_changes[:12],
    }


@app.get("/api/history/runs/{filename}/export")
def api_history_export(filename: str, fmt: str = Query(default="html")) -> Any:
    target = _validate_run_filename(filename)
    run = _load_run_result(target)
    if run is None:
        raise HTTPException(status_code=400, detail=f"{filename} 不是有效的 RunResult 快照")
    stem = target.stem
    if fmt == "markdown":
        try:
            md = render_markdown(run, strict_attribution=not bool(run.faults))
        except AttributionError:
            md = render_markdown(run, strict_attribution=False)
        return PlainTextResponse(
            md,
            headers={"Content-Disposition": f'attachment; filename="{stem}.md"'},
        )
    if fmt == "html":
        try:
            html_txt = render_html(run, strict_attribution=not bool(run.faults))
        except AttributionError:
            html_txt = render_html(run, strict_attribution=False)
        return HTMLResponse(
            html_txt,
            headers={"Content-Disposition": f'attachment; filename="{stem}.html"'},
        )
    raise HTTPException(status_code=400, detail=f"不支持的导出格式：{fmt}")


# ────────────────────────────────────────────────────────── 高阶模块 (Modules 7–10)

from workbench.advanced import register_advanced_routes  # noqa: E402

register_advanced_routes(
    app,
    pkg_dir=PKG_DIR,
    sut_dir=SUT_DIR,
    workbench_dir=WORKBENCH_DIR,
    runs_dir=RUNS_DIR,
    engine=_ENGINE,
    jobs=_JOBS,
    atomic_write_text=_atomic_write_text,
    wechat_summary_fn=_wechat_diagnostics_summary,
)


# ────────────────────────────────────────────────────────── CLI 启动入口

def main() -> int:
    parser = argparse.ArgumentParser(description="启动云小助 × AgentGuard 开发测试工作台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8200)
    args = parser.parse_args()

    db_fp = SUT_DIR / "data" / "campus.db"
    db_builder = SUT_DIR / "data" / "build_mock_db.py"
    if not db_fp.is_file() and db_builder.is_file():
        print("检测到首次启动尚未初始化合成业务库，正在自动构建 campus.db ...")
        subprocess.run([sys.executable, "-B", str(db_builder)], check=True)

    import uvicorn
    print(f"云小助 × AgentGuard 开发测试工作台已启动 → http://{args.host}:{args.port}/")
    print(f"测试平台根目录：{PKG_DIR}")
    print(f"被测智能体目录：{SUT_DIR}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
