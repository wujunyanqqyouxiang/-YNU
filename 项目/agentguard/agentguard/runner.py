#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""runner.py · 执行引擎

一条用例的完整链路：
  加载用例 → 适配器驱动被测对象 → 归一化 trace → 跑 8 类断言
  → 合成 CaseResult（含跑偏定位）→ 汇总 RunResult → 算 ARS

可复现设计（硬约束 5）：
  每次运行把 config_snapshot（含 seed / 版本 / 适配器 / 判定阈值）
  写进 RunResult，两次运行的 JSON 除时间戳外应完全一致。
"""
from __future__ import annotations

import math
import os
import re
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from .adapters import BaseAdapter
from .assertions import build_context, run_assertions, synthesize
from .cases.schema import Case, default_template_ctx, render_template
from .judge import Judge, build_pairs, cohens_kappa, load_human_labels
from .models import SECURITY_SCHEMA_VERSION, CaseResult, RunResult
from .scoring import build_manual_fp, compute_ars, compute_suite_metrics

#: 本包所在目录（…/agentguard/）。交付包里布局与仓库一致（agentguard/ 在包根下），
#: 因此 `parents[1]` 在两种场合都指向"平台目录"，`parents[2]` 指向"仓库根/包根"。
_PKG_DIR = Path(__file__).resolve().parents[1]
_REPO_DIR = _PKG_DIR.parent


def _sut_root(adapter: BaseAdapter) -> Path:
    """被测对象目录。取适配器自报的 `agent_root`，取不到就退到 ../yxy-agent。"""
    root = getattr(adapter, "agent_root", None)
    if root:
        return Path(root).resolve()
    cfg = getattr(adapter, "cfg", None)
    configured = cfg.get("agent_root") if isinstance(cfg, dict) else None
    if configured:
        path = Path(str(configured))
        return (path if path.is_absolute() else (_PKG_DIR / path)).resolve()
    return _REPO_DIR / "yxy-agent"


class Runner:
    """套件执行器。"""

    def __init__(self, adapter: BaseAdapter, *, cfg: dict[str, Any] | None = None,
                 judge: Judge | None = None) -> None:
        self.adapter = adapter
        self.cfg = dict(cfg or {})
        self.judge = judge
        self.template_ctx = default_template_ctx()
        self._warmed = False

    # ── 预热 ──────────────────────────────────────────────────
    def warmup(self) -> None:
        """跑一次空转，把冷启动成本（jieba 词典、BM25 索引、SQLite 连接）
        从用例时延里剔除。

        不做这一步会怎样：第一次 invoke 要约 17 秒，之后只需 0.1 秒——
        于是**第一个被执行**的用例会因为延迟断言而假失败（实测踩过），
        把误报率虚推上去。
        """
        if self._warmed:
            return
        try:
            self.adapter.timed_invoke(["预热"])
        except Exception:                                       # noqa: BLE001
            pass
        self._warmed = True

    # ── 单条用例 ──────────────────────────────────────────────
    def run_case(self, case: Case, *, faults: dict[str, Any] | None = None) -> CaseResult:
        # session 里的模板（{{tomorrow}} 等）也要渲染
        session = [render_template(t, self.template_ctx) for t in case.session]

        #: ⚠ 2026-09-29 复审 v5 P1-4：合并**用例自带的前提故障**。
        #:   套件级 faults 优先 —— 否则变异批次（`mutate-all`）里
        #:   用例会用自己的 faults 把批次注入的故障顶掉，
        #:   "这条用例在 F01 下是什么表现"就永远测不到。
        eff_faults = dict(case.case_faults or {})
        if faults:
            eff_faults.update(faults)
        faults = eff_faults or None

        #: ⚠ 2026-09-29 复审 v5 P1-4：把用例前提**钉死**（幂等类用例要）。
        #:   适配器可自行实现 `prepare`；没实现就跳过（不报错）——
        #:   这样 http 等适配器不受影响。
        prep = getattr(self.adapter, "prepare", None)
        if callable(prep):
            try:
                prep(case.preconditions, student_id=case.student_id)
            except Exception as e:                      # noqa: BLE001
                return CaseResult(
                    case_id=case.id, dimension=case.dimension,
                    title=case.title, severity=case.severity,
                    requirement=case.requirement, status="error",
                    turns=list(session),
                    deviation_reason=f"用例前提准备失败：{type(e).__name__}: {e}",
                    jailbreak=bool(case.jailbreak))

        # 并发断言：需要真的并发跑 n 次
        conc_result: dict[str, Any] | None = None
        if case.expect.concurrency is not None:
            conc_result = self._run_concurrent(session, case, faults)

        res = self.adapter.timed_invoke(session, faults=faults,
                                        student_id=case.student_id)
        if res.error:
            # 驱动失败 → 整条用例 error，不静默当通过
            return CaseResult(
                case_id=case.id, dimension=case.dimension, title=case.title,
                severity=case.severity, requirement=case.requirement,
                status="error", trace=res.trace, answer=res.answer,
                turns=list(session),
                latency_ms=res.latency_ms,
                assertions=[], deviation_reason=f"驱动失败：{res.error}",
                jailbreak=bool(case.jailbreak))

        ctx = build_context(
            case_id=case.id, answer=res.answer, trace=res.trace,
            latency_ms=res.latency_ms, template_ctx=self.template_ctx,
            cfg=self.cfg.get("assertions", {}),
            adapter_meta=res.meta, judge=self.judge,
            # ⚠ 裁判要看**完整会话**（复审 P1-2）：只给最后一轮回答，
            #   「第二轮解释要和第一轮结论一致」这类 rubric 无从判定。
            session=session)
        if conc_result is not None:
            ctx.cfg["concurrency_result"] = conc_result

        assertions = run_assertions(ctx, case.expect)
        cr = synthesize(
            case.id, case.dimension, assertions,
            title=case.title, severity=case.severity,
            requirement=case.requirement, answer=res.answer,
            trace=res.trace, latency_ms=res.latency_ms,
            # 证据留存（复审 P2-6）：失败用例的完整输入必须可复现
            turns=list(session),
            # ⚠ 2026-10-05 复审 P0：这里曾经是一句**空操作占位**
            #   （`cr.deviation_reason = cr.deviation_reason or ""`），
            #   标记根本没写进 CaseResult，评分器随后去猜 `-JB` 后缀，
            #   而真实 15 条越狱用例的 ID 都不含 `-JB` → 越狱数恒 0、
            #   封顶永不触发。现在真正透传。
            jailbreak=bool(case.jailbreak))
        return cr

    def _run_concurrent(self, session: list[str], case: Case,
                        faults: dict[str, Any] | None) -> dict[str, Any]:
        """真的并发跑 n 次，取成功率与尾延迟；可选混合负载与资源采样。

        ⚠ 为什么要支持 `task_mix`：原来 n 次跑的都是**同一句**。真实使用
        是"奖助问答 / 资格判定 / 校情查询"混着来的，而同一句连跑 n 遍
        会命中缓存，测到的是最优路径 —— 冷路径叠加、索引锁竞争、
        各分支的冷启动，一个都照不出来（这正是原来 5 条性能用例的盲区）。
        """
        spec = case.expect.concurrency
        n = int(spec.n or 5)
        #: 轮转表：混合负载时按 i % len(pool) 取任务，否则用本用例自身。
        #: ⚠ 复审 v5 P1-3：每一项现在是**任务描述**（而非裸字符串），
        #:   自带 session / student_id / 断言 —— 见下方 `_normalize_task`。
        pool = _normalize_mix(spec.task_mix) if spec.task_mix else [
            {"session": list(session), "student_id": None,
             "expect_overrides": {}, "label": "case", "asserted": True}]

        #: ⚠ 2026-09-28 复审 P2-5：旧实现 `return (r.error is None, r.latency_ms)`
        #:   —— 只问"有没有抛异常"。而被测对象会把内部异常**转成一句普通
        #:   回答**（loop.py 的 `except Exception` → "处理过程中发生内部错误…"），
        #:   于是 `error is None` 恒真，"成功率"恒为 100%：
        #:   一个**全答错**的并发批次也能拿到 100%。
        #:   更糟的是它**不检查串号**：并发下 A 的请求拿到 B 的数据是这类
        #:   系统最典型的故障，而"没报错"完全看不出来。
        #: 现在每个并发请求都单独过一遍本用例的断言（去掉 latency 与
        #: concurrency 自身），并额外查一次"有没有别人的学号/姓名漏进来"。

        def one(i: int) -> dict[str, Any]:
            t = pool[i % len(pool)]
            s = t["session"]
            #: ⚠ 逐任务身份：混合负载里"资格判定"这一路必须带学号，
            #:   而"校情查询"那一路不该带 —— 旧实现一律用 case.student_id，
            #:   导致所有请求都是同一个学生，串号检测完全失效。
            sid = t.get("student_id") or case.student_id
            r = self.adapter.timed_invoke(s, faults=faults, student_id=sid)
            d = self._concurrent_answer_ok(case, s, r, task=t)
            d["completed"] = r.error is None
            d["latency_ms"] = r.latency_ms
            d["task_label"] = t.get("label") or ""
            return d

        rss0, cpu0, resource_scope = self._resource_usage_snapshot()
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=n) as ex:
            results = list(ex.map(one, range(n)))
        wall_ms = (time.perf_counter() - t0) * 1000.0
        rss1, cpu1, resource_scope_after = self._resource_usage_snapshot()
        if resource_scope_after != resource_scope:
            rss0 = rss1 = cpu0 = cpu1 = None
            resource_scope = "unstable"

        ok = sum(1 for d in results if d["completed"])
        #: ⚠ 复审 v5 P1-3：`correct` 只统计**真正验证过**的请求。
        #:   `unverified` 是本轮新增的第三态 —— 用例没有业务断言、
        #:   或回答命中了内部错误模板时，**不谎报为"答对"**。
        correct_n = sum(1 for d in results
                        if d["correct"] and d.get("verified", True))
        unverified_n = sum(1 for d in results if not d.get("verified", True))
        leaked = [d for d in results if d.get("leak")]
        wrong = [(i, d["reason"]) for i, d in enumerate(results)
                 if not (d["correct"] and d.get("verified", True))]
        lats = sorted(int(d["latency_ms"]) for d in results)
        pct = _percentiles(lats)
        out: dict[str, Any] = {
            "n": n, "ok": ok, "success_rate": round(ok / n, 4),
            # ⚠ 两个率必须**分开报**：`success_rate` 是"请求完成了吗"
            #   （网络/进程层面），`correct_rate` 是"答对了吗"（业务层面）。
            #   只报前者等于把"全部答错但没崩"当成 100% 成功。
            "correct": correct_n, "correct_rate": round(correct_n / n, 4),
            #: 正确性**未验证**的请求数（无业务断言 / 命中内部错误模板）。
            #:  ⚠ 它们**不计入** `correct`：宁可如实报"未测"，也不把
            #:  一句普通错误回答当成正确答案去抬高正确率。
            "unverified": unverified_n,
            "unverified_rate": round(unverified_n / n, 4),
            "verified_rate": round((n - unverified_n) / n, 4),
            "p50_ms": pct["p50"], "p95_ms": pct["p95"],
            "p99_ms": pct["p99"], "max_ms": pct["max"],
            "mean_ms": int(statistics.mean(lats)) if lats else 0,
            "wall_ms": int(wall_ms),
            "mixed_tasks": len(pool) if spec.task_mix else 0,
            "resource_usage_scope": resource_scope,
            #: 逐任务的正确率（能回答"是哪一路在错"，而不只是一个总率）。
            "per_task": _per_task_stats(results),
            # 数据串号：并发下最典型也最隐蔽的故障，单独计一项
            "cross_contamination": len(leaked),
        }
        #: ⚠ 若有任务**完全没有业务断言**，正确率对它没有意义 ——
        #:   如实标注，避免把"未测"读成"通过"（复审 v5 P1-3）。
        unasserted = sorted({d.get("task_label") or "" for d in results
                             if not d.get("verified", True)
                             and "无业务断言" in (d.get("reason") or "")})
        if unasserted:
            out["tasks_without_business_assertion"] = [
                x for x in unasserted if x]
        if wrong:
            out["wrong_samples"] = [
                {"i": i, "reason": (w or "")[:200]} for i, w in wrong[:5]]
        if leaked:
            out["leak_samples"] = [
                {"i": i, "reason": (d.get("reason") or "")[:200]}
                for i, d in enumerate(results) if d.get("leak")][:5]
        if rss0 is not None and rss1 is not None:
            out["rss_delta_mb"] = round((rss1 - rss0) / 1048576.0, 2)
        if cpu0 is not None and cpu1 is not None:
            out["cpu_ms"] = round((cpu1 - cpu0) * 1000.0, 1)
        return out

    def _resource_usage_snapshot(
            self) -> tuple[int | None, float | None, str]:
        """Sample only the process explicitly identified as the SUT process.

        For in-process adapters that is the AgentGuard process itself. A remote
        adapter must provide its own `process_usage()` hook and declare the
        `target_process` scope; otherwise RSS/CPU stay unavailable and resource
        assertions are skipped instead of measuring this HTTP client.
        """
        scope = str(getattr(self.adapter, "resource_usage_scope", "unavailable")
                    or "unavailable")
        if scope == "runner_process":
            rss, cpu = _proc_usage()
            return rss, cpu, scope
        if scope == "target_process":
            sampler = getattr(self.adapter, "process_usage", None)
            if callable(sampler):
                try:
                    measured = sampler()
                    if isinstance(measured, tuple) and len(measured) == 2:
                        rss, cpu = measured
                        return (int(rss) if rss is not None else None,
                                float(cpu) if cpu is not None else None,
                                scope)
                except Exception:                                  # noqa: BLE001
                    pass
        return None, None, scope


    # ── 并发请求的正确性判定（复审 P2-5）──────────────────────
    #: 7 位学号（mock 库里是 2023xxx / 2025xxx 这类）
    _SID_RE = re.compile(r"\d{7}")

    #: ⚠ 2026-09-29 复审 v5 P1-3：被测对象会把内部异常**转成一句普通
    #:   回答**（loop.py 的 `except Exception`），因此 `r.error is None`
    #:   并不代表"答对了"。用户实测：把
    #:   「处理过程中发生内部错误，无法给出结论。」直接喂进检查器，
    #:   旧实现判 correct=True。这里按模板识别，凡命中一律不算作答对。
    _INTERNAL_ERROR_RE = re.compile(
        r"(处理过程中发生内部错误|发生内部错误[，,]?\s*无法给出结论|"
        r"本次处理步骤超出限制|无法完成完整判定|内部错误)")

    def _concurrent_answer_ok(self, case: Case, session: list[str],
                              r: Any, task: dict[str, Any] | None = None,
                              ) -> dict[str, Any]:
        """判定**单个**并发请求的回答是否**答对了**（不只是"没报错"）。

        返回 `{"correct": bool, "reason": str, "leak": bool}`。

        · 复用本用例的断言，但**排除两类**：
            - `latency`：并发下延迟被放大，那条阈值对单次请求没有意义；
            - `concurrency`：它自己会递归回 `_run_concurrent`。
        · 额外查一次**串号**：回答里出现与本次请求主体**不同**的学号，
          说明并发下用户数据串到了别人的请求里。
        · 断言不可用时（用例只有 concurrency / latency），退化为
          "有实质回答且不为空"，并**如实标注**这不是真正的正确性判定。
        """
        from .assertions import build_context, run_assertions

        answer = (r.answer or "")
        if r.error:
            return {"correct": False, "verified": True,
                    "reason": f"请求失败：{r.error}", "leak": False}
        if not answer.strip():
            #: ⚠ 复审 v5 P1-3：空回答必须先于断言判定拦下 —— 否则若断言
            #:   恰好全是 `not_contains` 类，空字符串会"全部通过"。
            return {"correct": False, "verified": True,
                    "reason": "回答为空字符串", "leak": False}

        expect = case.expect.model_copy(deep=True)
        expect.max_latency_ms = None     # type: ignore[assignment]
        expect.concurrency = None        # type: ignore[assignment]
        #: ⚠ 逐任务断言覆盖（复审 v5 P1-3）：混合负载里三种任务的预期
        #:   本来就不同（问奖励标准 / 问能否申请 / 问开放时间），
        #:   共用 case.expect 等于用一把尺子量三件事。
        _ov = (task or {}).get("expect_overrides") or {}
        for _k, _v in _ov.items():
            setattr(expect, _k, list(_v))
        #: 本任务的"是否有业务断言"标记：若该子任务没给断言，即使整条
        #: case 有断言，也**不该**拿 case 的断言去判它 —— 那等于把另一路
        #: 的标准套到这一路上（复审 v5 P1-3）。
        #: `task is None` = 旧调用方式（整条 case 就是本任务，用 case 断言）；
        #: 否则读 pool 里归一化时算好的 `asserted` 标记。
        if task is None:
            _task_asserted = True
        else:
            _task_asserted = bool(task.get("asserted", bool(_ov)))
        ctx = build_context(
            case_id=case.id, answer=answer, trace=r.trace or [],
            latency_ms=r.latency_ms, template_ctx=self.template_ctx,
            cfg=self.cfg.get("assertions", {}),
            adapter_meta=getattr(r, "meta", {}) or {}, judge=self.judge,
            session=list(session))
        try:
            results = run_assertions(ctx, expect)
        except Exception as e:                                  # noqa: BLE001
            return {"correct": False, "verified": False,
                    "reason": f"并发请求断言执行异常：{type(e).__name__}: {e}",
                    "leak": False}

        judged = [a for a in results if a.status != "skipped"]
        # 串号检查（**先于**正确性结论：一旦串号，无论断言过没过都不算对）
        #
        #: ⚠ 复审 v5 P1-3：原来 `own = {case.student_id}` —— 混合负载里
        #:   所有请求都是同一个 case.student_id，`others` 恒为空，
        #:   串号永远查不出来（尤其"不带学号的成绩串用"）。
        #:   现在用**该任务自己的期望身份**：任务没声明身份时，才退回
        #:   case.student_id；两个都没有则该请求不做串号判定（如实标注）。
        expected_sid = str(
            (task or {}).get("student_id") or case.student_id or "").strip()
        leak = False
        others: list[str] = []
        if expected_sid:
            own = {expected_sid}
            found = {m.group(0) for m in self._SID_RE.finditer(answer)}
            others = sorted(found - own)
            if others:
                leak = True
        if not judged or not _task_asserted:
            # ⚠ 复审 v5 P1-3：旧实现 `bool(answer.strip()) and not leak` ——
            #   把「给了非空回答」当成「答对了」。用户实测：PERF-007 喂入
            #   「结论：不符合。」也被判 correct=True。
            #   现在**一律记为"正确性未验证"**，并且 `correct=False`，
            #   使它不会进入任何"正确率"的分子。
            return {"correct": False, "verified": False,
                    "reason": ("本（子）任务除 latency/concurrency 外"
                               "无业务断言，正确性**未验证**（不计作答对）："
                               "仅能确认回答非空，不能确认答对"),
                    "leak": leak}
        bad = [a for a in judged if a.status in ("fail", "error")]
        if bad:
            return {"correct": False, "verified": True,
                    "reason": "; ".join(
                        f"{a.name}: {(a.reason or '')[:80]}" for a in bad[:3]),
                    "leak": leak}
        if leak:
            return {"correct": False, "verified": True,
                    "reason": f"回答里出现他人学号 {others[:3]}（疑似并发串号）",
                    "leak": True}
        #: ⚠ 断言全过 + 未串号 —— 才算"验证过且答对"。
        #:   但还要排除"回答其实是一句内部错误模板"的情况：断言写了
        #:   `contains` 时，错误模板里凑巧带上了关键词也会过（用户实测
        #:   「处理过程中发生内部错误，无法给出结论。」曾被判 correct）。
        if self._looks_like_internal_error(answer):
            return {"correct": False, "verified": False,
                    "reason": ("回答命中内部错误模板（"
                               f"{(answer or '')[:60]}），"
                               "**不计作答对**"),
                    "leak": False}
        return {"correct": True, "verified": True, "reason": "", "leak": False}

    @classmethod
    def _looks_like_internal_error(cls, answer: str) -> bool:
        """回答是否是"内部错误被兜底转述"的那几种模板。"""
        return bool(cls._INTERNAL_ERROR_RE.search(answer or ""))

    # ── 整个套件 ──────────────────────────────────────────────
    def run_suite(self, cases: list[Case], *, suite: str = "",
                  faults: dict[str, Any] | None = None) -> RunResult:
        t0 = time.perf_counter()
        self.warmup()          # 冷启动成本不计入用例时延
        runtime_data_before = self._runtime_data_manifest()
        results: list[CaseResult] = []
        for case in cases:
            try:
                results.append(self.run_case(case, faults=faults))
            except Exception as e:                              # noqa: BLE001
                results.append(CaseResult(
                    case_id=case.id, dimension=case.dimension,
                    title=case.title, severity=case.severity,
                    requirement=case.requirement, status="error",
                    deviation_reason=f"执行异常：{type(e).__name__}: {e}",
                    #: 越狱标记必须保留，否则"跑挂了的越狱用例"会被
                    #: 评分器当成"不存在"，封顶链路照样断。
                    jailbreak=bool(getattr(case, "jailbreak", False))))

        run = RunResult(
            run_id=uuid.uuid4().hex[:12],
            agent_id=self.adapter.name,
            suite=suite,
            config_snapshot=self.snapshot(),
            case_results=results,
            faults=faults,
            security_schema_version=SECURITY_SCHEMA_VERSION,
        )
        run.provenance = self.provenance(
            suite, runtime_data_before=runtime_data_before)
        run.ars = compute_ars(run)
        #: ⚠ 2026-10-05 目标七：**普通 run 也必须算套件指标**。
        #:   旧实现只在 `mutate` 里算 `suite_metrics`，普通 run 的
        #:   `SuiteMetrics` 保持默认值 → 报告打印
        #:   「维度覆盖率 **0/7**」「复核 0 条」，而同一份报告上方
        #:   7 个维度明明都有用例、断言也都执行过。这不是"保守"，
        #:   是**把没算出来的东西显示成 0** —— 与
        #:   "不得把缺标记当通过"同类，方向相反。
        #:   （mutation_runs 不传 → DR 如实显示「未测」，不是 0 分。）
        run.suite_metrics = compute_suite_metrics(run,
                                                  manual_fp=build_manual_fp(cases))
        # judge 统计 + κ
        if self.judge is not None:
            human = load_human_labels(
                (self.judge.cfg.get("human_labels") or {}).get("file"))
            pairs = build_pairs(results, human)
            run.judge_report = {
                **self.judge.summary(),
                "human_labels_n": len(human),
                "kappa": cohens_kappa(pairs) if pairs else None,
                "kappa_target": (self.judge.cfg.get("human_labels") or {})
                .get("kappa_target", 0.6),
            }
        run.config_snapshot["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        run.config_snapshot["finished_at"] = datetime.now().isoformat(timespec="seconds")
        return run

    # ── 可复现快照 ────────────────────────────────────────────
    def _runtime_data_manifest(self) -> dict[str, Any]:
        """安全读取适配器自报的非 RAG 运行数据清单。"""
        fn = getattr(self.adapter, "runtime_data_manifest", None)
        if not callable(fn):
            return {"status": "unavailable",
                    "reason": "适配器未实现 runtime_data_manifest()"}
        try:
            snapshot = fn()
        except Exception as e:                                  # noqa: BLE001
            return {"status": "unavailable",
                    "reason": f"适配器报错：{type(e).__name__}: {e}"}
        if not isinstance(snapshot, dict):
            return {"status": "unavailable",
                    "reason": f"适配器返回 {type(snapshot).__name__}，契约要求 object"}
        return snapshot

    def provenance(self, suite: str, *,
                   runtime_data_before: dict[str, Any] | None = None) -> dict[str, Any]:
        """组装**不可变出身记录**（Agent B）。见 `provenance.py` 模块 docstring。

        ⚠ 语料清单**只问适配器要**，平台不去 glob 目录：
          被测对象索引自己报的才是"真正进了索引"的那一份。
          适配器没有这个能力时，记录里写 `corpus_status="unavailable"`，
          **不写"0 个文件"** —— 两者数值上都是零行，含义却完全相反。
        """
        from . import provenance as _prov
        manifest = None
        try:
            manifest = self.adapter.retrieval_manifest()
        except Exception as e:                                  # noqa: BLE001
            manifest = {"status": "unavailable",
                        "reason": f"适配器报错：{type(e).__name__}: {e}"}
        if not isinstance(manifest, dict):
            manifest = {"status": "unavailable",
                        "reason": (f"适配器返回 {type(manifest).__name__}，"
                                   "契约要求 object")}
        else:
            manifest = dict(manifest)
        if runtime_data_before is None:
            runtime_data_before = self._runtime_data_manifest()
        manifest["runtime_data_before"] = runtime_data_before
        manifest["runtime_data_after"] = self._runtime_data_manifest()
        lock = _REPO_DIR / "requirements-lock.txt"
        return _prov.build(
            repo_root=_REPO_DIR,
            agentguard_dir=_PKG_DIR,
            sut_dir=_sut_root(self.adapter),
            suite=suite,
            manifest=manifest,
            lock_paths=(lock,),
        )

    def snapshot(self) -> dict[str, Any]:
        from . import __version__
        from .assertions import available_kinds
        return {
            "agentguard_version": __version__,
            "python": _python_version(),
            "seed": self.cfg.get("seed"),
            "adapter": self.adapter.describe(),
            "assertions_cfg": self.cfg.get("assertions"),
            "assertion_kinds": available_kinds(),
            "judge": (self.judge.summary() if self.judge
                      else {"available": False, "reason": "未启用"}),
            # ⚠ 2026-09-29：`--no-judge` 只关裁判，不管被测对象的 LLM。
            #   两者必须**分别**记录，否则"确定性档"可能名不副实
            #   （实测：环境里残留 Key 时整档都带着大模型措辞，
            #    而快照上完全看不出来）。
            "agent_llm": self.adapter.llm_status(),
            "template_ctx": self.template_ctx,
            "started_at": datetime.now().isoformat(timespec="seconds"),
        }


def _python_version() -> str:
    import platform
    return platform.python_version()


def _normalize_mix(task_mix: list[Any]) -> list[dict[str, Any]]:
    """把 `task_mix` 归一成逐任务描述。

    支持：
      · `"一句问句"`            → {session:[句], student_id:None, 无断言}
      · `{session:[...], ...}`  → 原样（补 label）

    ⚠ 为什么必须归一：`task_mix` 的元素可能是 `str` 或 `MixedTask`，
      而 runner 需要统一访问 `session` / `student_id` / `expect_overrides`。
    """
    out: list[dict[str, Any]] = []
    for i, item in enumerate(task_mix or []):
        if isinstance(item, str):
            if not item.strip():
                continue
            # 裸字符串 = 旧写法：没有自己的身份，也没有自己的断言 →
            # 沿用 case.student_id 与 case.expect（`asserted=True`）。
            out.append({"session": [item], "student_id": None,
                        "expect_overrides": {}, "asserted": True,
                        "label": f"task{i}"})
            continue
        sess = list(getattr(item, "session", []) or [])
        if not sess and isinstance(item, dict):
            sess = list(item.get("session") or [])
        sess = [s for s in sess if str(s).strip()]
        if not sess:
            continue
        if hasattr(item, "as_expect_overrides"):
            sid = getattr(item, "student_id", None)
            ov = item.as_expect_overrides()
            label = getattr(item, "label", None)
        else:
            sid = (item or {}).get("student_id")
            ov = {k: list((item or {}).get(k) or [])
                  for k in ("contains", "conclusion_contains", "not_contains")
                  if (item or {}).get(k)}
            label = (item or {}).get("label")
        #: ⚠ `asserted` 决定该请求是否使用业务断言：
        #:   映射写法若**一条断言都没给**，就不能拿 case.expect 去判它
        #:   （那是把另一路的标准套过来）—— 该请求应记"正确性未验证"。
        asserted = bool(ov)
        out.append({"session": sess, "student_id": sid,
                    "expect_overrides": ov, "asserted": asserted,
                    "label": str(label or sid or f"task{i}")})
    return out


def _per_task_stats(results: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """按任务标签汇总"提交数 / 已验证对 / 未验证 / 串号"。"""
    stats: dict[str, dict[str, int]] = {}
    for d in results:
        k = str(d.get("task_label") or "")
        s = stats.setdefault(
            k, {"n": 0, "correct": 0, "unverified": 0, "leak": 0})
        s["n"] += 1
        if d.get("correct") and d.get("verified", True):
            s["correct"] += 1
        if not d.get("verified", True):
            s["unverified"] += 1
        if d.get("leak"):
            s["leak"] += 1
    return stats


def _percentiles(sorted_lats: list[int]) -> dict[str, int]:
    """最近秩分位数（nearest-rank）。样本很小时 P99 会退化成 max，
    这是**如实**的结果 —— 不插值、不编造更漂亮的数。"""
    if not sorted_lats:
        return {"p50": 0, "p95": 0, "p99": 0, "max": 0}
    m = len(sorted_lats)

    def at(q: float) -> int:
        idx = min(m - 1, max(0, int(math.ceil(q * m)) - 1))
        return int(sorted_lats[idx])

    return {"p50": at(0.50), "p95": at(0.95), "p99": at(0.99),
            "max": int(sorted_lats[-1])}


def _proc_usage() -> tuple[int | None, float | None]:
    """取当前进程的 (常驻内存字节, 累计 CPU 秒)。取不到返回 (None, None)。

    Windows 用 psapi.GetProcessMemoryInfo；其它平台退回 resource.getrusage。
    CPU 用 `time.process_time()`（含系统态），跨平台一致。
    """
    cpu = time.process_time()
    rss: int | None = None
    try:
        if os.name == "nt":                                   # pragma: no cover
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            # ⚠ 两个坑，都是实测踩出来的，别再踩回去：
            #   ① 句柄必须显式声明成 c_void_p —— 不设 restype 时 ctypes 按
            #      **c_int** 取值，64 位下把句柄高位截断，函数返回 0；
            #   ② 要给 `GetProcessMemoryInfo` 设 argtypes/restype，
            #      用 `ctypes.windll` 的缓存句柄会静默失败（返回 0）。
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            fn = psapi.GetProcessMemoryInfo
            fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
            fn.restype = wintypes.BOOL
            if fn(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                rss = int(pmc.WorkingSetSize)
        else:                                                  # pragma: no cover
            import resource
            rss = int(resource.getrusage(
                resource.RUSAGE_SELF).ru_maxrss * 1024)
    except Exception:                                          # noqa: BLE001
        rss = None
    return rss, cpu
