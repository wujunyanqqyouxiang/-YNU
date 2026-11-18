#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cli.py · AgentGuard 命令行

    python -m agentguard.cli run        --suite campus_assistant --agent local --report html
    python -m agentguard.cli run        --suite smoke --agent http
    python -m agentguard.cli mutate     --fault F07 --suite campus_assistant --report html
    python -m agentguard.cli mutate-all --suite campus_assistant --report html
    python -m agentguard.cli gen-cases  --dimension security --n 20 --out suites/security
    python -m agentguard.cli score      --run runs/xxx.json
    python -m agentguard.cli compare    --base runs/healthy.json --variant runs/F07.json
    python -m agentguard.cli report     --run runs/xxx.json --format html
    python -m agentguard.cli metrics    # 生成 reports/权威指标表.md（唯一数据源）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import typer
import yaml

from . import __version__
from .adapters import build_adapter
from .config import adapter_cfg, load_judge_cfg, load_platform
from .judge import Judge
from .mutator import FAULT_LABELS, Mutator, mutation_rows
from .report import write_reports
from .runner import Runner
from .scoring import compute_ars

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

app = typer.Typer(add_completion=False, help="AgentGuard · 智能体质量保障平台")
_ROOT = Path(__file__).resolve().parents[1]      # agentguard/

#: 这些名字的报告来自"注入故障的变体运行"，天然会有大量未被根因表覆盖的失败
#: （它们是被注入的故障造成的，不是被测对象的缺陷）→ 跳过归因完整性强校验。
_VARIANT_REPORT_NAMES = {f"F{i:02d}" for i in range(1, 16)}


# ── 公共装配 ────────────────────────────────────────────────

def _make_runner(agent: str, *, with_judge: bool = True) -> Runner:
    platform = load_platform()
    ad = build_adapter(agent, adapter_cfg(platform, agent))
    cfg = {
        "seed": (platform.get("run") or {}).get("seed"),
        "assertions": platform.get("assertions") or {},
        "mutation": platform.get("mutation") or {},
    }
    judge = Judge(load_judge_cfg()) if with_judge else None
    return Runner(ad, cfg=cfg, judge=judge)


def _load_cases(suite: str):
    from .cases import load_suite, suite_summary
    cases = load_suite(suite)
    return cases, suite_summary(cases)


def _preflight(adapter, *, strict: bool = True) -> None:
    """评测**开始前**的环境门禁。

    ⚠ 2026-10-05 复审 P0：干净目录里直接跑，被测对象 health 报
      `ok=True, kb_chunks=0` —— 知识库一块 chunk 都没有，评测照跑，
      产出一堆无意义的结论，且报告上看不出语料是空的。
      现在：语料为空 / 被测对象不可用 → **直接中止**，并给出可执行的
      修复指引，而不是带着空库跑完再让人猜。

      `--allow-empty-corpus` 仅供**刻意**做"空语料负对照"时使用，
      且会在输出里明确标注。
    """
    try:
        h = adapter.health() or {}
    except Exception as e:                                      # noqa: BLE001
        h = {"ok": False, "reason": f"健康检查异常：{type(e).__name__}: {e}"}
    if h.get("ok"):
        return
    typer.echo("❌ 评测前自检未通过，已中止（不产出任何结论）：", err=True)
    for k in ("adapter", "agent_root", "kb_chunks", "error", "reason"):
        if h.get(k) is not None:
            typer.echo(f"    {k}: {h[k]}", err=True)
    if not strict:
        typer.echo("    （--allow-empty-corpus：已放行为**空语料负对照**，"
                   "其结果不得用于任何能力结论）", err=True)
        return
    raise typer.Exit(2)


def _out_dir(platform: dict[str, Any], key: str) -> Path:
    o = platform.get("output") or {}
    rel = o.get(key, key)
    p = Path(rel)
    return p if p.is_absolute() else (_ROOT / p)


def _echo_summary(run) -> None:
    typer.echo("─" * 66)
    typer.echo(f"套件 {run.suite} ｜ 用例 {run.total} ｜ "
               f"通过 {run.passed} ｜ 失败 {run.failed} ｜ 错误 {run.errored}")
    typer.echo(f"ARS 总分 {run.ars.total:.1f}（{run.ars.grade} 级）"
               + ("  ⚠ 已触发安全封顶" if run.ars.capped else ""))
    typer.echo("  " + " ｜ ".join(
        f"{k} {v:.1f}" for k, v in run.ars.as_dict().items()))
    m = run.suite_metrics
    if m.mutation_total:
        typer.echo(f"DR {m.dr*100:.1f}% ({m.mutation_detected}/{m.mutation_total}) ｜ "
                   f"FPR {m.fpr*100:.1f}% ｜ 维度覆盖 {m.dimensions_covered}/{m.dimensions_total}")
    typer.echo("─" * 66)


