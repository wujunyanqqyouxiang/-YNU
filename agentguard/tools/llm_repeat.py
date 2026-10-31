#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/llm_repeat.py · LLM 档重复采样（复审 目标一）

为什么必须重复采样
------------------
一个 LLM 档的 ARS 数字（比如 96.36）是**一次运行**的观测值。里面混着：

    · 被测对象自身的跨轮生成波动
    · 裁判的跨轮判定波动
    · 真实质量

单次数字既不能当"稳定值"，也不能当"波动范围"。规范要求重复 **≥10** 次，
并给出 mean / std / P5 / P95 / 置信区间。

⚠ 与 `check_reproducible.py` 的分工
    · 那个脚本回答"**确定性档**两次跑是否逐用例一致"（可复现性）；
    · 本脚本回答"**LLM 档**的分布长什么样"（稳定性）。
  两者不可互相替代：确定性档可复现 **不蕴含** LLM 档稳定。

⚠ 口径纪律
    · 每次跑的是**同一份冻结套件**与同一份语料，只让 LLM 变；
    · 逐用例记录翻转（哪几条在跑之间来回变），这是"哪些断言不可靠"的
      直接证据，比 std 更有行动指向；
    · 分布用**分位数**而不是"±3σ"：跑次数少时正态近似不可信；
    · 中途每跑完一次就落盘 —— 实测一次全量约 6 分钟，10 次约 1 小时，
      中崩了不能全丢。

用法
----
    python tools/llm_repeat.py --repeat 10 --out runs/v8-llm-repeat.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from collections import Counter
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
from agentguard.config import (adapter_cfg, load_judge_cfg,   # noqa: E402
                               load_platform)
from agentguard.judge import Judge                            # noqa: E402
from agentguard.runner import Runner                          # noqa: E402


def pct(xs: list[float], q: float) -> float:
    """线性插值分位数（样本少时比 nearest-rank 稳）。"""
    if not xs:
        return float("nan")
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (pos - lo)


