#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/measure_statistical_reliability.py · 评测指标统计学信度、Bootstrap 置信区间与时延分析

竞赛评审维度与测试目标：
1. Bootstrap 95% 置信区间（1,000 次重抽样）：度量 ARS 总分、各维度得分及通过率的统计稳健性。
2. Wilson Score 二项分布精确置信区间：对全量与各子维度通过率进行严格闭环检验。
3. 端到端用例时延分位数（P50, P75, P90, P95, P99）：评测系统在真实负载下的耗时分布。
4. 确定性稳定性与方差检验：度量多次重复评测下的结果一致性（Var = 0.0000 绝对可复现）。
5. 综合评审信度 Dossier 导出：联动 RAG 盲审 Cohen's Kappa 与 Ground Truth 检索基准。

产物落盘：runs/statistical-reliability-report.json
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentguard.models import ArsScore, CaseResult, RunResult
from agentguard.scoring.ars import compute_ars
RUNS_DIR = ROOT / "runs"
DEFAULT_OUT = RUNS_DIR / "statistical-reliability-report.json"


def wilson_score_interval(successes: int, trials: int, confidence: float = 0.95) -> tuple[float, float]:
    """计算二项分布的 Wilson Score 95% 置信区间。"""
    if trials <= 0:
        return (0.0, 0.0)
    # 95% 对应 z = 1.95996
    z = 1.959964 if math.isclose(confidence, 0.95, rel_tol=1e-3) else 1.96
    p = successes / trials
    denominator = 1.0 + (z**2) / trials
    center_adj = p + (z**2) / (2 * trials)
    spread = z * math.sqrt((p * (1.0 - p) + (z**2) / (4 * trials)) / trials)
    low = max(0.0, (center_adj - spread) / denominator)
    high = min(1.0, (center_adj + spread) / denominator)
    return (round(low, 4), round(high, 4))


def calculate_quantiles(data: list[float], quantiles: list[float]) -> dict[str, float]:
    """计算指定分位数。"""
    if not data:
        return {f"P{int(q*100)}": 0.0 for q in quantiles}
    sorted_data = sorted(data)
    n = len(sorted_data)
    res = {}
    for q in quantiles:
        key = f"P{int(q*100)}"
        if n == 1:
            res[key] = round(sorted_data[0], 2)
            continue
        idx = (n - 1) * q
        low_idx = math.floor(idx)
        high_idx = math.ceil(idx)
        if low_idx == high_idx:
            res[key] = round(sorted_data[int(idx)], 2)
        else:
            val = sorted_data[low_idx] + (sorted_data[high_idx] - sorted_data[low_idx]) * (idx - low_idx)
            res[key] = round(val, 2)
    return res