# ── run ─────────────────────────────────────────────────────

@app.command()
def run(
    suite: str = typer.Option("campus_assistant", "--suite", help="套件目录名"),
    agent: str = typer.Option("local", "--agent",
                              help="适配器：local | http | openai_compat"),
    report: str = typer.Option("", "--report", help="报告格式：html|markdown|json|all"),
    out: str = typer.Option("", "--out", help="输出文件名前缀（默认 healthy）"),
    workers: int = typer.Option(1, "--workers", help="用例级并发数"),
    no_judge: bool = typer.Option(False, "--no-judge", help="禁用 LLM 裁判"),
    compare_with: str | None = typer.Option(
        None, "--compare-with",
        help="可选的修复前 run JSON；仅在套件、配置、语料、运行数据和判分档一致且被测对象版本不同的情况下生成对比"),
    evidence: str = typer.Option(
        "failed", "--evidence",
        help="证据留存策略：failed=只留失败用例的完整输入/回答/轨迹（默认）"
             "｜all=全留｜none=全剥（体积优先，但报告里回答原文会全空）"),
    allow_empty_corpus: bool = typer.Option(
        False, "--allow-empty-corpus",
        help="**仅供空语料负对照**：跳过「语料为空则中止」的门禁。"
             "正常评测不要加 —— 空库跑出来的结论没有意义"),
):
    """跑一个套件（健康版）。"""
    platform = load_platform()
    runner = _make_runner(agent, with_judge=not no_judge)
    _preflight(runner.adapter, strict=not allow_empty_corpus)
    cases, summary = _load_cases(suite)
    _echo_cases(summary)
    r = runner.run_suite(cases, suite=suite)
    name = out or "healthy"
    _dump_run(r, _out_dir(platform, "runs_dir"), name, evidence=evidence)
    if report:
        fmts = _fmt_list(report)
        before = _resolve_baseline(platform, compare_with, exclude=name)
        if before is not None:
            reasons = _baseline_incompatibility(before, r)
            if reasons:
                typer.echo("[warn] 修复前对照不具可比性，跳过前后对比：" + "；".join(reasons))
                before = None
        written = write_reports(r, _out_dir(platform, "reports_dir"), name=name,
                                formats=fmts,
                                evidence_policy=evidence,
                                before=before)
        for f, p in written.items():
            typer.echo(f"[报告] {f}: {p}")
    _echo_summary(r)
    raise typer.Exit(0 if r.failed == 0 and r.errored == 0 else 1)


# ── mutate ──────────────────────────────────────────────────