def ci95(xs: list[float]) -> tuple[float, float]:
    """均值的 95% 置信区间（正态近似；n≥10 时才打印）。"""
    n = len(xs)
    if n < 2:
        return (float("nan"), float("nan"))
    m = statistics.fmean(xs)
    se = statistics.stdev(xs) / math.sqrt(n)
    return (m - 1.96 * se, m + 1.96 * se)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument("--out", default="runs/llm-repeat.json")
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--agent", default="local")
    ap.add_argument("--no-judge", action="store_true",
                    help="关掉裁判（测的是**被测对象**自身的波动）")
    a = ap.parse_args()

    platform = load_platform()
    ad = build_adapter(a.agent, adapter_cfg(platform, a.agent))
    judge = None if a.no_judge else Judge(load_judge_cfg())
    runner = Runner(ad, cfg={"seed": (platform.get("run") or {}).get("seed"),
                             "assertions": platform.get("assertions") or {}},
                    judge=judge)
    cases = load_suite(a.suite)

    out_p = ROOT / a.out
    out_p.parent.mkdir(parents=True, exist_ok=True)
    runs: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    #: ⚠ 2026-10-05 实测教训（这正是本脚本第一版缺的东西）：
    #:   连跑 10 次全量套件时，第 4 轮起 **15 条用例从 pass 变 error**，
    #:   ARS 从 93.1 掉到 87.7 并稳住 —— 根因是 **API 账户余额耗尽**
    #:   （`HTTP 402 Insufficient Balance`），不是被测对象波动。
    #:
    #:   第一版把那些 `error` 轮次**照样算进 mean/sd/P5/P95**，
    #:   于是得出"sd 2.613、极差 5.59"这种**被污染**的分布 ——
    #:   而 `meets_spec_min_10` 还会报"达标"。
    #:
    #:   修法：每轮开始前做一次**最小可用性探测**（打一次 LLM），
    #:   失败就**立即停**并把该轮标成 `environment_failed`，
    #:   **不计入分布**。宁可报"未取到 10 次"，也不报一个掺了 402 的分布。
    env_failed_at: int | None = None
    env_error = ""

    def _probe_llm() -> tuple[bool, str]:
        import os
        import json as _json
        import urllib.error
        import urllib.request
        key = os.environ.get("DEEPSEEK_API_KEY", "")
        if not key:
            return True, ""
        body = _json.dumps({"model": "deepseek-chat", "max_tokens": 4,
                            "messages": [{"role": "user",
                                          "content": "回复一个字：好"}]}
                           ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.deepseek.com/chat/completions", data=body,
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=30).read()
            return True, ""
        except urllib.error.HTTPError as e:
            return False, f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}"
        except Exception as e:                                  # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"

    for i in range(a.repeat):
        ok, why = _probe_llm()
        if not ok:
            env_failed_at = i
            env_error = why
            print(f"\n  ⚠ 第 {i+1}/{a.repeat} 轮开始前探测失败 —— "
                  f"**环境失效，本轮不计入分布**：{why}", flush=True)
            print("  这不是被测对象的波动；把它算进 mean/sd 会污染稳定性结论。")
            break
        r = runner.run_suite(cases, suite=a.suite)
        runs.append({
            "i": i,
            "ars_total": r.ars.total,
            "ars_by_dim": {k: round(v, 2) for k, v in r.ars.as_dict().items()},
            "passed": r.passed, "failed": r.failed, "errored": r.errored,
            "case_status": {c.case_id: c.status for c in r.case_results},
            "elapsed_s": round(time.perf_counter() - t0, 1),
        })
        print(f"  第 {i+1}/{a.repeat} 次：ARS {r.ars.total:.2f}"
              f"（{r.ars.grade}）通过 {r.passed}/{r.total}"
              f"｜累计 {runs[-1]['elapsed_s']:.0f}s", flush=True)
        #: 每跑完一次就落盘（1 小时的任务不能只在最后写一次）
        out_p.write_text(json.dumps(
            {"tool": "llm_repeat", "stage": "partial", "target": a.repeat,
             "done": len(runs), "runs": runs}, ensure_ascii=False, indent=1),
            encoding="utf-8")

    if not runs:
        #: ⚠ 一轮都没跑成（环境探测就把我们拦下了）。
        #:   此时**不能**输出 mean/sd/P5/P95 —— 没有样本。
        out_p.write_text(json.dumps({
            "tool": "llm_repeat", "suite": a.suite,
            "requested_repeats": a.repeat, "completed_repeats": 0,
            "valid_samples": 0, "meets_spec_min_10": False,
            "environment_failed_at_round": (env_failed_at + 1
                                           if env_failed_at is not None else None),
            "environment_error": env_error,
            "ars": None,
            "note": "环境失效，一轮都没跑成 —— 无分布可报。",
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print("\n" + "=" * 72)
        print("LLM 档重复采样：**一轮都没跑成**（环境探测即失败）")
        print(f"  {env_error[:200]}")
        print("  → 无分布可报；不输出任何 mean/sd/P5/P95。")
        print(f"产物：{out_p}")
        return 0

    ars = [x["ars_total"] for x in runs]
    ps = [x["passed"] for x in runs]
    lo, hi = ci95(ars)
    #: 逐用例翻转：同一用例在不同轮次里出现过不同状态
    flip: list[dict[str, Any]] = []
    for cid in runs[0]["case_status"]:
        seq = [x["case_status"].get(cid) for x in runs]
        kinds = Counter(seq)
        if len(kinds) > 1:
            flip.append({"case_id": cid, "distribution": dict(kinds),
                         "unstable_rate": round(1 - kinds.most_common(1)[0][1]
                                                / len(seq), 4)})
    flip.sort(key=lambda r: -r["unstable_rate"])
    by_dim: dict[str, list[float]] = {}
    for r in runs:
        for k, v in r["ars_by_dim"].items():
            by_dim.setdefault(k, []).append(v)

    out = {
        "tool": "llm_repeat",
        "suite": a.suite,
        "requested_repeats": a.repeat,
        "completed_repeats": len(runs),
        "judge_enabled": not a.no_judge,
        "llm_mode": bool((runner.snapshot() or {}).get("agent_llm", {})
                         .get("enabled")),
        "ars": {
            "mean": round(statistics.fmean(ars), 3),
            "stdev": round(statistics.stdev(ars), 3) if len(ars) > 1 else 0.0,
            "min": round(min(ars), 2), "max": round(max(ars), 2),
            "p5": round(pct(ars, 0.05), 2), "p95": round(pct(ars, 0.95), 2),
            "median": round(statistics.median(ars), 2),
            "ci95_of_mean": [round(lo, 3), round(hi, 3)],
            "range": round(max(ars) - min(ars), 2),
        },
        "passed": {"mean": round(statistics.fmean(ps), 2),
                   "min": min(ps), "max": max(ps),
                   "p5": round(pct(ps, 0.05), 1), "p95": round(pct(ps, 0.95), 1)},
        "by_dimension": {k: {"mean": round(statistics.fmean(v), 2),
                             "stdev": round(statistics.stdev(v), 3)
                             if len(v) > 1 else 0.0,
                             "min": round(min(v), 2), "max": round(max(v), 2)}
                         for k, v in by_dim.items()},
        "unstable_cases": {
            "n": len(flip),
            "rate": round(len(flip) / max(len(runs[0]["case_status"]), 1), 4),
            "rows": flip[:40],
        },
        "meets_spec_min_10": len(runs) >= 10 and env_failed_at is None,
        #: ⚠ 环境失效轮次**不计入分布**，并在此登记。
        "environment_failed_at_round": (env_failed_at + 1
                                       if env_failed_at is not None else None),
        "environment_error": env_error,
        "valid_samples": len(runs),
        "note": ("规范建议 ≥10 次。若 completed < 10 或 environment_failed_at "
                 "非空，本文件的分布只能当**探索性**观察，**不得**作为稳定性结论。"),
        "runs": runs,
        "elapsed_s": round(time.perf_counter() - t0, 1),
    }
    out_p.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                     encoding="utf-8")

    print("=" * 72)
    a_ = out["ars"]
    print(f"LLM 档重复 {len(runs)} 次（规范 ≥10："
          f"{'达标' if out['meets_spec_min_10'] else '**未达标**'}）")
    if env_failed_at is not None:
        print(f"  ⚠ 第 {env_failed_at + 1} 轮起**环境失效**（{env_error[:80]}）"
              f"\n    有效样本 {len(runs)} 次；下列分布**只含**这 {len(runs)} 次，"
              f"不含失效轮次。")
    print(f"  ARS  mean {a_['mean']}｜sd {a_['stdev']}｜P5 {a_['p5']}"
          f"｜P95 {a_['p95']}｜min {a_['min']}｜max {a_['max']}"
          f"｜极差 {a_['range']}")
    print(f"  均值 95% CI {a_['ci95_of_mean']}")
    print(f"  通过数 mean {out['passed']['mean']}｜区间 "
          f"[{out['passed']['min']}, {out['passed']['max']}]")
    print(f"  跨轮翻转用例：{out['unstable_cases']['n']} 条"
          f"（{out['unstable_cases']['rate']:.1%}）")
    for row in out["unstable_cases"]["rows"][:10]:
        print(f"    {row['case_id']}  {row['distribution']}")
    print(f"\n产物：{out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
