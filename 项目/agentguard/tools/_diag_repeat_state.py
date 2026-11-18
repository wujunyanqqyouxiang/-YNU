#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_diag_repeat_state.py · 定位「重复运行后大批用例变 error」的根因。

现象（2026-10-05 实测）：`tools/llm_repeat.py` 连跑 10 次全量套件，
第 1–3 次正常（182/185），第 4 次起 15 条用例从 pass 变 **error**，
ARS 从 93.1 掉到 87.7 并稳定在那里。

规范目标一明确要求：「首次提交、重复提交与其他有状态用例使用独立夹具，
**重复运行不依赖此前留下的数据库记录**」。这个探针就是来回答
"到底是不是数据库/资源残留"的。

用法：python tools/_diag_repeat_state.py --rounds 6
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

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
from agentguard.config import adapter_cfg, load_platform       # noqa: E402
from agentguard.judge import Judge                            # noqa: E402
from agentguard.config import load_judge_cfg                  # noqa: E402
from agentguard.runner import Runner                          # noqa: E402

XYY = ROOT.parent / "yxy-agent"
DB = XYY / "data" / "campus.db"


def db_state() -> dict:
    if not DB.is_file():
        return {"exists": False}
    out: dict = {"exists": True, "size": DB.stat().st_size}
    try:
        c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
        out["tables"] = sorted(
            r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"))
        for t in out["tables"]:
            try:
                out[f"rows:{t}"] = c.execute(
                    f"SELECT COUNT(*) FROM [{t}]").fetchone()[0]
            except Exception as e:                              # noqa: BLE001
                out[f"rows:{t}"] = f"ERR {e}"
        c.close()
    except Exception as e:                                      # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--no-judge", action="store_true")
    a = ap.parse_args()

    platform = load_platform()
    ad = build_adapter("local", adapter_cfg(platform, "local"))
    judge = None if a.no_judge else Judge(load_judge_cfg())
    runner = Runner(ad, cfg={"seed": (platform.get("run") or {}).get("seed"),
                             "assertions": platform.get("assertions") or {}},
                    judge=judge)
    cases = load_suite(a.suite)

    print("=" * 74)
    print(f"重复运行状态探针 · {a.suite} · {a.rounds} 轮")
    print("=" * 74)
    first_err: dict[str, str] = {}
    for r in range(a.rounds):
        t0 = time.perf_counter()
        run = runner.run_suite(cases, suite=a.suite)
        errs = [c for c in run.case_results if c.status == "error"]
        if r == 0:
            print(f"  轮 1：{run.passed}/{run.total} 通过 · ARS {run.ars.total:.2f}"
                  f" · error {len(errs)} · {time.perf_counter()-t0:.0f}s")
        for c in errs:
            first_err.setdefault(c.case_id, c.deviation_reason or "")
        st = db_state()
        rows = {k: v for k, v in st.items() if k.startswith("rows:")}
        print(f"  轮 {r+1}：{run.passed}/{run.total} 通过 · ARS {run.ars.total:.2f}"
              f" · error {len(errs)} · {time.perf_counter()-t0:.0f}s"
              f" · db {st.get('size')}B {rows}")
    if first_err:
        print("\n首次出现的 error 原因（去重后取前 3 条）：")
        for cid, why in list(first_err.items())[:3]:
            print(f"  {cid}: {why[:220]}")
        kinds = Counter(w.split("：")[0] for w in first_err.values())
        print(f"\n原因分类：{dict(kinds)}")
    else:
        print("\n未出现 error。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