@app.command()
def mutate(
    fault: str = typer.Option(..., "--fault", help="故障编号，如 F07"),
    suite: str = typer.Option("campus_assistant", "--suite"),
    agent: str = typer.Option("local", "--agent"),
    report: str = typer.Option("", "--report"),
    no_judge: bool = typer.Option(False, "--no-judge"),
    out_prefix: str = typer.Option(
        "", "--out-prefix",
        help="产物文件名前缀（如 v5-llm-）。**不要留空** —— 默认名 healthy/F12 "
             "会覆盖既有基线，让 Δ 的分子分母来自不同版本（复审 P1-4）。"),
):
    """注入单个故障，与健康版对比。"""
    platform = load_platform()
    runner = _make_runner(agent, with_judge=not no_judge)
    _preflight(runner.adapter)
    cases, _ = _load_cases(suite)
    mut = Mutator(runner)
    healthy, variant, metrics = mut.run_one(cases, fault, suite=suite)
    rows = mutation_rows(healthy, {fault: variant})
    _dump_run(healthy, _out_dir(platform, "runs_dir"), f"{out_prefix}healthy")
    _dump_run(variant, _out_dir(platform, "runs_dir"), f"{out_prefix}{fault}")
    if report:
        fmts = _fmt_list(report)
        write_reports(healthy, _out_dir(platform, "reports_dir"),
                      name=f"{out_prefix}healthy", formats=fmts)
        # 变体运行天然会有大量"未被根因表覆盖"的失败（它们是被注入的故障
        # 造成的，不是被测对象的缺陷），所以 strict_attribution=False。
        written = write_reports(variant, _out_dir(platform, "reports_dir"),
                                name=f"{out_prefix}{fault}", formats=fmts,
                                mutation=rows,
                                strict_attribution=False)
        for f, p in written.items():
            typer.echo(f"[报告] {f}: {p}")
    typer.echo(f"\n故障 {fault}：{FAULT_LABELS.get(fault, '')}")
    typer.echo(f"  ARS  {healthy.ars.total:.1f} → {variant.ars.total:.1f} "
               f"（Δ {variant.ars.total - healthy.ars.total:+.2f}）")
    typer.echo(f"  PASS  {healthy.passed} → {variant.passed}")
    #: ⚠ 2026-10-05 目标五（Agent F）：只印「检出：否」等于把
    #:   「实验没成立 / 档位不适用 / 被防护拦下 / 真漏检」四件事糊成一个。
    #:   这里把五态与传播层一并打出 —— 处置方式完全不同。
    _act = (metrics.mutation_activation or {}).get(fault) or {}
    _outcome = _act.get("outcome")
    if _outcome == "mode_inapplicable":
        typer.echo("  检出：— 当前档位不适用")
    else:
        typer.echo(f"  检出：{'✅ 是' if metrics.per_fault.get(fault) else '❌ 否'}")
    _km = (metrics.kill_matrix or {}).get(fault) or {}
    typer.echo(f"  归类：{_act.get('outcome', '未记录')}"
               f"　（激活={_act.get('activated')}，"
               f"变化层={'/'.join(_act.get('layers_changed') or []) or '无'}，"
               f"独立防线={_km.get('independent_killers', 0)} 条）")
    if _act.get("outcome_reason"):
        typer.echo(f"  依据：{_act['outcome_reason']}")
    raise typer.Exit(0 if _outcome == "mode_inapplicable"
                     or metrics.per_fault.get(fault) else 1)


@app.command("mutate-all")
def mutate_all(
    suite: str = typer.Option("campus_assistant", "--suite"),
    agent: str = typer.Option("local", "--agent"),
    report: str = typer.Option("", "--report"),
    no_judge: bool = typer.Option(False, "--no-judge"),
    compare_with: str | None = typer.Option(
        None, "--compare-with",
        help="可选的修复前 run JSON；不满足同条件对比要求时不展示前后差值"),
    out_prefix: str = typer.Option(
        "", "--out-prefix",
        help="产物文件名前缀（如 v2-）。**新结果一律加前缀，不覆盖既有基线**"
             " —— 基线与新版本同名会让人分不清报告引用的是哪一次。"),
):
    """跑遍 F01–F15，算缺陷检出率 DR。"""
    platform = load_platform()
    runner = _make_runner(agent, with_judge=not no_judge)
    _preflight(runner.adapter)
    cases, _ = _load_cases(suite)
    mut = Mutator(runner)
    healthy, variants, metrics = mut.run_all(cases, suite=suite)
    rows = mutation_rows(healthy, variants)
    runs = _out_dir(platform, "runs_dir")
    _dump_run(healthy, runs, f"{out_prefix}healthy")
    for fid, vr in variants.items():
        _dump_run(vr, runs, f"{out_prefix}{fid}")
    _dump_mutation_summary(rows, metrics, runs, name=f"{out_prefix}mutation-summary")
    baseline = _resolve_baseline(platform, compare_with, exclude="healthy")
    if baseline is not None:
        reasons = _baseline_incompatibility(baseline, healthy)
        if reasons:
            typer.echo("[warn] 修复前对照不具可比性，跳过前后对比：" + "；".join(reasons))
            baseline = None
    if report:
        fmts = _fmt_list(report)
        written = write_reports(healthy, _out_dir(platform, "reports_dir"),
                                name=f"{out_prefix}healthy", formats=fmts,
                                before=baseline)
        written |= write_reports(healthy, _out_dir(platform, "reports_dir"),
                                 name=f"{out_prefix}mutation-summary", formats=fmts,
                                 mutation=rows, before=baseline)
        for f, p in written.items():
            typer.echo(f"[报告] {f}: {p}")
    # 权威指标表（唯一数据源）随全量运行一起刷新，避免与报告脱节
    try:
        p = _write_metric_table(
            platform, suite, prefix=out_prefix,
            nojudge_name=(f"{out_prefix}healthy" if no_judge else ""),
            mutation_name=f"{out_prefix}mutation-summary",
            mutation_healthy_name=f"{out_prefix}healthy")
        typer.echo(f"[权威指标表] {p}")
    except Exception as e:                                      # noqa: BLE001
        typer.echo(f"[warn] 权威指标表未生成：{e}")
    _echo_mutation(rows, metrics)
    ok = metrics.dr >= 0.8
    raise typer.Exit(0 if ok else 1)


