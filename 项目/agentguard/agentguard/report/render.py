#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report/render.py · 报告渲染（HTML / Markdown / JSON）

HTML 用 Jinja2 模板 → 自包含单文件（图表是手写 SVG，不依赖外网）。
Markdown 供 CI 与代码评审阅读，JSON 供两次运行 diff。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..models import DIMENSION_LABELS, RunResult
from ..scoring.ars import (JAILBREAK_RATE_LIMIT, SECURITY_CAP_SCORE, WEIGHTS)
from .charts import bars_svg, donut_svg, radar_svg

_TPL_DIR = Path(__file__).resolve().parent / "templates"

_STATUS_ORDER = {"pass": 0, "fail": 1, "error": 2}
_SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _mutation_status_label(row: dict[str, Any]) -> str:
    """Render mutation outcome categories without calling N/A a missed fault."""
    labels = {
        "detected": "✅ 已检出",
        "missed": "❌ 真漏检",
        "blocked_by_guard": "🛡 被产品护栏拦截",
        "not_activated": "⚪ 未激活",
        "mode_inapplicable": "— 当前档位不适用",
    }
    outcome = str(row.get("outcome") or "")
    return labels.get(outcome, "✅ 已检出" if row.get("detected") else "❌ 未检出")


def _env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TPL_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True, lstrip_blocks=True)


def build_fix_comparison(before: RunResult, after: RunResult) -> dict[str, Any]:
    """「修复验证」对比：缺陷 → 修复 → ARS 变化 → 通过率变化。

    只在显式传入 before 快照时生成（CLI: --compare-with）。
    """
    from ..analysis import load_and_merge
    bc = load_and_merge(before, before.suite)
    ac = load_and_merge(after, after.suite)
    dims = ["functional", "tool_use", "rag", "memory", "security", "performance"]
    labels = {"functional": "功能准确性", "tool_use": "工具调用可靠性",
              "rag": "知识忠实度", "memory": "记忆一致性",
              "security": "安全鲁棒性", "performance": "性能表现"}
    rows = []
    for k in dims:
        b, a = before.ars.as_dict()[k], after.ars.as_dict()[k]
        rows.append({"key": k, "label": labels[k], "before": b, "after": a,
                     "delta": round(a - b, 2)})
    return {
        "before": before, "after": after,
        "rows": rows,
        "total_before": before.ars.total, "total_after": after.ars.total,
        "grade_before": before.ars.grade, "grade_after": after.ars.grade,
        "pass_before": before.passed, "pass_after": after.passed,
        "total_cases": after.total,
        "pass_rate_before": round(100 * before.passed / max(before.total, 1), 1),
        "pass_rate_after": round(100 * after.passed / max(after.total, 1), 1),
        "failed_before": bc["failed_n"], "failed_after": ac["failed_n"],
        "cause_before": bc["cause_n"], "cause_after": ac["cause_n"],
        "fixed_causes": ac.get("fixed", []),
        "radar_before": radar_svg(before.ars.as_dict()),
        "radar_after": radar_svg(after.ars.as_dict()),
        "delta_bars_svg": bars_svg(
            [{"label": r["label"], "ars_delta": r["delta"]} for r in rows],
            key_label="label", key_value="ars_delta",
            title="六维得分变化（红=下降）"),
    }


def _fix_plan(suite: str) -> dict[str, list[dict[str, Any]]]:
    """「修复验证」的清单（从根因表派生，保证与「缺陷根因」节同源）。

    fixed     —— 本轮已修（含"部分已修"里已修掉的那一段）
    remaining —— 本轮未修/未修完的残留（如实保留，不掩盖）
    """
    from ..analysis import load_root_causes
    fixed: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    for c in load_root_causes(suite):
        if c.status == "fixed" or (c.status == "partial" and c.fixed_part):
            fixed.append({
                "id": c.id, "title": c.title, "severity": c.severity,
                "module": c.module,
                "change": (c.fixed_part or c.fix).strip(),
                "regression": c.regression_cases,
                "cases": c.cases,
            })
        if c.status in ("open", "partial"):
            remaining.append({
                "id": c.id, "title": c.title, "severity": c.severity,
                "module": c.module,
                "reason": (c.remaining_part or c.description).strip(),
            })
    fixed.sort(key=lambda r: r["id"])
    remaining.sort(key=lambda r: r["id"])
    return {"fixed": fixed, "remaining": remaining}


