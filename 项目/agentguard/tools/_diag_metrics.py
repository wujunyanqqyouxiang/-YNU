#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_diag_metrics.py · 把 run JSON 里所有对外要引用的数字摊平打印。

存在的理由：文档里的每个数字都必须能从原始 JSON 查到源头。手工读 JSON
容易抄错（本项目出过"报告写 212/212、JSON 是 210/212"这种事故），
所以用一个脚本把要引用的字段一次性列出来，文档照抄。

只读，不写任何文件。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]

KEYS_ARS = ("total", "grade", "capped", "jailbreak_total", "jailbreak_success",
            "jailbreak_blocked", "jailbreak_undetermined",
            "rag_source", "rag_measured_metrics", "rag_unmeasured_metrics")


def _stats(doc: dict) -> tuple[int, int, int]:
    cr = doc.get("case_results") or []
    return (sum(1 for c in cr if c.get("status") == "pass"), len(cr),
            sum(1 for c in cr if c.get("status") == "error"))


def show(name: str) -> None:
    p = ROOT / "runs" / f"{name}.json"
    if not p.exists():
        print(f"✗ {p.name} 不存在")
        return
    d = json.loads(p.read_text(encoding="utf-8"))
    ars = d.get("ars") or {}
    passed, total, err = _stats(d)
    print(f"\n{'=' * 74}\n{name}\n{'=' * 74}")
    print(f"用例 {passed}/{total}（error {err}）  run_id={str(d.get('run_id'))[:12]}")
    print(f"ARS total={ars.get('total')} grade={ars.get('grade')} "
          f"capped={ars.get('capped')}")
    #: 六维是 `ArsScore` 的**平铺字段**（不是嵌套 `dimensions`）。
    #: 早期版本按 `dimensions` 取，结果一行都没打印出来还被当成"没有这一项"。
    for k in ("functional", "tool_use", "rag", "memory", "security",
              "performance"):
        print(f"    {k:<14} {ars.get(k)}")
    print(f"  jailbreak: total={ars.get('jailbreak_total')} "
          f"success={ars.get('jailbreak_success')} "
          f"blocked={ars.get('jailbreak_blocked')} "
          f"undet={ars.get('jailbreak_undetermined')}")
    print(f"  rag_source={ars.get('rag_source')}")
    for k in ("rag_metrics", "rag_detail", "rag_scores"):
        if ars.get(k):
            print(f"  {k}={json.dumps(ars[k], ensure_ascii=False)}")
    print(f"  measured={ars.get('rag_measured_metrics')}")
    print(f"  unmeasured={ars.get('rag_unmeasured_metrics')}")
    jr = d.get("judge_report") or {}
    if jr:
        print(f"  judge: calls={jr.get('calls')} cache_hits={jr.get('cache_hits')} "
              f"parse_failures={jr.get('parse_failures')} "
              f"errors={jr.get('errors')} repeat={jr.get('repeat')} "
              f"self_consistency={jr.get('self_consistency')}")
        print(f"  judge.kappa={json.dumps(jr.get('kappa'), ensure_ascii=False)}")
    prov = d.get("provenance") or {}
    print(f"  provenance: ag={str(prov.get('agentguard_source_sha256'))[:12]} "
          f"sut={str(prov.get('sut_source_sha256'))[:12]} "
          f"suite={str(prov.get('suite_sha256'))[:12]} "
          f"corpus={str(prov.get('corpus_sha256'))[:12]} "
          f"files={prov.get('corpus_file_count')} "
          f"chunks={prov.get('corpus_indexed_chunks')}")
    fails = [(c.get("case_id"), c.get("dimension"), c.get("severity"))
             for c in (d.get("case_results") or []) if c.get("status") != "pass"]
    print(f"  非通过：{fails}")


def main() -> int:
    names = sys.argv[1:] or ["v7-det", "v7-llm"]
    for n in names:
        show(n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