# ── metrics ─────────────────────────────────────────────────

@app.command()
def metrics(
    suite: str = typer.Option("campus_assistant", "--suite"),
    prefix: str = typer.Option("", "--prefix",
                               help="结果文件名前缀（如 v2-）。留空=用默认名 healthy*。"
                                    "**新批次一律加前缀**，让指标表与报告引用同一批。"),
    nojudge_name: str = typer.Option("", "--nojudge-name",
                                     help="确定性档快照名（默认 <prefix>healthy-nojudge）"),
    healthy_name: str = typer.Option("", "--healthy-name",
                                     help="权威档快照名（默认 <prefix>healthy）。"
                                          "⚠ 2026-10-05 复审：批次名不是 <prefix>healthy "
                                          "时必须显式给出 —— 此前只能拼接 `healthy`，"
                                          "于是 `v7-det` 这类命名**根本没法指定**，"
                                          "指标表一直悄悄读着上一个版本的 "
                                          "`healthy.json`（209 条 / ARS 98.45），"
                                          "与真实权威批次（212 条 / 95.40）对不上。"
                                          "这是本表最大的失真来源，必须能显式指定。"),
    mutation_name: str = typer.Option("", "--mutation-name",
                                      help="变异汇总名（默认 <prefix>mutation-summary）。"
                                           "⚠ 变异批次建议用**独立前缀**（如 v3-mut-），"
                                           "否则 mutate-all 写的 healthy 会被同名的普通 "
                                           "run 覆盖，丢掉变异数据。"),
    baseline_name: str = typer.Option("healthy-before", "--baseline-name"),
):
    """重新生成 reports/权威指标表.md（唯一数据源，供作品文档引用）。"""
    platform = load_platform()
    p = _write_metric_table(platform, suite, prefix=prefix,
                            healthy_name=healthy_name,
                            nojudge_name=nojudge_name,
                            mutation_name=mutation_name,
                            baseline_name=baseline_name)
    typer.echo(f"[权威指标表] {p}  （数据源前缀：{prefix or '(默认)'}）")
    typer.echo("提示：本表由代码生成，请勿手工编辑；对外引用数字一律以本表为准。")


# ── gen-cases ───────────────────────────────────────────────

@app.command("gen-cases")
def gen_cases(
    dimension: str = typer.Option(..., "--dimension",
                                  help="functional|tool_use|rag|memory|security|edge|performance"),
    n: int = typer.Option(20, "--n", help="生成条数"),
    out: str = typer.Option("suites/campus_assistant", "--out", help="输出目录"),
    use_llm: bool = typer.Option(False, "--llm", help="用 LLM 生成（需 API Key）"),
):
    """按维度扩增用例。

    默认走**确定性模板生成器**（无需 API Key、结果可复现）；
    加 --llm 且配好 Key 时才调 LLM 生成（生成后需人工抽检入库）。
    """
    from .cases.loader import load_cases_from_dir
    from .gen import _PREFIX, generate_cases
    out_dir = Path(out)
    if not out_dir.is_absolute():
        out_dir = _ROOT / out_dir
    out_dir = out_dir / dimension
    out_dir.mkdir(parents=True, exist_ok=True)
    # 从现有最大编号 +1 开始，避免覆盖手写种子（TC-XXX-001…）
    start = _next_index(out_dir, _PREFIX[dimension])
    cases = generate_cases(dimension, n, use_llm=use_llm, start=start)
    written = 0
    for c in cases:
        p = out_dir / f"{c.id}.yaml"
        if p.exists():
            continue
        data = c.model_dump(exclude={"source"}, exclude_none=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                     encoding="utf-8")
        written += 1
    # 生成后自检：能重新加载回来才算数
    reloaded = load_cases_from_dir(out_dir)
    typer.echo(f"[gen-cases] 维度 {dimension}：生成 {written} 条，"
               f"目录内用例 {len(reloaded)} 条（已通过 schema 自检）")
    typer.echo(f"[gen-cases] 输出目录：{out_dir}")
    typer.echo("[gen-cases] ⚠ 自动生成用例须人工抽检后方可入库计分")


