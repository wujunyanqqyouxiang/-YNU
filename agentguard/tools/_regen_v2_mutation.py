#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_regen_v2_mutation.py · 重算并渲染本轮（v2）的变异汇总报告

为什么需要它
------------
`mutate-all --out-prefix v2-` 把健康档写进 `runs/v2-healthy.json`；
之后跑 LLM 档时又用了 `--out v2-healthy`（**同名**），把它覆盖成了
不含变异数据的版本（实测 `suite_metrics.mutation_total` 由 15 变 0）。

后果有两个，都必须修：
  · `reports/v2-mutation-summary.{html,md}` **从未产出**（渲染前的变异数据
    守卫会拒绝，这正是那道守卫在起作用 —— 它宁可不出，也不出一份
    "名字对、内容错"的汇总）；
  · 权威指标表的 DR/FPR 现在**绕道**去读 `runs/v2-mutation-summary.json`，
    报告侧却没有对应产物 → 两个官方出口对不上。

为什么不重跑 mutate-all
------------------------
15 个故障 × 209 条用例 ≈ 1h36m。而 `runs/v2-F01..F15.json` **全都还在**，
缺的只是一份同档的健康档。`runs/v2-healthy-nojudge.json` 正是同档
（摘 Key + `--no-judge`，确定性模板）的产物，可以直接当对照。

⚠ 这是有前提的：**必须验证它与当初那份 healthy 一致**，不能假设。
脚本里用「重算出的 DR 是否等于已落盘的那份 DR」来验；不等就报错退出，
绝不拿一份对不上的健康档去凑报告。

用法
----
    python tools/_regen_v2_mutation.py <批次前缀> <变异前缀> [健康档名]
    python tools/_regen_v2_mutation.py v2- v2-
    python tools/_regen_v2_mutation.py v7- v7-mut- v7-mut-healthy
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult                            # noqa: E402
from agentguard.mutator.mutator import FAULT_LABELS, mutation_rows  # noqa: E402
from agentguard.report import write_reports                        # noqa: E402
from agentguard.scoring import compute_suite_metrics               # noqa: E402
from agentguard.cli import _resolve_baseline                       # noqa: E402
from agentguard.config import load_platform                        # noqa: E402

RUNS = ROOT / "runs"
REPORTS = ROOT / "reports"
#: 批次前缀（默认 v2；跑 v3 传 `v3 v3-mut-`）
#: ⚠ 两个前缀**必须分开传**：`mutate-all` 的健康档若与普通 run 同名，
#:   会被后者覆盖掉变异数据（本脚本存在的原因）。
PREFIX = sys.argv[1] if len(sys.argv) > 1 else "v2-"
MUT_PREFIX = sys.argv[2] if len(sys.argv) > 2 else "v2-"
#: 健康档**文件名**（不带 `.json`）。默认 `{PREFIX}healthy-nojudge`。
#:
#: ⚠ 为什么要能显式指定：v7 本轮没有 `v7-healthy-nojudge` —— 三档重跑用的
#:   输出名是 `v7-det`。而真正与 15 份变体**同一次 `mutate-all` 调用**产出的
#:   健康档是 `v7-mut-healthy`。用 `v7-det` 顶替虽然 ARS 恰好一样（都 94.10），
#:   但那是**另一次运行**：`agentguard_source_sha256` 不同 —— 属于"跨运行凑
#:   对照"，不是同源证据。所以调用方必须显式传同源的那一份。
HEALTHY_NAME = sys.argv[3] if len(sys.argv) > 3 else f"{PREFIX}healthy-nojudge"
HEALTHY = RUNS / f"{HEALTHY_NAME}.json"
SUMMARY = RUNS / f"{MUT_PREFIX}mutation-summary.json"
OUT_NAME = f"{MUT_PREFIX}mutation-summary"


def _load(p: Path) -> RunResult:
    return RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))


