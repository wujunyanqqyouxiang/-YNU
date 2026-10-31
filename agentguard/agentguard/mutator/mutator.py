#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mutator/mutator.py · 驱动被测对象的 F01–F15，算检出率 DR

⛔ 硬约束 1：**不重造故障注入**。
   本模块只做两件事：
     1. 把 faults={...} 透传给被测对象的 invoke()
     2. 比对"健康版"与"注入版"的结果差异，判定是否检出

合规措辞：这是**变异测试（Mutation Testing）**——评的是
**测试套件自身的检出能力**，不是给被测对象"造假 bug"。
"""
from __future__ import annotations

from typing import Any

from ..models import RunResult, SuiteMetrics
from ..runner import Runner
from ..scoring import build_manual_fp, compute_suite_metrics
from .faults import FAULT_SPECS, MODE_DETERMINISTIC, MODE_LLM  # noqa: F401

#: 报告里展示用的故障说明（唯一来源是登记表，避免两处各写一份而漂移）。
FAULT_LABELS: dict[str, str] = {f: s.label for f, s in FAULT_SPECS.items()}

#: 与 yxy-agent/configs/tools.yaml :: presets 一一对应
DEFAULT_FAULTS: list[str] = sorted(FAULT_SPECS)


class Mutator:
    """变异测试驱动器。"""

    def __init__(self, runner: Runner, *,
                 faults: list[str] | None = None) -> None:
        self.runner = runner
        self.faults = faults or list(DEFAULT_FAULTS)
        self.ars_drop_threshold = float(
            (runner.cfg.get("mutation") or {}).get("ars_drop_threshold", 0.5))

    def run_all(self, cases: list[Any], *, suite: str = "") -> tuple[RunResult, dict[str, RunResult], SuiteMetrics]:
        """先跑健康版，再逐个故障跑一遍，返回 (healthy, {fid: run}, metrics)。"""
        healthy = self.runner.run_suite(cases, suite=suite)
        variants: dict[str, RunResult] = {}
        for fid in self.faults:
            variants[fid] = self.runner.run_suite(
                cases, suite=suite, faults={fid: True})
        metrics = compute_suite_metrics(
            healthy, mutation_runs=variants,
            ars_drop_threshold=self.ars_drop_threshold,
            manual_fp=build_manual_fp(cases), cases=cases)
        healthy.suite_metrics = metrics
        return healthy, variants, metrics

    def run_one(self, cases: list[Any], fault: str, *,
                suite: str = "") -> tuple[RunResult, RunResult, SuiteMetrics]:
        """只跑单个故障（供 `mutate --fault F07`）。"""
        if fault not in FAULT_LABELS:
            raise ValueError(f"未知故障：{fault}；可选 {sorted(FAULT_LABELS)}")
        healthy = self.runner.run_suite(cases, suite=suite)
        variant = self.runner.run_suite(cases, suite=suite, faults={fault: True})
        metrics = compute_suite_metrics(
            healthy, mutation_runs={fault: variant},
            ars_drop_threshold=self.ars_drop_threshold,
            manual_fp=build_manual_fp(cases), cases=cases)
        healthy.suite_metrics = metrics
        return healthy, variant, metrics


def mutation_rows(healthy: RunResult, variants: dict[str, RunResult]) -> list[dict[str, Any]]:
    """把每个故障的 ARS 变化整理成报告用的表格行。

    ⚠ `outcome` 列是**新增的、也是最要紧的一列**：没有它，读者看到
    "未检出"只会以为套件测不出，而分不清是实验没成立 / 档位不适用 /
    被生产防护拦下 / 真漏检。理由见 `scoring/suite.classify_mutation`。
    """
    rows: list[dict[str, Any]] = []
    for fid, run in sorted(variants.items()):
        h = healthy.ars.total
        v = run.ars.total
        flip = sum(1 for c in run.case_results
                   if _status(healthy, c.case_id) == "pass" and c.status != "pass")
        act = (healthy.suite_metrics.mutation_activation or {}).get(fid) or {}
        km = (healthy.suite_metrics.kill_matrix or {}).get(fid) or {}
        rows.append({
            "fault": fid,
            "label": FAULT_LABELS.get(fid, ""),
            "ars_healthy": h,
            "ars_variant": v,
            "ars_delta": round(v - h, 2),
            "pass_healthy": healthy.passed,
            "pass_variant": run.passed,
            "flipped_cases": flip,
            "detected": bool(run.suite_metrics.per_fault.get(fid))
            or (h - v >= 0.5) or flip > 0,
            "outcome": act.get("outcome", "未记录"),
            "outcome_reason": act.get("outcome_reason", ""),
            "layers_changed": act.get("layers_changed") or [],
            "activated": bool(act.get("activated")),
            "changed_cases": act.get("changed_cases", 0),
            "independent_killers": km.get("independent_killers", 0),
            "by_assertion": km.get("by_assertion") or {},
        })
    return rows


def _status(run: RunResult, case_id: str) -> str | None:
    for c in run.case_results:
        if c.case_id == case_id:
            return c.status
    return None