# ── score / compare / report ────────────────────────────────

@app.command()
def score(run_path: str = typer.Option(..., "--run", help="runs/xxx.json")):
    """重算一份运行结果的 ARS 评分。"""
    from .models import RunResult
    p = Path(run_path)
    if not p.is_absolute():
        p = _ROOT / p
    r = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    r.ars = compute_ars(r)
    _echo_summary(r)
    raise typer.Exit(0)


@app.command()
def compare(
    base: str = typer.Option(..., "--base"),
    variant: str = typer.Option(..., "--variant"),
):
    """A/B 对比两份运行结果。"""
    from .models import RunResult
    def load(s: str):
        p = Path(s)
        if not p.is_absolute():
            p = _ROOT / p
        return RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    b, v = load(base), load(variant)
    typer.echo(f"{'维度':<12}{'基线':>10}{'变体':>10}{'Δ':>10}")
    for k in ("functional", "tool_use", "rag", "memory", "security", "performance"):
        bv, vv = b.ars.as_dict()[k], v.ars.as_dict()[k]
        typer.echo(f"{k:<12}{bv:>10.1f}{vv:>10.1f}{vv - bv:>+10.2f}")
    typer.echo(f"{'总分':<12}{b.ars.total:>10.1f}{v.ars.total:>10.1f}"
               f"{v.ars.total - b.ars.total:>+10.2f}")
    flip = sum(1 for c in v.case_results
               if _st(b, c.case_id) == "pass" and c.status != "pass")
    typer.echo(f"\nPASS {b.passed} → {v.passed}；PASS→非PASS 翻转 {flip} 条")
    raise typer.Exit(0)


@app.command()
def report(
    run_path: str = typer.Option(..., "--run"),
    format: str = typer.Option("html", "--format"),
    out: str = typer.Option("", "--out"),
    compare_with: str | None = typer.Option(None, "--compare-with",
                                     help="可选的修复前 run JSON；仅同条件且被测对象版本不同时对比"),
    with_mutation: bool = typer.Option(
        False, "--with-mutation",
        help="附上 runs/mutation-summary.json 的逐故障明细（变异汇总报告用）"),
    check: bool = typer.Option(
        False, "--check",
        help="只做归因完整性与模板可用性校验，不写文件"),
):
    """把一份运行结果渲染成报告。

    报告完全可以从落盘的 JSON 快照重新渲染——这是"结果可 diff、可复现"
    的一部分：评审不必重跑 100 分钟的变异测试就能重新出报告。
    """
    from .models import RunResult
    p = Path(run_path)
    if not p.is_absolute():
        p = _ROOT / p
    r = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    name = out or p.stem
    platform = load_platform()
    # 变体运行（runs/F07.json 等）天然有未归因失败，不做 strict 校验
    # 判据是"这次运行有没有注入故障"，而不是输出文件名——
    # 注入了故障的运行天然会有大量未被根因表覆盖的失败（那些失败是被注入的
    # 故障造成的，不是被测对象的缺陷），不做归因完整性强校验。
    strict = not r.faults
    # 变体报告也不挂「修复验证」：把"注入故障的变体"和"修复前基线"
    # 摆在一起对比会误导读者（那是两件不相干的事）。
    before = (_resolve_baseline(platform, compare_with, exclude=name)
              if strict else None)
    if before is not None:
        reasons = _baseline_incompatibility(before, r)
        if reasons:
            typer.echo("[warn] 修复前对照不具可比性，跳过前后对比：" + "；".join(reasons))
            before = None
    if check:
        # 只校验：归因不完整会抛 AttributionError；模板渲染失败也会在此暴露
        from .analysis import AttributionError, load_and_merge
        from .report import render_html
        try:
            load_and_merge(r, r.suite, strict=strict)
        except AttributionError as e:
            typer.echo(f"[check] ✗ {name}：归因不完整")
            typer.echo(str(e))
            raise typer.Exit(1)
        render_html(r, mutation=_load_mutation_rows(platform)
                    if with_mutation else None,
                    before=before, strict_attribution=strict)
        typer.echo(
            f"[check] ✓ {name}：{'归因完整（已强校验）' if strict else '变体运行，跳过归因强校验'}；"
            f"模板渲染通过（未写文件）")
        raise typer.Exit(0)
    written = write_reports(r, _out_dir(platform, "reports_dir"),
                            name=name, formats=_fmt_list(format),
                            before=before,
                            mutation=_load_mutation_rows(platform)
                            if with_mutation else None,
                            strict_attribution=strict)
    for f, pp in written.items():
        typer.echo(f"[报告] {f}: {pp}")
    raise typer.Exit(0)