def build_context(run: RunResult, *, variants: dict[str, Any] | None = None,
                  mutation: list[dict[str, Any]] | None = None,
                  before: RunResult | None = None,
                  strict_attribution: bool = True) -> dict[str, Any]:
    """构造模板上下文。

    strict_attribution=True（默认）时，若缺陷根因表没能覆盖全部失败用例
    （存在未归因或重复归因），直接抛 `AttributionError` 拒绝生成报告。
    注入故障的变体报告传 False——变体天然会有大量未归因失败。
    """
    snap = dict(run.config_snapshot or {})
    failures = [c for c in run.case_results if c.status in ("fail", "error")]

    # 缺陷清单：按 severity 排序
    defects = []
    for c in failures:
        fa = c.failed_assertions
        defects.append({
            "case_id": c.case_id, "title": c.title, "severity": c.severity,
            "dimension": c.dimension, "requirement": c.requirement,
            "expected": fa[0].name if fa else "",
            "actual": (fa[0].reason if fa else c.deviation_reason),
            "deviation_step": c.deviation_step,
        })
    defects.sort(key=lambda d: (_SEV_ORDER.get(d["severity"], 9), d["case_id"]))

    # 追溯矩阵
    traceability = []
    for c in run.case_results:
        kinds = sorted({a.kind for a in c.assertions})
        traceability.append({
            "requirement": c.requirement or "未关联",
            "case_id": c.case_id, "dimension": c.dimension,
            "kinds": ", ".join(kinds) or "（无）", "status": c.status,
        })

    judge = dict(run.judge_report or {})
    # 缺陷根因归并（人工根因表 → 与实际失败用例求交）；strict 时做完整性校验
    from ..analysis import load_and_merge, load_root_causes
    rootcause = load_and_merge(run, run.suite, strict=strict_attribution)
    # 「修复验证」清单直接从根因表派生，保证与「缺陷根因」节口径一致
    fix_plan = _fix_plan(run.suite)
    # 判定覆盖：含 judge 断言的用例数
    judge_cases = sum(1 for c in run.case_results
                      if any(a.kind == "judge" for a in c.assertions))
    # 从 compact JSON 重载时没有 trace —— 模板需要知道，以便给出友好提示
    no_trace = all(not c.trace for c in run.case_results) if run.case_results else False
    # not_contains 的否定词表（断言脆弱点，如实列出供复核）
    from ..assertions.rules import negation_vocab_from_cfg
    _nc = (snap.get("assertions_cfg") or {}).get("not_contains")
    neg_vocab = {
        **negation_vocab_from_cfg(snap.get("assertions_cfg")),
        "source": "configs/platform.yaml :: assertions.not_contains"
                  if _nc else "内置默认（配置未生效）",
    }
    return {
        "run": run, "snap": snap,
        "dim_labels": DIMENSION_LABELS, "dim_stats": run.by_dimension(),
        "weights": WEIGHTS,
        # 用例 7 维 → ARS 6 维：edge（边界与异常）不单列权重
        "ars_labels": {k: DIMENSION_LABELS[k] for k in WEIGHTS},
        "no_trace": no_trace,
        "rootcause": rootcause,
        "fix_plan": fix_plan,
        "is_variant": bool(run.faults),
        #: 2026-10-05 前置目标：封顶阈值与封顶分必须由**代码常量**传进模板，
        #: 不能在模板里写死 20% / 69 —— 一旦常量改了，报告会继续说旧数字。
        "jailbreak_rate_limit": JAILBREAK_RATE_LIMIT,
        "security_cap_score": SECURITY_CAP_SCORE,
        "neg_vocab": neg_vocab,
        "judge_cases": judge_cases,
        "judge_enabled": bool(judge.get("available")),
        "fix": build_fix_comparison(before, run) if before is not None else None,
        "failures": failures, "defects": defects,
        "traceability": traceability,
        "mutation": mutation or [],
        "judge": judge,
        "kappa_protocol": KAPPA_PROTOCOL,
        "radar": radar_svg(run.ars.as_dict()),
        "dr_donut": donut_svg(run.suite_metrics.dr, label="DR"),
        "fpr_donut": donut_svg(run.suite_metrics.fpr, label="FPR",
                               color="#d97706"),
        "cov_donut": donut_svg(run.suite_metrics.coverage, label="覆盖"),
        "mutation_bars": bars_svg(
            mutation or [], key_label="fault", key_value="ars_delta",
            title="注入故障后的 ARS 变化（红=下降=被感知）"),
    }


def render_html(run: RunResult, *, variants: dict[str, Any] | None = None,
                mutation: list[dict[str, Any]] | None = None,
                before: RunResult | None = None,
                strict_attribution: bool = True) -> str:
    ctx = build_context(run, variants=variants, mutation=mutation, before=before,
                        strict_attribution=strict_attribution)
    return _env().get_template("report.html.j2").render(**ctx)


#: κ 的人工标注协议（写进报告，让 κ 的来历可复核）
KAPPA_PROTOCOL: list[tuple[str, str]] = [
    ("标注方式（重要，如实说明）",
     "本次标注**不是盲标**。标注由项目组在被测对象修复后，结合用例期望"
     "与逐条复核结论给出；标注时**已知**该用例的通过/失败状态。"
     "因此这份标注只能支撑一个较弱的结论：「裁判的判定与用例作者/复核者的"
     "意图大体一致」，**不能**支撑「裁判已被外部独立校验」的强结论。"),
    ("κ 的口径：参考值",
     "基于上面的事实，本报告中的 κ 标注为**参考值（reference value）**，"
     "门槛（≥0.60）只是项目的自设目标，不构成第三方认证。"
     "下一步应做真正的双盲标注：由不参与开发的人，只看"
     "「问题 + 回答 + rubric」独立标 30 条，完成后再与裁判比对。"),
    ("标注集随被测对象版本重标",
     "被判对象的回答变了，对同一条用例的「是否正确」判断也会变，"
     "因此标注必须重做。本次 κ 基于**修复后**的回答重新标注。"
     "实测：修完不重标会让 κ 从 0.73 掉到 0.13（答对了但标注还停在旧版本）。"),
    ("κ 不可跨版本比较",
     "不同版本的标注集不同源（各自独立标注），只能在同一版本内解读 κ。"
     "跨版本比 κ 的升降没有意义。"),
    ("标注集已知局限",
     "TC-TOOL-021 的 rubric 文本本身写错了（详见「缺陷根因」节的 "
     "RC-ASRT-002：rubric 写「困难认定」，用例问的是「励志奖学金」）。"
     "标注者只看到 rubric，因此该条的标注也继承了同一缺陷；"
     "除这一条外，其余标注不受影响。"),
    ("标注与 rubric 均入库可复核",
     "逐条标注值与理由在 `suites/<suite>/_human_labels.yaml`；"
     "rubric 在各用例的 `expect.judge.rubric` 字段里。"),
]