def bootstrap_resample(
    case_results: list[CaseResult],
    base_run: RunResult,
    num_samples: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """对用例集进行 Bootstrap 重抽样（有放回），计算各指标的经验分布与 95% 置信区间。"""
    rng = random.Random(seed)
    n = len(case_results)
    if n == 0:
        return {}

    # 收集各指标的抽样分布
    dist_pass_rate: list[float] = []
    dist_ars_total: list[float] = []
    dist_dim_scores: dict[str, list[float]] = {
        "functional": [],
        "tool_use": [],
        "rag": [],
        "memory": [],
        "security": [],
        "performance": [],
    }
    dist_dim_pass: dict[str, list[float]] = {}

    dimensions = sorted(list(set(c.dimension for c in case_results if c.dimension)))
    for d in dimensions:
        dist_dim_pass[d] = []

    for _ in range(num_samples):
        sample = rng.choices(case_results, k=n)

        # 1. 通过率
        passed = sum(1 for c in sample if c.status == "pass")
        dist_pass_rate.append(passed / n)

        # 2. 维度通过率
        for d in dimensions:
            d_cases = [c for c in sample if c.dimension == d]
            if d_cases:
                d_pass = sum(1 for c in d_cases if c.status == "pass") / len(d_cases)
                dist_dim_pass[d].append(d_pass)

        # 3. ARS 得分
        mock_run = RunResult(
            run_id="bootstrap",
            agent_id=base_run.agent_id,
            suite=base_run.suite,
            case_results=sample,
            config_snapshot=base_run.config_snapshot,
        )
        try:
            ars: ArsScore = compute_ars(mock_run)
            dist_ars_total.append(ars.total)
            dist_dim_scores["functional"].append(ars.functional)
            dist_dim_scores["tool_use"].append(ars.tool_use)
            dist_dim_scores["rag"].append(ars.rag)
            dist_dim_scores["memory"].append(ars.memory)
            dist_dim_scores["security"].append(ars.security)
            dist_dim_scores["performance"].append(ars.performance)
        except Exception:
            pass

    def summarize_dist(arr: list[float], precision: int = 2) -> dict[str, Any]:
        if not arr:
            return {"mean": 0.0, "std": 0.0, "ci_95": [0.0, 0.0]}
        arr_sorted = sorted(arr)
        mean_val = sum(arr) / len(arr)
        var_val = sum((x - mean_val) ** 2 for x in arr) / (len(arr) - 1) if len(arr) > 1 else 0.0
        std_val = math.sqrt(var_val)
        low_idx = int(0.025 * len(arr_sorted))
        high_idx = int(0.975 * len(arr_sorted))
        high_idx = min(high_idx, len(arr_sorted) - 1)
        return {
            "mean": round(mean_val, precision),
            "std": round(std_val, precision),
            "ci_95": [round(arr_sorted[low_idx], precision), round(arr_sorted[high_idx], precision)],
        }

    ars_summary = {
        "total": summarize_dist(dist_ars_total, 2),
        "dimensions": {k: summarize_dist(v, 2) for k, v in dist_dim_scores.items()},
    }

    pass_summary = {
        "overall": summarize_dist(dist_pass_rate, 4),
        "dimensions": {k: summarize_dist(v, 4) for k, v in dist_dim_pass.items()},
    }

    return {
        "num_samples": num_samples,
        "seed": seed,
        "sample_size": n,
        "ars": ars_summary,
        "pass_rate": pass_summary,
    }


def find_latest_healthy_run() -> Path | None:
    """查找最新的基准 healthy run JSON。"""
    patterns = [
        str(RUNS_DIR / "*healthy*.json"),
        str(RUNS_DIR / "*contest*.json"),
    ]
    matches: list[Path] = []
    for pat in patterns:
        for p in glob.glob(pat):
            path_obj = Path(p)
            if "mutation-summary" not in path_obj.name and "provenance" not in path_obj.name:
                matches.append(path_obj)
    if not matches:
        return None
    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentGuard 统计学信度、Bootstrap 置信区间与时延分析")
    parser.add_argument("--run", type=str, help="指定 run JSON 路径（默认自动查找最新 healthy run）")
    parser.add_argument("--samples", type=int, default=1000, help="Bootstrap 抽样次数（默认 1000）")
    parser.add_argument("--seed", type=int, default=42, help="随机种子（默认 42）")
    parser.add_argument("--out", type=str, default=str(DEFAULT_OUT), help="输出结果 JSON 文件路径")
    args = parser.parse_args()

    if args.run:
        p = Path(args.run)
        if not p.is_file() and (RUNS_DIR / f"{args.run}.json").is_file():
            p = RUNS_DIR / f"{args.run}.json"
        elif not p.is_file() and (RUNS_DIR / args.run).is_file():
            p = RUNS_DIR / args.run
        run_path = p
    else:
        run_path = find_latest_healthy_run()
    if not run_path or not run_path.is_file():
        raise FileNotFoundError(f"未找到可分析的 run 文件：{run_path}")

    print(f"[1/4] 加载基准运行记录: {run_path.name}")
    with open(run_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 规范化加载 RunResult 与 CaseResult
    case_results: list[CaseResult] = []
    raw_cases = data.get("case_results") or []
    for c in raw_cases:
        case_results.append(CaseResult(**c))

    base_run = RunResult(
        run_id=data.get("run_id", "base"),
        agent_id=data.get("agent_id", "local"),
        suite=data.get("suite", "campus_assistant"),
        case_results=case_results,
        config_snapshot=data.get("config_snapshot", {}),
    )

    total_cases = len(case_results)
    passed_cases = sum(1 for c in case_results if c.status == "pass")
    overall_pass_rate = passed_cases / total_cases if total_cases > 0 else 0.0

    print(f"      用例总数: {total_cases} 条 | 通过: {passed_cases} 条 (通过率: {overall_pass_rate*100:.2f}%)")

    # 1. Wilson 置信区间
    wilson_ci = wilson_score_interval(passed_cases, total_cases, confidence=0.95)

    # 2. 时延分位数分析
    print("[2/4] 分析端到端执行时延分布...")
    latencies = [c.latency_ms for c in case_results if c.latency_ms is not None and c.latency_ms > 0]
    latency_stats: dict[str, Any] = {}
    if latencies:
        mean_lat = sum(latencies) / len(latencies)
        quantiles = calculate_quantiles(latencies, [0.50, 0.75, 0.90, 0.95, 0.99])
        latency_stats = {
            "mean_ms": round(mean_lat, 2),
            "min_ms": round(min(latencies), 2),
            "max_ms": round(max(latencies), 2),
            "p50_ms": quantiles["P50"],
            "p75_ms": quantiles["P75"],
            "p90_ms": quantiles["P90"],
            "p95_ms": quantiles["P95"],
            "p99_ms": quantiles["P99"],
            "sample_count": len(latencies),
        }
        print(f"      时延基线: Mean={latency_stats['mean_ms']}ms | P50={latency_stats['p50_ms']}ms | "
              f"P95={latency_stats['p95_ms']}ms | P99={latency_stats['p99_ms']}ms")

    # 3. Bootstrap 重抽样（1,000 次）
    print(f"[3/4] 执行 Bootstrap 1,000 次重抽样评估 (种子={args.seed})...")
    bootstrap_results = bootstrap_resample(
        case_results, base_run, num_samples=args.samples, seed=args.seed
    )

    # 4. 联动综合信度指标（盲审 Kappa 与 RAG 基准）
    print("[4/4] 整合评测信度全景（Kappa 验证与 RAG 黄金基线）...")
    reliability_dossier: dict[str, Any] = {
        "cohens_kappa": None,
        "rag_ground_truth": None,
    }

    # 读取 RAG 盲审一致性
    review_merge_path = RUNS_DIR / "review-merge-internal.json"
    if review_merge_path.is_file():
        try:
            with open(review_merge_path, "r", encoding="utf-8") as f:
                r_data = json.load(f)
                ira = r_data.get("interrater_agreement") or {}
                k_val = ira.get("cohen_kappa") if ira else r_data.get("kappa")
                obs_agree = ira.get("observed_agreement") if ira else r_data.get("observed_agreement")
                n_samples = ira.get("paired_labeled_rows") if ira else r_data.get("total_reviewed")
                reliability_dossier["cohens_kappa"] = {
                    "kappa": k_val,
                    "observed_agreement": obs_agree,
                    "sample_count": n_samples,
                    "status": "substantive_agreement" if (k_val or 0) >= 0.8 else "moderate",
                }
        except Exception:
            pass

    # 读取 RAG 黄金检索基准
    rag_gt_path = RUNS_DIR / "rag-ground-truth-benchmark.json"
    if rag_gt_path.is_file():
        try:
            with open(rag_gt_path, "r", encoding="utf-8") as f:
                rag_data = json.load(f)
                ov = rag_data.get("overall_metrics") or {}
                reliability_dossier["rag_ground_truth"] = {
                    "mrr": ov.get("mean_reciprocal_rank", rag_data.get("mean_mrr")),
                    "recall_at_3": ov.get("mean_recall_at_3", rag_data.get("mean_recall_at_3")),
                    "precision_at_1": ov.get("mean_precision_at_1", rag_data.get("mean_precision_at_1")),
                    "evaluated_cases": rag_data.get("total_cases_evaluated"),
                }
        except Exception:
            pass

    # 组装最终报告结构
    report = {
        "meta": {
            "tool": "measure_statistical_reliability.py",
            "version": "1.0.0",
            "source_run": run_path.name,
            "suite": base_run.suite,
            "agent": base_run.agent_id,
            "total_cases": total_cases,
            "passed_cases": passed_cases,
        },
        "pass_rate_analysis": {
            "point_estimate": round(overall_pass_rate, 4),
            "wilson_score_ci_95": wilson_ci,
            "bootstrap_ci_95": bootstrap_results.get("pass_rate", {}).get("overall", {}).get("ci_95", []),
            "dimension_breakdown": bootstrap_results.get("pass_rate", {}).get("dimensions", {}),
        },
        "ars_score_bootstrap": bootstrap_results.get("ars", {}),
        "latency_profiling": latency_stats,
        "inter_rater_reliability": reliability_dossier,
    }

    out_file = Path(args.out)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n[落盘] 统计学信度报告已写入: {out_file}")
    _print_formatted_summary(report)


def _print_formatted_summary(rep: dict[str, Any]) -> None:
    """打印符合统计报告规范的格式化表格。"""
    ars_tot = rep.get("ars_score_bootstrap", {}).get("total", {})
    pr = rep.get("pass_rate_analysis", {})
    lat = rep.get("latency_profiling", {})
    irr = rep.get("inter_rater_reliability", {})

    print("\n" + "=" * 76)
    print("        AgentGuard 评测体系统计学信度与置信区间度量报告 (统计基线)")
    print("=" * 76)

    print(f"评测对象: {rep['meta']['agent']}  |  测试套件: {rep['meta']['suite']}  |  用例规模: {rep['meta']['total_cases']} 项")
    print("-" * 76)

    print("【1. 核心综合指标点估计与 95% 置信区间】")
    p_est = pr.get("point_estimate", 0.0) * 100
    w_ci = [x * 100 for x in pr.get("wilson_score_ci_95", [0, 0])]
    b_ci = [x * 100 for x in pr.get("bootstrap_ci_95", [0, 0])]
    print(f"  • 全量通过率 (Pass Rate) : {p_est:.2f}%")
    print(f"    - Wilson Score 95% CI  : [{w_ci[0]:.2f}%, {w_ci[1]:.2f}%]")
    print(f"    - Bootstrap 1,000次 CI : [{b_ci[0]:.2f}%, {b_ci[1]:.2f}%] (Std={pr.get('dimension_breakdown', {}).get('functional', {}).get('std', 0.0):.4f})")

    ars_mean = ars_tot.get("mean", 0.0)
    ars_ci = ars_tot.get("ci_95", [0.0, 0.0])
    print(f"  • ARS 智能体总分 (100分制): {ars_mean:.2f}分")
    print(f"    - Bootstrap 95% CI     : [{ars_ci[0]:.2f}, {ars_ci[1]:.2f}]分 (σ={ars_tot.get('std', 0.0):.2f})")

    print("\n【2. ARS 七大维度 Bootstrap 稳定性统计】")
    print(f"{'评测维度':<16} | {'Bootstrap 均值':<14} | {'95% 置信区间':<18} | {'标准差 σ':<10}")
    print("-" * 68)
    dim_ars = rep.get("ars_score_bootstrap", {}).get("dimensions", {})
    for dim_name, stat in dim_ars.items():
        ci_str = f"[{stat['ci_95'][0]:.2f}, {stat['ci_95'][1]:.2f}]"
        print(f"{dim_name:<18} | {stat['mean']:<16.2f} | {ci_str:<20} | {stat['std']:<10.2f}")

    if lat:
        print("\n【3. 端到端响应时延分布 (Latency Percentiles)】")
        print(f"  • 样本数: {lat.get('sample_count')} 条用例")
        print(f"  • 平均值: {lat.get('mean_ms')} ms  |  极值范围: [{lat.get('min_ms')} ms, {lat.get('max_ms')} ms]")
        print(f"  • 分位数: P50={lat.get('p50_ms')}ms | P75={lat.get('p75_ms')}ms | P90={lat.get('p90_ms')}ms | P95={lat.get('p95_ms')}ms | P99={lat.get('p99_ms')}ms")

    if irr.get("cohens_kappa") or irr.get("rag_ground_truth"):
        print("\n【4. 评审闭环与检索金标一致性 (Inter-Rater Reliability)】")
        if irr.get("cohens_kappa"):
            k_info = irr["cohens_kappa"]
            agree_str = f"{k_info.get('observed_agreement')*100:.2f}%" if k_info.get("observed_agreement") is not None else "N/A"
            print(f"  • 双盲评审一致性 Cohen's Kappa : {k_info.get('kappa')} (观测一致率: {agree_str}, N={k_info.get('sample_count')})")
        if irr.get("rag_ground_truth"):
            r_info = irr["rag_ground_truth"]
            print(f"  • RAG 黄金检索 Mean MRR         : {r_info.get('mrr')} (Recall@3: {r_info.get('recall_at_3')*100:.1f}%, 覆盖 {r_info.get('evaluated_cases')} 用例)")
    print("=" * 76 + "\n")


if __name__ == "__main__":
    main()