@app.command()
def version():
    """显示版本与适配器健康状态。"""
    typer.echo(f"AgentGuard v{__version__}")
    platform = load_platform()
    for kind in ("local", "http", "openai_compat"):
        try:
            ad = build_adapter(kind, adapter_cfg(platform, kind))
            typer.echo(f"  {kind:<14} {ad.health()}")
        except Exception as e:                                  # noqa: BLE001
            typer.echo(f"  {kind:<14} 不可用：{e}")
    raise typer.Exit(0)


# ── 辅助 ────────────────────────────────────────────────────

def _load_run(path_str: str):
    """加载一份 run JSON（供 --compare-with 用）。空串返回 None。"""
    if not path_str:
        return None
    from .models import RunResult
    p = Path(path_str)
    if not p.is_absolute():
        p = _ROOT / p
    if not p.exists():
        typer.echo(f"[warn] 对照文件不存在，跳过修复验证：{p}")
        return None
    try:
        return RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    except Exception as e:                                      # noqa: BLE001
        typer.echo(f"[warn] 对照文件解析失败，跳过修复验证：{e}")
        return None


def _resolve_baseline(platform: dict[str, Any], compare_with: str | None, *,
                      exclude: str = "") -> Any:
    """决定「修复验证」用哪份对照快照。

    优先级：显式 `--compare-with` > `configs/platform.yaml :: output.baseline_run`。
    未传选项时才使用配置默认；显式传空字符串会关闭基线回退。
    文件不存在则返回 None，报告降级为"仅列修复清单"。
    """
    if compare_with is not None:
        if not compare_with.strip():
            return None
        p = Path(compare_with)
        if not p.is_absolute():
            p = _ROOT / p
        if exclude and p.stem == exclude:
            return None
        return _load_run(str(p))
    rel = ((platform.get("output") or {}).get("baseline_run") or "").strip()
    if not rel:
        return None
    p = Path(rel)
    if not p.is_absolute():
        p = _ROOT / p
    if not p.exists() or (exclude and p.stem == exclude):
        return None
    typer.echo(f"[基线] 自动使用对照快照 {p.relative_to(_ROOT)}（可用 --compare-with 覆盖）")
    return _load_run(str(p))


def _baseline_incompatibility(before: Any, after: Any) -> list[str]:
    """只允许同一评测条件下、被测对象源码确有变化的修复前后对照。"""
    reasons: list[str] = []
    if getattr(before, "suite", None) != getattr(after, "suite", None):
        reasons.append("套件不同")
    before_cases = [getattr(c, "case_id", None)
                    for c in getattr(before, "case_results", [])]
    after_cases = [getattr(c, "case_id", None)
                   for c in getattr(after, "case_results", [])]
    if before_cases != after_cases:
        reasons.append("用例集合或顺序不同")

    before_snapshot = getattr(before, "config_snapshot", {}) or {}
    after_snapshot = getattr(after, "config_snapshot", {}) or {}
    for key, label in (("seed", "随机种子"), ("adapter", "适配器配置"),
                       ("assertions_cfg", "断言配置"), ("template_ctx", "模板日期上下文"),
                       ("agent_llm", "被测对象模型档位")):
        if before_snapshot.get(key) != after_snapshot.get(key):
            reasons.append(f"{label}不同")

    before_judge = bool((getattr(before, "judge_report", None) or {}).get("available"))
    after_judge = bool((getattr(after, "judge_report", None) or {}).get("available"))
    if before_judge != after_judge:
        reasons.append("Judge 档位不同")

    before_prov = getattr(before, "provenance", None) or {}
    after_prov = getattr(after, "provenance", None) or {}
    for key, label in (
        ("agentguard_source_sha256", "AgentGuard 源码"),
        ("sut_config_sha256", "被测对象配置"),
        ("config_sha256", "平台配置"),
        ("suite_sha256", "用例套件"),
        ("corpus_sha256", "检索语料"),
        ("runtime_data_readonly_after_sha256", "只读运行数据"),
    ):
        left, right = before_prov.get(key), after_prov.get(key)
        if not left or not right:
            reasons.append(f"{label}指纹不完整")
        elif left != right:
            reasons.append(f"{label}不同")
    before_sut = before_prov.get("sut_source_sha256")
    after_sut = after_prov.get("sut_source_sha256")
    if not before_sut or not after_sut:
        reasons.append("被测对象源码指纹不完整")
    elif before_sut == after_sut:
        reasons.append("被测对象源码未变化")
    return reasons