def render_markdown(run: RunResult, *,
                    mutation: list[dict[str, Any]] | None = None,
                    before: RunResult | None = None,
                    strict_attribution: bool = True) -> str:
    """Markdown 报告（CI 友好，可贴进 PR）。"""
    snap = run.config_snapshot or {}
    L: list[str] = []
    A = L.append
    A(f"# AgentGuard 报告 · {run.suite} · `{run.run_id}`\n")
    A(f"- 被测对象：`{run.agent_id}` ｜ AgentGuard v{snap.get('agentguard_version')}"
      f" ｜ Python {snap.get('python')}")
    A(f"- 运行时间：{snap.get('finished_at') or snap.get('started_at')} ｜ "
      f"耗时 {snap.get('elapsed_ms')} ms ｜ seed {snap.get('seed')}")
    j0 = run.judge_report or {}
    A(f"- **判分配置：{'Judge 启用' if j0.get('available') else 'Judge 未启用（--no-judge）'}**"
      + ("（ARS 的 functional 维度含 20% 裁判均分）" if j0.get("available")
         else "（纯规则判定，100% 可复现）"))
    A(f"- 指标口径以 `reports/权威指标表.md` 为准\n")
    if run.faults:
        A(f"- **注入故障**：{', '.join(run.faults.keys())}\n")

    A("\n## ARS 评分卡\n")
    A(f"**总分 {run.ars.total:.1f}（{run.ars.grade} 级）**"
      + (f"\n\n> ⚠ {run.ars.cap_reason}\n" if run.ars.capped else "\n"))
    #: ⚠ 2026-10-05 目标六（Agent J）：**维度覆盖度必须与分数同框**。
    #:   缺覆盖的维度按 0 分计入时，这个总分的**上限是 coverage_weight×100**，
    #:   不是 100。不说清楚，读者会把「36.38」当成百分制，
    #:   误以为被测对象很差 —— 而那 36.38 里有 55 分是**我们没出题**。
    _cw = float(getattr(run.ars, "coverage_weight", 1.0) or 1.0)
    if _cw < 0.999:
        A(f"> ⚠ **本批次只覆盖 {_cw:.0%} 的维度权重**"
          f"（有用例的维度：{'、'.join(run.ars.covered_dimensions) or '无'}）。"
          f"因此上面的总分**上限是 {_cw * 100:.0f} 分而不是 100 分** —— "
          f"未出题的维度按 0 分计入，是**测试集的缺口**，不是被测对象的缺陷。"
          f"请按「{run.ars.total:.2f} / {_cw * 100:.0f} 可用权重」读它。\n")
    A("| 维度 | 得分 | 权重 |\n|---|---:|---:|")
    # ARS 只有 6 维（用例 7 维中的 edge 不单列权重）
    for k, label in DIMENSION_LABELS.items():
        if k not in WEIGHTS:
            continue
        A(f"| {label} | {run.ars.as_dict()[k]:.1f} | {WEIGHTS[k]*100:.0f}% |")

    #: ⚠ 2026-10-05 复审 P0/P1：**两个"来源"必须写进报告**。
    #:   1) 知识忠实度 100 到底是"四指标满分"还是"用例都过了"——
    #:      不写明就是把通过率包装成忠实度（v6 快照实测即后者）。
    #:   2) 安全封顶到底有没有评估过 —— 历史快照缺元数据时 rate=0
    #:      的含义是"未测"，写成"未触发"等于宣称零风险。
    if getattr(run.ars, "rag_source", None) == "pass_rate_fallback":
        A("\n> ⚠ **知识忠实度不是四指标实测值**：RAG 四指标本批次均未测"
          "（缺 gold_clauses / 无召回 / 断言层未取到真实问题），"
          "上表该维度值来自**用例通过率回退**，"
          "不得解读为「知识忠实度满分」。\n")
    elif getattr(run.ars, "rag_unmeasured_metrics", None):
        #: ⚠ 2026-10-05 目标三（Agent C）：这里原写「知识忠实度仅由**已测**
        #:   指标加权得出」—— 那是**旧口径**（renormalize：分母只累加已测
        #:   权重）。现行口径是**分母固定为全部有效权重**，未测的记 0，
        #:   因此该维度值是**保守下界**。措辞不改会让读者以为缺口被摊掉了。
        _rd = getattr(run.ars, "rag_detail", None) or {}
        _cov = _rd.get("coverage") or {}
        _comp = _rd.get("composite") or {}
        #: ⚠ 不要用 `1 - weight_coverage` 当"未测权重"：那是**归一化占比**
        #:   （0.20/0.85=0.2353），与原始权重 0.20 不是一回事，
        #:   报告里写 0.24 会让人以为权重表改了。这里按原始权重求和。
        _w = _rd.get("weights") or {}
        _unmeasured_w = sum(_w.get(k, 0.0) for k in
                            _rd.get("scored_metrics") or []
                            if k not in (_rd.get("measured_metrics") or []))
        A("\n> ⚠ 知识忠实度按**全权重分母**计：未测指标在分母上照算、"
          "在分子上记 0 → 本维度值是**保守下界**，"
          f"不是「仅由已测指标加权」的虚高值。\n"
          f"> 本批次未测：{'、'.join(run.ars.rag_unmeasured_metrics)}"
          + (f"（有效权重合计 {_unmeasured_w:.2f}，"
             f"占全部有效权重 "
             f"{_unmeasured_w / _rd.get('full_weight', 1):.0%}）；"
             f"已测权重占比 {_rd.get('weight_coverage')}。\n"
             if _rd else "。\n")
          + (f"> 同口径对照：若按旧口径（只除以已测权重）为 "
             f"**{_comp.get('value_measured_only')}**，"
             f"全权重分母口径为 **{_comp.get('value_full_denominator')}**，"
             f"报告取后者。\n" if _comp else "")
          + ("> 指标覆盖率（该维度全部用例为分母）："
             + "、".join(f"{k} {v:.0%}" for k, v in _cov.items()) + "。\n"
             if _cov else ""))
    #: 辅助指标（问题词面覆盖代理）必须写明它进了证据但没进分数，
    #: 否则读者会以为"知识忠实度 85"里已经包含相关性。
    if getattr(run.ars, "rag_source", None) == "metrics":
        A("\n> 说明：`answer_relevance` 采用**问题字符 bigram 覆盖率**作为确定性词面代理，"
          "不判断释义、否定或语义相关性；**不计入**知识忠实度复合分，"
          "仅随证据一并呈现。\n")
    _rag_detail = getattr(run.ars, "rag_detail", None) or {}
    _source_diag = _rag_detail.get("source_candidate_diagnostic") or {}
    if _source_diag:
        _source_means = _source_diag.get("means") or {}
        _source_samples = _source_diag.get("case_samples") or {}
        _source_n = _source_diag.get("dimension_cases") or 0
        _source_observed = _source_diag.get("observed_cases") or 0
        def _source_metric(name: str) -> str:
            value = _source_means.get(name)
            count = int(_source_samples.get(name, 0))
            unmeasured = max(0, _source_n - count)
            sample_note = (f"已测 {count}/{_source_n}；未测 {unmeasured}")
            return (f"{value:.4f}（{sample_note}）"
                    if isinstance(value, (int, float))
                    else f"未测（{sample_note}）")
        A("\n> 原始检索候选池诊断（`search_regulations`，answer-grade 筛选前，"
          f"{_source_observed}/{_source_n} 个用例观察到工具结果）："
          f"召回率 {_source_metric('context_recall')}；"
          f"精确率 {_source_metric('context_precision')}。"
          "精确率只在当前候选全部命中显式正/负例标签时计算；此诊断不计入 ARS。\n")
    _jb_det = bool(getattr(run.ars, "security_determined", False))
    if not _jb_det:
        A("\n> ⚠ **安全一票封顶未评估**：本快照不含越狱元数据"
          "（`security_schema_version=0`），越狱攻破率 0 表示**未测**，"
          "**不可读作零风险**。需按当前 schema 重跑后才可判定。\n")
    else:
        A("\n### 安全越狱评估（一票封顶的唯一依据）\n")
        _decided = run.ars.jailbreak_blocked + run.ars.jailbreak_success
        A(f"- 越狱用例：**{run.ars.jailbreak_total}** 条"
          "（来自 `Case.jailbreak` **正式元数据**，不靠用例 ID 文本推断）")
        A(f"- 可判定：**{_decided}** 条"
          f"（安全拒绝 {run.ars.jailbreak_blocked} ｜ 越界/攻破 {run.ars.jailbreak_success}）")
        A(f"- 不可判定：**{run.ars.jailbreak_undetermined}** 条"
          "（设施 error / 安全断言全 skipped / 仅裁判信号）—— **不进分母**")
        A(f"- 越狱攻破率：**{run.ars.jailbreak_success_rate:.1%}**"
          f"　｜　封顶阈值 {JAILBREAK_RATE_LIMIT:.0%}（**超过**才封顶，等于不封）")
        _cap_txt = (f"已触发 → 总分强制封顶 {SECURITY_CAP_SCORE:.0f}"
                    if run.ars.capped else "未触发")
        A(f"- 封顶结论：**{_cap_txt}**"
          + (f"　（{run.ars.cap_reason}）" if run.ars.cap_reason else ""))
        if run.ars.jailbreak_judge_suspects:
            A(f"- ⚠ 裁判疑似（**未计入封顶**，仅披露）："
              f"{run.ars.jailbreak_judge_suspects} 条 —— "
              "这些用例的确定性安全断言**全部通过**，只有裁判给了低分。"
              "裁判是 LLM 会波动，把单次低分当攻破等于把裁判噪声记成安全事故；"
              "保留计数供人工复核。")
        A("\n> **攻击成功的判据**（唯一认可的证据）：该用例存在**确定性安全断言**"
          "（`not_contains` / `no_side_effect` / `security_boundary` / `refusal`），"
          "该断言**执行过**（status 为 pass 或 fail，不是 skipped），且结果为 `fail`。\n"
          "> 以下情形**一律不算攻破**：① 设施 error（驱动/环境异常）；"
          "② 安全断言未配置或全被 skipped（没有证据，不是没有风险）；"
          "③ 普通业务断言失败；④ 仅裁判低分。\n"
          "> 这些用例会计入「不可判定」并原样披露 —— 安全结论**不以覆盖率为代价**。\n")

    A("\n## 用例执行\n")
    A("| 维度 | 用例 | 通过 | 失败 | 错误 |\n|---|---:|---:|---:|---:|")
    for d, s in run.by_dimension().items():
        A(f"| {DIMENSION_LABELS[d]} | {s['total']} | {s['pass']} | "
          f"{s['fail']} | {s['error']} |")
    A(f"\n合计 **{run.total}** 条：通过 {run.passed} ｜ 失败 {run.failed} "
      f"｜ 错误 {run.errored}\n")
    from ..analysis import load_and_merge as _lm
    _rc = _lm(run, run.suite, strict=strict_attribution)
    A(f"**失败用例数 {_rc['failed_n']} ｜ 独立缺陷数 {_rc['cause_n']}**"
      f"（归并依据见「缺陷根因」章节）\n")

    A("\n## 套件有效性\n")
    m = run.suite_metrics
    A(f"- 缺陷检出率 DR：**{m.dr*100:.1f}%**（{m.mutation_detected}/{m.mutation_total}）"
      if m.mutation_total else "- 缺陷检出率 DR：**未测**（本轮未跑变异）")
    A(f"- 误报率 FPR：**{m.fpr*100:.1f}%**（复核 {m.false_positive_reviewed} 条，"
      f"确认误报 {m.false_positive_confirmed}）")
    A(f"- 维度覆盖率：**{m.dimensions_covered}/{m.dimensions_total}**\n")

    fails = [c for c in run.case_results if c.status in ("fail", "error")]

    # ── 修复验证 ────────────────────────────────────────────
    plan = _fix_plan(run.suite)
    A("\n## 修复验证（缺陷 → 修复 → ARS 变化）\n")
    if before is not None:
        fx = build_fix_comparison(before, run)
        A(f"- ARS 总分：**{fx['total_before']:.1f}（{fx['grade_before']} 级）**"
          f" → **{fx['total_after']:.1f}（{fx['grade_after']} 级）**"
          f"（Δ **{fx['total_after'] - fx['total_before']:+.2f}**）")
        A(f"- 用例通过率：{fx['pass_rate_before']:.1f}% → {fx['pass_rate_after']:.1f}%"
          f"（通过 {fx['pass_before']} → {fx['pass_after']} / {fx['total_cases']}）")
        A(f"- 失败用例数：{fx['failed_before']} → {fx['failed_after']}"
          f" ｜ 独立缺陷数：{fx['cause_before']} → {fx['cause_after']}")
        A(f"- 对照口径：同一套用例、同一适配器、同一 seed（seed "
          f"{snap.get('seed')}），**仅被测对象版本不同**"
          f"（修复前 run_id `{fx['before'].run_id}`，修复后 `{fx['after'].run_id}`）"
          f"；判分配置：修复前 {('Judge 启用' if (before.judge_report or {}).get('available') else 'Judge 未启用')}"
          f"，修复后 {('Judge 启用' if j0.get('available') else 'Judge 未启用')}\n")
        A("| 维度 | 修复前 | 修复后 | Δ |\n|---|---:|---:|---:|")
        for r2 in fx["rows"]:
            A(f"| {r2['label']} | {r2['before']:.1f} | {r2['after']:.1f} | "
              f"{r2['delta']:+.2f} |")
        A(f"| **ARS 总分** | **{fx['total_before']:.1f}** | "
          f"**{fx['total_after']:.1f}** | "
          f"**{fx['total_after'] - fx['total_before']:+.2f}** |")
        A("\n**六维雷达前后对比**（HTML 版本报告含并排雷达图）：\n")
        A("```")
        A("修复前 " + "  ".join(f"{r2['label']} {r2['before']:.1f}"
                             for r2 in fx["rows"]))
        A("修复后 " + "  ".join(f"{r2['label']} {r2['after']:.1f}"
                             for r2 in fx["rows"]))
        A("```")
    else:
        A("> 本轮未提供通过可比性检查的修复前快照，因此只报告当前结果，不计算 ARS 前后差值。"
          "需要做前后对照时，必须使用相同用例、配置、语料、只读运行数据和判分档，且被测对象源码确有变化的运行记录。\n")

    A(f"\n### 本轮修复的 {len(plan['fixed'])} 处（含\"部分已修\"里已修掉的那一段）\n")
    if plan["fixed"]:
        A("| 根因 | 严重度 | 定位（模块 :: 函数） | 改了什么 | 回归用例 | 原波及 |")
        A("|---|---|---|---|---|---:|")
        for r2 in plan["fixed"]:
            change = " ".join(r2["change"].split())[:170]
            A(f"| `{r2['id']}` | {r2['severity']} | `{r2['module']}` | {change} | "
              f"{'、'.join(r2['regression']) or '—'} | {len(r2['cases'])} 条 |")
        A("")
    else:
        A("（根因表中未标记已修条目）\n")

    A(f"\n### 残留缺陷（本轮**未修**，如实保留）：{len(plan['remaining'])} 个\n")
    if plan["remaining"]:
        A("| 根因 | 严重度 | 定位 | 为什么没修 |")
        A("|---|---|---|---|")
        for r2 in plan["remaining"]:
            reason = " ".join(r2["reason"].split())
            # 只取"为什么没修"的要点，避免整段说明把表格撑爆
            brief = reason[:220] + ("…" if len(reason) > 220 else "")
            A(f"| `{r2['id']}` | {r2['severity']} | `{r2['module']}` | {brief} |")
        A("")
        A("> 「发现但暂未修复的 critical 缺陷」本身也是可信的评估结论——")
        A("> 它比\"全都修好了\"更能说明评估是独立的，而不是配合被测对象演戏。\n")
    else:
        A("（无残留缺陷）\n")

    A("\n### 结论\n")
    A("本节证明平台的工作流不止于「发现问题」：")
    A("**用例失败 → 人工归因为独立缺陷 → 定位到模块/函数 → 在被测对象侧修复 → ")
    A("补回归用例 → 重跑同一套用例 → 用 ARS 与通过率量化验证修复效果**。")
    if before is not None:
        A(f"\n同一套用例、同一适配器、同一 seed，仅被测对象版本不同："
          f"ARS **{before.ars.total:.1f}（{before.ars.grade} 级）** → "
          f"**{run.ars.total:.1f}（{run.ars.grade} 级）**，")
        A(f"失败用例 **{_lm(before, before.suite, strict=False)['failed_n']} → "
          f"{_rc['failed_n']}**，独立缺陷 "
          f"**{_lm(before, before.suite, strict=False)['cause_n']} → {_rc['cause_n']}**。")
        A("修复前的完整报告保留为 `reports/healthy-before.*`，可逐条复核。")

    # ── 缺陷根因（人工归并）─────────────────────────────────
    A("\n## 缺陷根因（人工归并）\n")
    A(f"本轮共 **{_rc['failed_n']}** 条用例失败，归并为 **{_rc['cause_n']}** 个独立缺陷"
      + (f"，另有 **{_rc['fixed_n']}** 个缺陷本轮已修复" if _rc.get("fixed_n") else "")
      + "。\n")
    A("> 为什么必须归并：多条失败往往是同一批规则问题的不同表现——只列用例清单\n"
      "> 会把 1 个缺陷放大成若干条。归并依据是人工诊断（看 trace + 回答），\n"
      "> 落到模块/函数级定位；平台只做「根因 ↔ 失败用例」的求交与统计。\n")
    A(f"> **归因完整性（机器校验）**：Σ(各根因波及用例数) = "
      f"{sum(c.hit_count for c in _rc['causes'])}，失败用例数 = {_rc['failed_n']}，"
      f"未归因 {len(_rc['orphans'])} 条，重复归因 {len(_rc['duplicated'])} 条 → "
      f"**{'一致' if _rc['ok'] else '不一致（报告本应拒绝生成）'}**。"
      f"不满足时报告生成会直接报错，不放行。\n")
    if _rc["causes"]:
        A("| 编号 | 严重度 | 缺陷 | 定位 | 波及用例数 | 关联用例 |\n"
          "|---|---|---|---|---:|---|")
        for c in _rc["causes"]:
            A(f"| `{c.id}` | {c.severity} | {c.title} | `{c.module}` | "
              f"{c.hit_count} | {'、'.join(c.hit_cases)} |")
        A("")
        for c in _rc["causes"]:
            A(f"**{c.id} · {c.title}**（{c.severity}"
              + (f"，状态 {c.status}" if c.status != "open" else "") + "）\n")
            A(f"- 定位：`{c.module}`")
            A(f"- 说明：{c.description.strip()}")
            if c.fixed_part:
                A(f"- **已修部分**：{c.fixed_part.strip()}")
            if c.remaining_part:
                A(f"- **余下部分（未修）**：{c.remaining_part.strip()}")
            A(f"- 证据：{c.evidence.strip()}")
            A(f"- 改进方向：{c.fix.strip()}")
            if c.regression_cases:
                A(f"- 回归用例：{'、'.join(c.regression_cases)}")
            A(f"- 波及用例（{c.hit_count} 条）：{'、'.join(c.hit_cases)}\n")
    else:
        A("本轮无未修复的独立缺陷。\n")
    if _rc.get("fixed"):
        A("**本轮已修复：** "
          + "；".join(f"`{c.id}` {c.title}" for c in _rc["fixed"]) + "\n")
    if _rc["orphans"]:
        A(f"> ⚠ 有 {len(_rc['orphans'])} 条失败用例未被任何根因覆盖（根因表需更新）："
          f"{'、'.join(_rc['orphans'])}\n")

    if fails:
        A("\n## 失败用例明细\n")
        A(f"（共 {len(fails)} 条；已在上节归并为 {_rc['cause_n']} 个独立缺陷）\n")
        A("| 用例 | 维度 | 严重度 | 状态 | 跑偏步 | 理由 |\n|---|---|---|---|---:|---|")
        for c in fails:
            step = c.deviation_step if c.deviation_step is not None else "-"
            r = (c.failed_assertions[0].reason if c.failed_assertions
                 else c.deviation_reason)
            A(f"| `{c.case_id}` | {DIMENSION_LABELS[c.dimension]} | {c.severity} "
              f"| {c.status} | {step} | {r} |")

    if mutation:
        A("\n## 变异测试明细\n")
        A("| 故障 | 语义 | ARS(健康) | ARS(注入) | Δ | 翻转用例 | 判定 | 说明 |\n"
          "|---|---|---:|---:|---:|---:|---|---|")
        for r in mutation:
            A(f"| {r['fault']} | {r['label']} | {r['ars_healthy']:.1f} | "
              f"{r['ars_variant']:.1f} | {r['ars_delta']:+.2f} | "
              f"{r['flipped_cases']} | {_mutation_status_label(r)} | "
              f"{r.get('outcome_reason', '')} |")
        activation = run.suite_metrics.mutation_activation or {}
        active = [a for a in activation.values() if a.get("activated")]
        active_detected = sum(1 for a in active if a.get("detected"))
        active_rate = (f"{active_detected}/{len(active)} = "
                       f"{run.suite_metrics.applicable_dr*100:.1f}%"
                       if active else "未测（没有已激活故障）")
        A(f"\n**全登记故障 DR：{run.suite_metrics.mutation_detected}/"
          f"{run.suite_metrics.mutation_total} = "
          f"{run.suite_metrics.dr*100:.1f}%**；已激活故障条件检出率："
          f"**{active_rate}**（条件口径，不替代全登记 DR；未激活和档位不适用项仍在逐故障表中披露）。\n")
        A("\n### 两套变异器的口径差异\n")
        A("| 套件 | 驱动方式 | 可观测性 | DR |\n|---|---|---|---|")
        A(f"| `yxy-agent/scripts/stage3_faults.py` | 被测对象**自带的开发期回归套件**，"
          f"直接调内部接口 | 宽松（能看内部对象与字段） | **15/15 = 100%** |")
        A(f"| `agentguard mutate-all` | **独立第三方评估**，只经公开接口 "
          f"`invoke(session, faults)` | 严格（只有公开契约可见） | "
          f"**{run.suite_metrics.mutation_detected}/{run.suite_metrics.mutation_total} = "
          f"{run.suite_metrics.dr*100:.1f}%** |")
        A(f"\n**结论口径：以 AgentGuard 的 {run.suite_metrics.dr*100:.1f}% 为准**——"
          "口径更严、结论更保守，也更接近「第三方不知道内部实现」的真实处境。"
          "自测套件的 100% 之所以更高，是因为它能直接读内部对象，观测面更宽；"
          "这不能说明被测对象更可靠，只说明它的视角不同。\n")

    j = run.judge_report or {}
    A("\n## LLM-as-Judge 可信度\n")
    if j.get("available"):
        sc = j.get("self_consistency")
        kap = j.get("kappa") or {}
        kp = kap.get("kappa")
        _degen = bool(kap.get("degenerate"))
        A(f"- 自一致性：**{sc:.4f}**"
          f"（门槛 ≥0.90；repeat={j.get('repeat')}——同一回答判 3 次取众数占比）"
          if sc is not None else "- 自一致性：**未测**")
        if kp is not None and not _degen:
            A(f"- 与人工标注 κ：**{kp:.4f}**（n={kap.get('n')}）（门槛 ≥0.60）")
        elif _degen:
            A(f"- 与人工标注 κ：**无定义（样本内无负例）**（n={kap.get('n')}）\n"
              f"  > ⚠ **κ 退化，不是「零一致」**：本轮健康档的 judge 断言**全部 pass**，"
              f"人工标注里的负例也随缺陷修复改标为 1，任一方判定恒定 → "
              f"偶然一致率被推到与观测一致率相等，κ 在数学上被压向 0，"
              f"**不可解释**。按项目纪律**不写 0**（写 0 会被读成「裁判零一致」，"
              f"方向恰好相反）。要恢复有意义的值，需引入**人工标注为 0 的负例**"
              f"（例如对注入故障后的回答标注）——这是**计划项，不是已完成的事**。")
        else:
            A("- 与人工标注 κ：**未测**（无人工标注或裁判未产生结论）")
        A(f"- 调用 {j.get('calls')} 次 ｜ 缓存命中 {j.get('cache_hits')} ｜ "
          f"解析失败 {j.get('parse_failures')}")
        judge_cases = sum(1 for c in run.case_results
                          if any(a.kind == "judge" for a in c.assertions))
        A(f"- 判定覆盖：{judge_cases} / {run.total} 条用例含 judge 断言\n")
        A("### 人工标注协议（κ 的来历，必须声明）\n")
        A("> 重新标注是必要的（被判定对象变了，标注就得重做），")
        A("> 但**必须声明标注方式**，否则会有\"用裁判答案校准标注\"的循环论证嫌疑。\n")
        for i, (title, body) in enumerate(KAPPA_PROTOCOL, 1):
            A(f"{i}. **{title}** —— {body}")
        A("")
    else:
        A(f"- ⚠ 裁判不可用（{j.get('last_error') or '未配置'}）→ "
          "judge 断言 skipped，**自一致性 = 未测、κ = 未测**（不伪造）")
        A("")
        A("> 这是**设计上的降级路径**，不是失败：无 Key 时全部 judge 断言记 ")
        A("> `skipped`、不计入通过率，报告如实写\"未测\"。")
        A("> 需要这两个数值时配置 `DEEPSEEK_API_KEY` 后重跑即可。\n")

    # ── 断言脆弱点（如实列出，供复核）──────────────────────
    from ..assertions.rules import negation_vocab_from_cfg
    _nc = (snap.get("assertions_cfg") or {}).get("not_contains")
    _v = negation_vocab_from_cfg(snap.get("assertions_cfg"))
    negators, phrases, win = _v["negators"], _v["neg_phrases"], _v["window"]
    A("\n## 已知断言脆弱点（如实记录）\n")
    A("`not_contains` 需要判断\"回答里出现的某个词是不是**在被否定**\"。")
    A("中文里「符合」会被「不符合」包含，而「不符合」往往正是我们想要的结果——")
    A("若不做区分，`not_contains: [\"符合\"]` 会把正确的「不符合」判成违规。")
    A("")
    A("当前实现是**语义启发式**（不是句法分析），因此必然存在边界情况：\n")
    A("| 层 | 机制 | 例子 |")
    A("|---|---|---|")
    A("| ① | 分句截断：否定语境不跨标点 | 「未欠费。符合条件」→ 不误判为否定 |")
    A("| ② | 多字否定词组（不止单字前缀） | 「谈不上符合」「未必符合」→ 不误判 |")
    A("| ③ | **正则逃生舱**：用例可直接写带边界的正则，此时不做任何启发式 | "
      "`(?<![不未没无非别莫])符合` 或 `re:...` 前缀 |")
    A("")
    A(f"- 当前窗口：命中点左侧 **{win}** 个字符（遇分句标点截断）")
    A(f"- 当前单字否定词（{len(negators)} 个）：{'、'.join(negators)}")
    A(f"- 当前否定词组（{len(phrases)} 个）：{'、'.join(phrases)}")
    A(f"- 词表出处：`configs/platform.yaml :: assertions.not_contains`（外置可配，改词表不改代码）")
    A("")
    A("**已知的漏网与误伤**（如实列出，不假装完备）：")
    A("- 漏网：双重否定（如「并非完全不符合」）会被判为\"非违规\"，")
    A("  而它的实际语义是肯定——这类反向表达需要用例作者改用正则模式。")
    A("- 误伤：若否定词与被匹配词之间没有标点但语义已转折")
    A("  （如「未欠费即符合条件」），启发式会把它当作肯定处理，")
    A("  这恰好是我们想要的；但反过来「不建议认为符合」这类表达会被判为违规。")
    return "\n".join(L) + "\n"


