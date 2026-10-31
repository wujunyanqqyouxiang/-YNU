#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/recheck_cases.py · 复跑指定用例，与已交付的 run 快照比对

为什么需要它
------------
交付的是 `runs/*.json` + `reports/*`。但**快照是某次跑出来的，代码却在持续演进**
（比如断言规则改过之后，同一条用例的判定可能翻转）。于是会出现一种很难发现、
但评审一问就露馅的情况：

    报告里写着「TC-X 失败」，可评审拿当前代码一跑，TC-X 是 PASS。

这就是「交付快照与交付代码不一致」。本工具把这件事变成一条命令可查。

用法
----
    python tools/recheck_cases.py TC-EDGE-022 TC-EDGE-026 --against runs/healthy.json
    python tools/recheck_cases.py --rc RC-ASRT-001 --against runs/healthy.json
    python tools/recheck_cases.py --rc RC-ASRT-* --against runs/healthy-nojudge.json

说明
----
* **不带 Judge**（`--judge` 才启用）：默认跑规则判定部分，快且确定；
  涉及 judge 断言的用例会 skipped，此时表格里标注「judge skipped」提醒口径不同。
* 退出码 0 = 全部一致，1 = 有翻转（可直接挂 CI）。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

from agentguard.cases import load_suite                 # noqa: E402
from agentguard.cli import _make_runner                 # noqa: E402
from agentguard.models import RunResult                 # noqa: E402


def _collect(ids: list[str], rc_glob: str, suite: str) -> list[str]:
    """把 --rc 的通配/编号展开成用例 id 列表（用根因表，不用记忆）。"""
    if not rc_glob:
        return ids
    from agentguard.analysis import load_root_causes
    out: list[str] = []
    for c in load_root_causes(suite):
        if fnmatch.fnmatch(c.id, rc_glob):
            out.extend(c.cases)
    return sorted(set(out))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_ids", nargs="*", help="用例 id")
    ap.add_argument("--rc", default="",
                    help="按根因编号展开（支持通配，如 'RC-ASRT-*'）")
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--against", default="runs/healthy.json",
                    help="要比对的 run 快照")
    ap.add_argument("--judge", action="store_true", help="启用 LLM 裁判（慢、不确定）")
    ap.add_argument("--allow-cross-mode", action="store_true",
                    help="允许跨档比较（仅供诊断，结果不得写进报告）")
    a = ap.parse_args()

    ids = _collect(a.case_ids, a.rc, a.suite)
    if not ids:
        print("没有指定任何用例（用 case id 或 --rc）")
        return 2

    snap_path = (_ROOT / a.against) if not Path(a.against).is_absolute() \
        else Path(a.against)
    snap = None
    if snap_path.exists():
        snap = RunResult.model_validate(
            json.loads(snap_path.read_text(encoding="utf-8")))
    old = ({c.case_id: c.status for c in snap.case_results}
           if snap else {})

    cases = [c for c in load_suite(a.suite) if c.id in ids]
    missing = sorted(set(ids) - {c.id for c in cases})
    if missing:
        print(f"⚠ 套件里找不到：{'、'.join(missing)}")

    # ⚠ 口径守卫：快照带 Judge、本次不带（或反之）→ 连被测对象的措辞都不同，
    #   比出来的是"两个系统"的差，不是"代码漂移"。这正是本项目踩过的坑，
    #   所以工具自己必须先挡住，不许默认跨档比较。
    snap_judge = bool((snap.judge_report or {}).get("available")) if snap else None
    if snap is not None and snap_judge != a.judge and not a.allow_cross_mode:
        print("❌ **拒绝跨档比较**\n")
        print(f"- 快照 `{snap_path.name}`：Judge **{'启用' if snap_judge else '未启用'}**")
        print(f"- 本次复跑　　：Judge **{'启用' if a.judge else '未启用'}**")
        print("\n`DEEPSEEK_API_KEY` 会**同时**改变被测对象的措辞与裁判口径，")
        print("跨档比出来的差异既可能是代码漂移，也可能是两档本来就该不同——"
              "结论不可解释。")
        print(f"\n请改用同档快照（例如 `--against runs/healthy-nojudge.json`），"
              f"或加 `--judge` 对齐口径；确要强行比较加 `--allow-cross-mode`（"
              f"结果仅供诊断，不得写进报告）。")
        return 2

    runner = _make_runner("local", with_judge=a.judge)
    runner.warmup()
    print(f"复跑 {len(cases)} 条用例（judge={'启用' if a.judge else '未启用'}）"
          f"　比对快照：{snap_path.name if snap else '（无快照，只打印现状）'}"
          f"（Judge {'启用' if snap_judge else '未启用'} → 同档，可比）\n")
    print(f"| 用例 | 快照 | 本次 | 一致 |失败断言 |")
    print("|---|---|---|---|---|")

    flipped = 0
    for c in cases:
        r = runner.run_case(c)
        now = r.status
        was = old.get(c.id, "—")
        ok = (was == "—") or (was == now)
        if was != "—" and was != now:
            flipped += 1
        failed = "；".join(f"{x.kind}:{x.name}" for x in r.failed_assertions) or "—"
        skipped = any(x.status == "skipped" for x in r.assertions)
        tag = "" if not skipped else "（含 skipped 断言）"
        print(f"| `{c.id}` | {was} | {now} | {'✅' if ok else '❌ 翻转'} |"
              f" {failed}{tag} |")

    print()
    if snap_judge != a.judge:
        print("⚠ 本次为 `--allow-cross-mode` 跨档比较，结果仅供诊断，"
              "**不得写进报告**。")
        return 0
    if not snap:
        print("（无快照可比，仅输出当前代码下的判定）")
        return 0
    if flipped:
        print(f"❌ **{flipped} 条与快照不一致** —— 交付快照与当前代码的判定口径"
              f"已经漂移，报告数字需要重跑或显式注明。")
        return 1
    print(f"✅ {len(cases)} 条全部与快照一致：交付快照 == 当前代码的判定。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