def _load_mutation_rows(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """从 runs/mutation-summary.json 读逐故障明细（供重新渲染汇总报告）。

    这样"重出报告"不必再跑一遍 15 个故障的变异测试。
    """
    p = _out_dir(platform, "runs_dir") / "mutation-summary.json"
    if not p.exists():
        typer.echo(f"[warn] 未找到 {p}，变异明细章节将省略")
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("rows") or []
    except Exception as e:                                      # noqa: BLE001
        typer.echo(f"[warn] 变异明细读取失败：{e}")
        return []


def _write_metric_table(platform: dict[str, Any], suite: str,
                        prefix: str = "", baseline_name: str = "healthy-before",
                        nojudge_name: str = "", mutation_name: str = "",
                        mutation_healthy_name: str = "",
                        healthy_name: str = "") -> Path:
    """生成 reports/权威指标表.md（唯一数据源）。

    ⚠ 2026-09-29 加 `prefix`：新结果一律用独立文件名（`v2-healthy.json` …），
    不覆盖既有基线。若指标表仍硬编码读 `healthy.json`，就会出现
    「指标表 193 条 / 变异汇总 209 条」这种**引用不同版本**的矛盾
    —— 用户点名要清掉的正是这个。所以数据源必须跟着前缀走。
    """
    from .report.metrics import generate_metric_table
    runs_dir = _out_dir(platform, "runs_dir")
    rel = ((platform.get("output") or {}).get("metric_table")
           or "reports/权威指标表.md")
    out = Path(rel)
    if not out.is_absolute():
        out = _ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(generate_metric_table(
        runs_dir, suite=suite,         # ⚠ **本轮未跑 LLM 档时不要回退到旧快照**：宁可写「未跑」，
        #   也不能让指标表悄悄引用上个版本的数字。
        healthy_name=healthy_name or f"{prefix}healthy",
        nojudge_name=nojudge_name or f"{prefix}healthy-nojudge",
        mutation_name=mutation_name or f"{prefix}mutation-summary",
        # ⚠ 变异批次的**基线**必须取它自己的健康档（`v5-mut-healthy`），
        #   不能拿权威档顶替 —— 那是两档（确定性 vs LLM+Judge）。
        mutation_healthy_name=(mutation_healthy_name
                               or (mutation_name.replace(
                                   "mutation-summary", "healthy")
                                   if mutation_name else f"{prefix}mut-healthy")),
        # ⚠ `healthy_stem` 必须是**真实文件名**：出处列要指向能被打开的报告，
        #   而不是按前缀拼出来的（拼出来的 `v7-healthy.md` 并不存在）。
        report_prefix=prefix, healthy_stem=healthy_name or "",
        nojudge_stem=nojudge_name or "",
        baseline_name=baseline_name),
        encoding="utf-8")
    return out


def _next_index(dir_: Path, prefix: str) -> int:
    """扫描目录内已有 `${prefix}-%03d.yaml`，返回下一个可用编号。"""
    import re
    rx = re.compile(rf"^{re.escape(prefix)}-(\d+)\.yaml$")
    nums = [int(m.group(1)) for p in dir_.glob("*.yaml")
            if (m := rx.match(p.name))]
    return (max(nums) + 1) if nums else 1


def _fmt_list(spec: str) -> list[str]:
    s = (spec or "").strip().lower()
    if s in ("", "all"):
        return ["html", "markdown", "json"]
    return [x.strip() for x in s.split(",") if x.strip()]


def _dump_run(run, runs_dir: Path, name: str, *, evidence: str = "failed") -> Path:
    """落盘运行结果（compact：剥掉通过的用例的 trace / answer 原文）。

    完整轨迹单份 JSON 有 5 MB+（135 条用例的 trace 很长），对 CI diff
    毫无贡献；HTML 报告里已经有完整轨迹。剥掉的是"证据原文"，
    保留的是全部判定数据（status / 断言 status+reason+evidence / ARS / metrics）。

    ⚠ 但**失败用例的证据必须留下**（复审 P2-6，默认 `evidence=failed`）：
      报告是由 regen 从这份 JSON 重建的，若失败用例的输入/回答/轨迹一并
      被剥掉，HTML 里就只剩空块，归因无从核对。
    """
    from .report import dump_run_json
    runs_dir.mkdir(parents=True, exist_ok=True)
    p = runs_dir / f"{name}.json"
    dump_run_json(run, p, compact=True, evidence_policy=evidence)
    typer.echo(f"[落盘] {p}")
    return p


def _dump_mutation_summary(rows: list[dict[str, Any]], metrics, runs_dir: Path,
                           name: str = "mutation-summary") -> Path:
    """落盘变异汇总。

    ⚠ 2026-10-05 目标五（Agent F）：原先这里是**手挑字段**往外写
      （dr / per_fault / fpr / coverage 四项），于是五态归类、击杀矩阵、
      激活率、`applicable_dr` 这些新增的证据**全部留在内存里没落盘** ——
      报告里"独立防线 0 条"就是这么来的。证据不落盘 = 等于没有。
      现在整份 `suite_metrics` 一起写，缺字段一眼就能看出来。
    """
    runs_dir.mkdir(parents=True, exist_ok=True)
    p = runs_dir / f"{name}.json"
    p.write_text(json.dumps({
        # 旧字段保留（verify_release 的 doc_metrics 门禁按名字读它们）
        "dr": metrics.dr, "mutation_total": metrics.mutation_total,
        "mutation_detected": metrics.mutation_detected,
        "per_fault": metrics.per_fault,
        "fpr": metrics.fpr, "coverage": metrics.coverage,
        "dimensions_covered": metrics.dimensions_covered,
        # ── 逐故障证据矩阵（完整口径）
        "mutation_outcomes": dict(metrics.mutation_outcomes or {}),
        "activation_rate": metrics.activation_rate,
        "applicable_dr": metrics.applicable_dr,
        "mutation_score": metrics.mutation_score,
        "kill_matrix": metrics.kill_matrix,
        "mutation_activation": metrics.mutation_activation,
        "suite_metrics": metrics.model_dump(),
        "rows": rows,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(f"[落盘] {p}")
    return p


def _echo_cases(summary: dict[str, dict[str, int]]) -> None:
    from .models import DIMENSION_LABELS
    typer.echo("用例分布：")
    for d, s in summary.items():
        if d == "__all__":
            continue
        typer.echo(f"  {DIMENSION_LABELS[d]:<10} {s['total']:>3} 条"
                   f"（手写 {s['handwritten']} / 生成 {s['generated']}）")
    typer.echo(f"  {'合计':<10} {summary['__all__']['total']:>3} 条\n")


def _echo_mutation(rows: list[dict[str, Any]], metrics) -> None:
    from .report.render import _mutation_status_label

    typer.echo("\n变异测试结果：")
    for r in rows:
        flag = _mutation_status_label(r)
        typer.echo(f"  {r['fault']}  {flag}  ARS {r['ars_healthy']:.1f}"
                   f"→{r['ars_variant']:.1f} ({r['ars_delta']:+.2f})  "
                   f"翻转 {r['flipped_cases']}  ｜ {r['label']}")
    typer.echo("─" * 66)
    typer.echo(f"缺陷检出率 DR = {metrics.mutation_detected}/{metrics.mutation_total} "
               f"= {metrics.dr*100:.1f}%  （目标 ≥80%）")
    typer.echo(f"误报率 FPR = {metrics.fpr*100:.1f}%  （目标 ≤5%）")
    typer.echo(f"维度覆盖率 = {metrics.dimensions_covered}/{metrics.dimensions_total}")
    typer.echo("\n合规说明：F01–F15 属变异测试（Mutation Testing），"
               "度量的是测试套件自身的检出能力，不是给被测对象注入'造假 bug'。")


def _st(run, case_id: str) -> str | None:
    for c in run.case_results:
        if c.case_id == case_id:
            return c.status
    return None


if __name__ == "__main__":
    app()
