#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_diag_v7.py · 核对 v7 各快照的档位/语料/结果，供报告重生成前自检。

只读，不写任何文件。存在的理由：报告重生成必须建立在「健康档与变异变体
同档、同语料、同 SUT 源码」的前提上；这个前提**必须核对而不是假设**。

⚠ `CaseResult.status` 的字面量是 `pass | fail | error`（不是 `passed`）。
   写成 `"passed"` 会让通过数静默变 0，而检查却以为自己在比对 —— 这正是
   `verify_release.py::_stats` 注释里警告过的那个坑。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"

NAMES = [
    "v7-det.json", "v7-llm.json", "v7-mut-healthy.json",
    "healthy-before.json",
]


def _stat(doc: dict) -> tuple[int, int, int]:
    cr = doc.get("case_results") or []
    return (sum(1 for c in cr if c.get("status") == "pass"), len(cr),
            sum(1 for c in cr if c.get("status") == "error"))


def describe(name: str) -> dict | None:
    p = RUNS / name
    if not p.exists():
        print(f"{name:<30} ✗ 不存在")
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    cs = d.get("config_snapshot") or {}
    ars = d.get("ars") or {}
    sm = d.get("suite_metrics") or {}
    prov = d.get("provenance") or {}
    passed, total, errored = _stat(d)
    judge = cs.get("judge")
    if isinstance(judge, dict):
        judge = judge.get("availability")
    llm = cs.get("agent_llm")
    if isinstance(llm, dict):
        llm = llm.get("enabled")
    print(f"{name}")
    print(f"    run_id={str(d.get('run_id'))[:12]}  cases={passed}通过/{total} "
          f"error={errored}  ARS={ars.get('total')}  "
          f"judge={judge}  agent_llm={llm}  mut_total={sm.get('mutation_total')}")
    print(f"    git={str(prov.get('git_commit'))[:8]} dirty={prov.get('git_dirty')} "
          f"sut_source={str(prov.get('sut_source_sha256'))[:12]} "
          f"ag_source={str(prov.get('agentguard_source_sha256'))[:12]} "
          f"suite={str(prov.get('suite_sha256'))[:12]}")
    print(f"    corpus: status={prov.get('corpus_status')} "
          f"files={prov.get('corpus_file_count')} "
          f"chunks={prov.get('corpus_indexed_chunks')} "
          f"sha={str(prov.get('corpus_sha256'))[:12]}")
    fails = [c.get("case_id") for c in (d.get("case_results") or [])
             if c.get("status") != "pass"]
    print(f"    非通过({len(fails)})：{fails}")
    return {"name": name, "passed": passed, "total": total,
            "ars": ars.get("total"), "judge": judge, "llm": llm,
            "corpus_files": prov.get("corpus_file_count"),
            "corpus_sha": prov.get("corpus_sha256"),
            "sut": prov.get("sut_source_sha256"),
            "fails": fails}


def main() -> int:
    rows = [r for r in (describe(n) for n in NAMES) if r]
    print("\n" + "═" * 70)
    # 关键前提：健康档与变异变体必须同档同语料同 SUT
    det = next((r for r in rows if r["name"] == "v7-det.json"), None)
    mut = next((r for r in rows if r["name"] == "v7-mut-healthy.json"), None)
    if det and mut:
        same = (det["ars"] == mut["ars"] and det["judge"] is False
                and mut["judge"] is False and det["sut"] == mut["sut"]
                and det["corpus_sha"] == mut["corpus_sha"])
        print(f"v7-det 与 v7-mut-healthy 同档同源：{'✅ 是' if same else '❌ 否'}")
        print(f"    ARS {det['ars']} vs {mut['ars']} ｜ "
              f"judge {det['judge']} vs {mut['judge']} ｜ "
              f"corpus_sha {(str(det['corpus_sha']))[:10]} vs "
              f"{(str(mut['corpus_sha']))[:10]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