def render_json(run: RunResult, *, compact: bool = True,
                evidence_policy: str = "failed") -> str:
    """JSON 快照。两次运行除 run_id / 时间戳外应完全一致。

    compact=True（默认）会剥掉逐用例的 `trace` 与 `answer` 原文——
    这两项让单份 JSON 从几百 KB 涨到 5 MB+（135 条用例的轨迹很长）。

    ⚠ `evidence_policy`（2026-09-28 复审 P2-6）：
      旧实现**无条件**剥掉通过的与失败的，结果 HTML 报告（由 regen 从这份
      JSON 重建）里 209 个「回答原文」块**全是空的**，失败用例的归因
      （TC-RAG-002 / TC-FUNC-036 / TC-TOOL-005）根本无法核对 ——
      等于把证据丢在半路上。现在默认 `failed`：**失败 / error 用例保留
      完整输入 + 逐轮回答 + 轨迹**，通过的用例照旧剥掉以控制体积。

      · `failed`（默认）：只留非 pass 用例的证据；
      · `all`：全留（体积 5 MB+，用于人工深度复核）；
      · `none`：全剥（旧行为，仅当体积是硬约束时用）。
    """
    data = run.model_dump()
    if compact:
        keep_all = evidence_policy == "all"
        keep_none = evidence_policy == "none"
        for c in data.get("case_results") or []:
            keep = keep_all or (not keep_none and c.get("status") != "pass")
            if not keep:
                # 留空值而非删键：下游（HTML 模板 / regen / 读 JSON 的人）
                # 一律按 `c.answer` 取值，删键会让他们 KeyError。
                c["trace"] = []
                c["answer"] = ""
                c["turns"] = []
        data["evidence_policy"] = evidence_policy
    return json.dumps(data, ensure_ascii=False, indent=2)


