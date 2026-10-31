#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/run_holdout.py · 跑留出故障集 H01–H10（复审 目标六）

回答的问题
----------
"这套测试能不能抓住**我没想到的**故障？"

F01–F15 是开发期就摆在那里的注入预设，套件对它们**调优过**；DR 再高也只
证明"能抓住我已经想到的故障"。留出集换成一条**事后**的构造路径：把
**历史真实缺陷**机械回滚（运行时 monkeypatch，**不改被测对象源码**），
再用**未改动的**套件去打。

判定口径与主变异批次**完全一致**（`scoring/suite.py`）：
    检出 = ARS 下降 ≥ 阈值 **或** 至少一条用例从 pass 翻成非 pass
    归类 = detected / missed / blocked_by_guard / not_activated / mode_inapplicable
⚠ `dr` 的分母是**全部**留出故障，不因"有几个没激活"而缩小 ——
   缩小分母就是抬分（那正是 13/15 被改写成 13/13 的手法）。

⚠ 留出故障的期望信号写在 `holdout/faults.py` 里，但**不参与判定**。
   判定只看套件自己的断言结果；把期望当判据就等于"看完失败改判据"。

用法
----
    python tools/run_holdout.py --out runs/v8-holdout.json
    python tools/run_holdout.py --only H01 H03 --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

from agentguard.adapters import build_adapter                 # noqa: E402
from agentguard.cases import load_suite                       # noqa: E402
from agentguard.config import (adapter_cfg, load_platform)    # noqa: E402
from agentguard.holdout.faults import (                       # noqa: E402
    CATEGORIES, HOLDOUT_SPECS, install, patch_targets, spec_of)
from agentguard.runner import Runner                          # noqa: E402
from agentguard.scoring import compute_suite_metrics          # noqa: E402

SPEC_FILE = ROOT / "agentguard" / "holdout" / "faults.py"


def _fingerprint() -> str:
    """留出集实现的 sha256（清单 + 补丁代码一起算）。"""
    return hashlib.sha256(SPEC_FILE.read_bytes()).hexdigest()


