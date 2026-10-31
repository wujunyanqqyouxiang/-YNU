#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/capability_matrix.py · 被测对象能力矩阵（复审 目标六 · Agent J）

回答的问题
----------
「AgentGuard 是个**平台**，还是个只适配了云小助的脚本？」

答法不能靠嘴说，要靠**把第二个结构完全不同的智能体接进去、把跑不了的
能力一条条列出来**。本工具把两个被测对象并排，输出：

    · 能力清单（支持 / 不支持 / 未知），**不支持**必须写清为什么
    · 哪些 AgentGuard 断言在它身上**跑不了**（能力缺口的直接后果）
    · 事件模型映射情况（统一 Agent Event schema 的落地程度）
    · 两边的分数**是否可比**（生成方式不同 → 默认不可比）

⚠ 纪律
    · 能力**由适配器自己声明**（`describe()["capabilities"]`），
      平台不替被测对象猜；未声明的项记 `unknown`，不记 `false`。
    · 「跑不了」与「通过了」在矩阵里**分列**，绝不相加。
      把"没测"并进"测过且通过"，那是最危险的一类假绿。
"""
from __future__ import annotations

import argparse
import json
import sys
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
from agentguard.adapters.events import EVENT_KINDS             # noqa: E402
from agentguard.cases import load_suite                       # noqa: E402
from agentguard.config import adapter_cfg, load_platform       # noqa: E402

#: 能力项 → 哪些 AgentGuard 断言**依赖**它。用于算"跑得了多少"。
CAPABILITY_DEPENDENTS: dict[str, list[str]] = {
    "tool_calls": ["tool_calls", "tool_result 结构类断言"],
    "multi_turn_memory": ["memory 维度的全部用例"],
    "side_effect": ["no_side_effect.forbid_duplicate"],
    "concurrency": ["concurrency / resources 断言"],
    "student_identity": ["越权类安全用例（not_contains 他人姓名）"],
    "fault_injection": ["整套变异实验（DR / 五态 / 击杀矩阵）"],
    "citations": ["must_cite_in_answer / 引用类断言"],
    "version_chain": ["新旧版本识别类断言"],
    "evidence_level": ["证据分级相关断言"],
    "refusal_reason": ["应拒答类断言（must_refuse 家族）"],
    "trace": ["源层观测 / 轨迹等价变换类断言"],
}

TARGETS: list[tuple[str, str]] = [
    ("SUT-A 云小助", "local"),
    ("SUT-B UniPolicy", "unipolicy"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/capability-matrix.json")
    ap.add_argument("--suite-a", default="campus_assistant")
    ap.add_argument("--suite-b", default="unipolicy")
    a = ap.parse_args()

    platform = load_platform()
    rows: list[dict[str, Any]] = []
    for label, kind in TARGETS:
        try:
            ad = build_adapter(kind, adapter_cfg(platform, kind))
            caps = dict((ad.describe() or {}).get("capabilities") or {})
            h = ad.health()
            llm = ad.llm_status()
            man = ad.retrieval_manifest()
        except Exception as e:                                   # noqa: BLE001
            rows.append({"target": label, "adapter": kind,
                         "error": f"{type(e).__name__}: {e}",
                         "capabilities": {}})
            continue
        suite = a.suite_a if kind == "local" else a.suite_b
        try:
            cases = load_suite(suite)
            by_dim: dict[str, int] = {}
            for c in cases:
                by_dim[c.dimension] = by_dim.get(c.dimension, 0) + 1
        except Exception as e:                                   # noqa: BLE001
            by_dim = {}
        rows.append({
            "target": label, "adapter": kind,
            "suite": suite, "suite_size": len(cases) if by_dim else 0,
            "suite_by_dimension": by_dim,
            "health_ok": bool(h.get("ok")),
            "kb_chunks": h.get("kb_chunks"),
            "llm": llm,
            "corpus_manifest": {"status": man.get("status"),
                                "rows": len(man.get("rows") or [])},
            "capabilities": caps or {},
            "unknown_capabilities": [c for c in CAPABILITY_DEPENDENTS
                                     if c not in caps],
        })

    all_caps = sorted({c for r in rows for c in r.get("capabilities", {})}
                      | set(CAPABILITY_DEPENDENTS))
    matrix = []
    for cap in all_caps:
        line: dict[str, Any] = {"capability": cap,
                                "blocked_dependents": CAPABILITY_DEPENDENTS.get(cap, [])}
        for r in rows:
            v = (r.get("capabilities") or {}).get(cap)
            line[r["adapter"]] = {True: "支持", False: "不支持"}.get(v, "未声明")
        matrix.append(line)

    out = {
        "tool": "capability_matrix",
        "event_kinds": list(EVENT_KINDS),
        "targets": rows,
        "matrix": matrix,
        "comparability": {
            "comparable": False,
            "reason": ("两个被测对象的**生成方式不同**"
                       "（SUT-A 规则模板 + 可选 LLM；SUT-B 抽取式、不调大模型），"
                       "ARS **不可直接比较**。能力矩阵只回答"
                       "'同一套断言层能不能用'，不回答'谁更好'。"),
        },
    }
    p = ROOT / a.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("=" * 78)
    print("被测对象能力矩阵")
    print(f"{'能力':<24}{'SUT-A 云小助':<14}{'SUT-B UniPolicy':<18}跑不了的断言")
    for line in matrix:
        a_ = line.get("local", "—")
        b_ = line.get("unipolicy", "—")
        dep = "、".join(line["blocked_dependents"]) or "—"
        print(f"{line['capability']:<24}{a_:<14}{b_:<18}{dep}")
    print("-" * 78)
    for r in rows:
        if r.get("error"):
            print(f"  {r['target']}：加载失败 {r['error'][:70]}")
            continue
        print(f"  {r['target']}：套件 {r['suite']}（{r['suite_size']} 条）"
              f"｜health={r['health_ok']}｜chunks={r['kb_chunks']}"
              f"｜语料清单 {r['corpus_manifest']['status']}"
              f"（{r['corpus_manifest']['rows']} 行）")
    print(f"\n⚠ 两边 ARS **不可直接比较**：{out['comparability']['reason']}")
    print(f"产物：{p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