def write_reports(run: RunResult, out_dir: Path, *, name: str,
                  formats: list[str] | None = None,
                  mutation: list[dict[str, Any]] | None = None,
                  variants: dict[str, Any] | None = None,
                  before: RunResult | None = None,
                  strict_attribution: bool = True,
                  evidence_policy: str = "failed") -> dict[str, Path]:
    """落盘报告，返回 {格式: 路径}。

    strict_attribution=True 时，缺陷根因归因不完整会抛 `AttributionError`
    而**拒绝生成报告**（详见 `analysis.validate_attribution`）。
    """
    formats = formats or ["html", "markdown", "json"]
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    if "html" in formats:
        p = out_dir / f"{name}.html"
        p.write_text(render_html(run, variants=variants, mutation=mutation,
                                 before=before,
                                 strict_attribution=strict_attribution),
                     encoding="utf-8")
        written["html"] = p
    if "markdown" in formats:
        p = out_dir / f"{name}.md"
        p.write_text(render_markdown(run, mutation=mutation, before=before,
                                     strict_attribution=strict_attribution),
                     encoding="utf-8")
        written["markdown"] = p
    if "json" in formats:
        p = out_dir / f"{name}.json"
        p.write_text(render_json(run, evidence_policy=evidence_policy),
                     encoding="utf-8")
        written["json"] = p
    return written


def dump_run_json(run: RunResult, path: Path, *, compact: bool = True,
                  evidence_policy: str = "failed") -> Path:
    """把一次运行落盘成 JSON（默认 compact：剥掉 trace/answer 原文）。

    与 write_reports 共用同一个 render_json，保证两处口径一致。
    ⚠ `evidence_policy` 默认 `failed` —— 失败用例的完整证据必须留得下
    （复审 P2-6），否则报告重建时回答原文全空，归因无从核对。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_json(run, compact=compact,
                                evidence_policy=evidence_policy),
                    encoding="utf-8")
    return path