def _categories_cover() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {c: [] for c in CATEGORIES}
    for s in HOLDOUT_SPECS:
        out.setdefault(s.category, []).append(s.hid)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/holdout.json")
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--agent", default="local")
    ap.add_argument("--only", nargs="*", default=None,
                    help="只跑这些留出故障（调试用；正式批次必须全跑）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    specs = [spec_of(h) for h in a.only] if a.only else list(HOLDOUT_SPECS)
    fp = _fingerprint()
    cov = _categories_cover()

    print("=" * 74)
    print(f"留出故障集 · {len(specs)} 个 · 实现 sha256 {fp[:16]}…")
    print(f"类别覆盖：{ {k: v for k, v in cov.items() if v} }")
    missing = [c for c, v in cov.items() if not v]
    if missing:
        print(f"⚠ 未覆盖类别：{missing}（规范要求六类全覆盖）")
    for s in specs:
        print(f"  {s.hid} [{s.category}] {s.title}")
        print(f"        挂载点 {s.target}｜回滚 {','.join(s.reverts)}")
    print("=" * 74)
    if a.dry_run:
        return 0

    platform = load_platform()
    agent_root = str((adapter_cfg(platform, a.agent) or {}).get("agent_root") or "")
    ad = build_adapter(a.agent, adapter_cfg(platform, a.agent))
    runner = Runner(ad, cfg={"seed": (platform.get("run") or {}).get("seed"),
                             "assertions": platform.get("assertions") or {},
                             "mutation": platform.get("mutation") or {}})
    cases = load_suite(a.suite)

    # 健康基线（**先**跑，且必须在任何补丁之外）
    healthy = runner.run_suite(cases, suite=a.suite)
    print(f"健康基线：{healthy.passed}/{healthy.total} 通过 · "
          f"ARS {healthy.ars.total:.2f}（{healthy.ars.grade}）")

    rows: list[dict[str, Any]] = []
    runs: dict[str, Any] = {}
    for s in specs:
        t0 = time.perf_counter()
        with install(s.hid, agent_root):
            variant = runner.run_suite(cases, suite=a.suite)
        runs[s.hid] = variant
        m = compute_suite_metrics(healthy, mutation_runs={s.hid: variant},
                                  ars_drop_threshold=float(
                                      (platform.get("mutation") or {})
                                      .get("ars_drop_threshold", 0.5)))
        act = m.mutation_activation[s.hid]
        km = m.kill_matrix[s.hid]
        row = {
            "holdout": s.hid,
            "category": s.category,
            "title": s.title,
            "target": s.target,
            "patched": patch_targets(s.hid, agent_root),
            "reverts": list(s.reverts),
            "expected_signal": s.expected_signal,
            "detected": bool(m.per_fault.get(s.hid)),
            "outcome": act.get("outcome"),
            "outcome_reason": act.get("outcome_reason"),
            "activated": act.get("activated"),
            "changed_cases": act.get("changed_cases"),
            "layers_changed": act.get("layers_changed"),
            "ars_delta": act.get("ars_delta"),
            "pass_healthy": healthy.passed,
            "pass_variant": variant.passed,
            "killers": km.get("killers"),
            "independent_killers": km.get("independent_killers"),
            "by_assertion": km.get("by_assertion"),
            "elapsed_s": round(time.perf_counter() - t0, 1),
        }
        rows.append(row)
        print(f"  {s.hid} {row['outcome']:<16} 检出={'是' if row['detected'] else '否'}"
              f"｜ARS Δ{row['ars_delta']:+.2f}｜独立防线 {row['independent_killers']}"
              f"｜{row['elapsed_s']}s")

    total = len(rows)
    detected = sum(1 for r in rows if r["detected"])
    activated = sum(1 for r in rows if r["activated"])
    by_cat: dict[str, dict[str, int]] = {}
    for r in rows:
        d = by_cat.setdefault(r["category"], {"total": 0, "detected": 0})
        d["total"] += 1
        d["detected"] += 1 if r["detected"] else 0

    out = {
        "tool": "run_holdout",
        "suite": a.suite,
        "holdout_impl_sha256": fp,
        "healthy_baseline": {
            "passed": healthy.passed, "total": healthy.total,
            "ars": healthy.ars.total, "grade": healthy.ars.grade,
        },
        "category_cover": cov,
        "rows": rows,
        "totals": {
            "total": total, "detected": detected,
            #: ⚠ 分母是**全部**留出故障；未激活的照样留在分母里。
            "holdout_dr": round(detected / total, 4) if total else 0.0,
            "activated": activated,
            "activation_rate": round(activated / total, 4) if total else 0.0,
            "by_category": by_cat,
        },
        "verdict": _verdict(detected, total, activated),
    }
    p = ROOT / a.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + "=" * 74)
    print(f"留出故障 DR = {detected}/{total} = "
          f"{out['totals']['holdout_dr']:.1%}　（分母含未激活项，不缩小）")
    print(f"激活率 = {activated}/{total} = {out['totals']['activation_rate']:.1%}")
    print(f"结论：{out['verdict']}")
    print(f"产物：{p}")
    return 0


def _verdict(detected: int, total: int, activated: int) -> str:
    if total == 0:
        return "未测：没有留出故障"
    if detected == total:
        return (f"{total}/{total} 全部被检出 —— 套件对**未参与开发**的故障同样有效")
    if activated == 0:
        return ("未证实：留出故障**一个都没激活** —— 判据层已跑，但注入机制"
                "没生效，不能据此说套件有效或无效")
    return (f"{detected}/{total} 被检出。未检出的部分分两类登记："
            "① `blocked_by_guard` = 被测对象防护有效（是好事，不是漏检）；"
            "② `missed` = 套件真漏检（要补断言）。"
            "详见 rows[].outcome。")


if __name__ == "__main__":
    raise SystemExit(main())