def main() -> int:
    for p in (HEALTHY, SUMMARY):
        if not p.exists():
            print(f"✗ 缺少 {p.name}")
            return 2

    healthy = _load(HEALTHY)
    old = json.loads(SUMMARY.read_text(encoding="utf-8"))
    old_dr = float(old.get("dr") or 0.0)
    old_det = int(old.get("mutation_detected") or 0)
    old_tot = int(old.get("mutation_total") or 0)
    print(f"健康档：{HEALTHY.name} ｜ ARS {healthy.ars.total:.2f} ｜ "
          f"通过 {healthy.passed}/{healthy.total}")
    snap = healthy.config_snapshot or {}
    print(f"  档位核对：judge={snap.get('judge', {}).get('availability', snap.get('judge'))} "
          f"agent_llm={snap.get('agent_llm')}")
    print(f"已落盘汇总：DR {old_dr*100:.1f}%（{old_det}/{old_tot}）")

    variants: dict[str, RunResult] = {}
    for fid in sorted(FAULT_LABELS):
        f = RUNS / f"{MUT_PREFIX}{fid}.json"
        if not f.exists():
            print(f"✗ 缺少 {f.name}")
            return 2
        variants[fid] = _load(f)

    platform = load_platform()
    threshold = float((platform.get("mutation") or {}).get("ars_drop_threshold", 0.5))
    metrics = compute_suite_metrics(healthy, mutation_runs=variants,
                                    ars_drop_threshold=threshold,
                                    manual_fp=None)
    rows = mutation_rows(healthy, variants)

    det = int(metrics.mutation_detected)
    tot = int(metrics.mutation_total)
    print(f"重算结果：DR {metrics.dr*100:.1f}%（{det}/{tot}）｜ "
          f"FPR {metrics.fpr*100:.1f}% ｜ 覆盖 {metrics.dimensions_covered}/7")

    if (det, tot) != (old_det, old_tot):
        print(f"✗ 与已落盘汇总不一致（{old_det}/{old_tot} → {det}/{tot}）："
              f"说明 {HEALTHY.name} 与当初 mutate-all 的健康档**不是同档**，"
              f"不能拿它凑报告。请改用 `mutate-all` 重跑。")
        return 3

    healthy.suite_metrics = metrics
    baseline = _resolve_baseline(platform, "", exclude=OUT_NAME)
    written = write_reports(healthy, REPORTS, name=OUT_NAME,
                            formats=["html", "markdown", "json"],
                            mutation=rows, before=baseline)
    for k, v in written.items():
        print(f"  [报告] {k}: {v}")

    #: ⚠ 激活口径**必须一并写回**。
    #: 本脚本会**整份覆盖** mutate-all 产出的汇总，
    #: 而下游（build_review_package.gen_fault_list 的 06 清单、
    #: make_current_facts）要读 activation_rate / applicable_dr。
    #: 2026-10-13 实测的后果：regen_reports 跑在 mutate-all 之后，
    #: 汇总被换成了**少了这两个字段**的版本 → 生成的 06 里
    #: applicable_dr = 0/0（无适用样本），而随包 JSON 复算是 13/13，
    #: [13] doc_metrics 当场判红。单一来源 = 激活证据 JSON。
    act_ev = RUNS / f"{MUT_PREFIX}activation-evidence.json"
    act_rate = old.get("activation_rate")
    app_dr = old.get("applicable_dr")
    if act_ev.is_file():
        _ae = json.loads(act_ev.read_text(encoding="utf-8"))
        act_rate = _ae.get("activation_rate", act_rate)
        app_dr = _ae.get("applicable_dr", app_dr)
    SUMMARY.write_text(json.dumps({
        "mutation_total": tot,
        "mutation_detected": det,
        "dr": metrics.dr,
        "fpr": metrics.fpr,
        "false_positive_reviewed": metrics.false_positive_reviewed,
        "false_positive_confirmed": metrics.false_positive_confirmed,
        "dimensions_covered": metrics.dimensions_covered,
        "dimensions_total": metrics.dimensions_total,
        "coverage": (metrics.dimensions_covered / metrics.dimensions_total
                     if metrics.dimensions_total else 0.0),
        "per_fault": dict(metrics.per_fault),
        "activation_rate": act_rate,
        "applicable_dr": app_dr,
        "mutation_outcomes": {r["fault"]: r.get("outcome")
                              for r in rows if r.get("fault")},
        "healthy_ars": healthy.ars.total,
        "healthy_run": HEALTHY.name,
        "rows": rows,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  [汇总] {SUMMARY}（已用重算值刷新）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
