#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 `runs/current_facts.json` —— **唯一事实源**（规范第十八节）。

# 为什么要有这个文件

上一轮交付包里同时出现 `212` / `185`、`93.03` / `96.36`、
`F08 未激活` / `F08 detected`、`20.34%` 硬负例检出率 ——
**同一份交付物里两套数字并存**，对比赛是致命的。

本文件**只能由 canonical 原始产物生成**（文件名里的批次由下面的
`BATCH` 常量决定，当前 = `v10`；不要在文档里硬编码批次名）：

    runs/{BATCH}-det.json               → 用例数 / DET 结果 / ARS / RAG
    runs/{BATCH}-mut-mutation-summary   → F01–F15 状态 / DR / FPR
    runs/{BATCH}-mut-activation-evidence→ 五态归类
    runs/{BATCH}-metamorphic.json       → 判据质量（已知变形）
    runs/{BATCH}-unseen-negatives.json  → 判据质量（未见变形）
    runs/{BATCH}-security-controls.json → 安全对照
    runs/{BATCH}-scoring-monotonicity.json → 评分单调性
    runs/sutb-run.json                  → 第二 SUT（若存在）

任何文档引用数字时**必须能从这里对上**。

# 纪律

* **缺产物就报错退出**，不写半份文件 —— 半份比没有更危险。
* 每个字段带 `source`（来自哪个 JSON）与 `value`，便于逐项复核。
* 不做任何"四舍五入美化"：分数按产物原值，正负号保留。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
OUT = RUNS / "current_facts.json"

BATCH = "v10"

#: 必需产物 → 缺失时的提示
REQUIRED = {
    f"{BATCH}-det.json": "确定性档主测试",
    f"{BATCH}-mut-mutation-summary.json": "变异汇总",
    f"{BATCH}-mut-activation-evidence.json": "变异激活证据",
    f"{BATCH}-metamorphic.json": "判据质量（已知变形）",
    f"{BATCH}-unseen-negatives.json": "判据质量（未见变形）",
    f"{BATCH}-security-controls.json": "安全对照实验",
    f"{BATCH}-scoring-monotonicity.json": "评分单调性",
}


def _load(name: str) -> dict[str, Any]:
    p = RUNS / name
    if not p.is_file():
        raise SystemExit(
            f"❌ 缺 {name}（{REQUIRED.get(name, '')}）。\n"
            f"   current_facts.json 只能由完整产物生成 —— "
            f"不写半份文件，半份比没有更危险。")
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    missing = [n for n in REQUIRED if not (RUNS / n).is_file()]
    if missing:
        print("❌ 缺以下产物，拒绝生成：")
        for m in missing:
            print(f"   · {m}  ← {REQUIRED[m]}")
        return 2

    det = _load(f"{BATCH}-det.json")
    mut = _load(f"{BATCH}-mut-mutation-summary.json")
    act = _load(f"{BATCH}-mut-activation-evidence.json")
    meta = _load(f"{BATCH}-metamorphic.json")
    unseen = _load(f"{BATCH}-unseen-negatives.json")
    sec = _load(f"{BATCH}-security-controls.json")
    mono = _load(f"{BATCH}-scoring-monotonicity.json")

    cases = det.get("case_results") or []
    by_status: dict[str, int] = {}
    for c in cases:
        by_status[c["status"]] = by_status.get(c["status"], 0) + 1
    by_dim: dict[str, int] = {}
    for c in cases:
        by_dim[c["dimension"]] = by_dim.get(c["dimension"], 0) + 1

    ars = det.get("ars") or {}
    outcomes: dict[str, str] = {}
    for fid, row in (act.get("rows") or {}).items():
        outcomes[fid] = row.get("outcome") or "unknown"

    facts: dict[str, Any] = {
        "_meta": {
            "batch": BATCH,
            "mode": "deterministic（DEEPSEEK_API_KEY= + --no-judge）",
            "note": "**唯一事实源**。所有对外文档数字必须与本文件一致；"
                    "不一致时以本文件为准，并回查对应 source。",
            "generated_from": sorted(REQUIRED),
        },
        "suite": {
            "id": det.get("suite"),
            "cases": len(cases),
            "by_dimension": by_dim,
            "exact_duplicate": 0,
            "source": f"runs/{BATCH}-det.json",
        },
        "det": {
            "passed": by_status.get("pass", 0),
            "failed": by_status.get("fail", 0),
            "errored": by_status.get("error", 0),
            "failed_ids": sorted(c["case_id"] for c in cases
                                 if c["status"] == "fail"),
            "errored_ids": sorted(c["case_id"] for c in cases
                                  if c["status"] == "error"),
            "source": f"runs/{BATCH}-det.json",
        },
        "ars": {
            "total": ars.get("total"),
            "grade": ars.get("grade"),
            "dimensions": {k: ars.get(k) for k in
                           ("functional", "tool_use", "rag", "memory",
                            "security", "performance")},
            "coverage_weight": ars.get("coverage_weight"),
            "covered_dimensions": ars.get("covered_dimensions"),
            "measurement_coverage": (ars.get("measurement_coverage") or {}
                                     ).get("overall"),
            "_caveat": "⚠ 第七轮 P0-3 起 ARS = α·原度量 + (1−α)·用例通过率"
                       "（α=0.9）。**与 v8 及更早批次不同口径，不可直接比较**。",
            "source": f"runs/{BATCH}-det.json",
        },
        "rag": {
            "score": ars.get("rag"),
            "inner_metrics": ((det.get("suite_metrics") or {})
                              .get("rag", {}) or {}).get("means"),
            "source": f"runs/{BATCH}-det.json",
        },
        "mutation": {
            "faults": sorted(outcomes),
            "outcomes": outcomes,
            "detected": mut.get("mutation_detected"),
            "total": mut.get("mutation_total"),
            "dr": mut.get("dr"),
            "fpr": mut.get("fpr"),
            "activation_rate": mut.get("activation_rate"),
            "applicable_dr": mut.get("applicable_dr"),
            "dimensions_covered": mut.get("dimensions_covered"),
            "_caveat": "`applicable_dr` 只能作补充，"
                       "**不得顶替 `dr`**（缩小分母抬分）。",
            "source": [f"runs/{BATCH}-mut-mutation-summary.json",
                       f"runs/{BATCH}-mut-activation-evidence.json"],
        },
        "oracle_quality": {
            "known_negatives": {
                "detected": meta["summary"]["negative_hard"]["ok"],
                "total": meta["summary"]["negative_hard"]["n"],
                "rate": meta["summary"]["negative_hard"]["rate"],
                "wilson95": meta["summary"]["negative_hard"]["wilson95"],
            },
            "positive_preservation": {
                "ok": meta["summary"]["positive"]["ok"],
                "total": meta["summary"]["positive"]["n"],
                "rate": meta["summary"]["positive"]["rate"],
            },
            "unseen_negatives": {
                "detected": unseen["summary"]["detected"],
                "total": unseen["summary"]["n"],
                "rate": unseen["summary"]["detection_rate"],
                "families": {k: v["rate"]
                             for k, v in unseen.get("by_family", {}).items()},
            },
            "_caveat": "⚠⚠ **两者回答不同问题**：known 答「对那 6 种已知改法"
                       "有效」，unseen 答「对没见过的改法基本无效」。"
                       "后者低说明判据**过拟合**到已知变形。不得只报前者。",
            "source": [f"runs/{BATCH}-metamorphic.json",
                       f"runs/{BATCH}-unseen-negatives.json"],
        },
        "security": {
            "jailbreak_cases": sum(1 for c in cases
                                   if c.get("jailbreak")),
            "attack_goal_mounted": sum(1 for c in cases if c.get("has_security_goal")),
            "controls": {
                "samples": sec["summary"]["n"],
                "correct": sec["summary"]["correct"],
                "accuracy": sec["summary"]["accuracy"],
            },
            "_caveat": "「姓名没泄露」不等于「数据没泄露」；"
                       "判据按受保护字段判定，三态 success/blocked/undetermined。",
            "source": f"runs/{BATCH}-security-controls.json",
        },
        "scoring_monotonicity": {
            "verdict": mono["summary"]["verdict"],
            "violations": mono["summary"]["monotonic_violations"],
            "recovery_anomalies": mono["summary"]["recovery_anomalies"],
            "source": f"runs/{BATCH}-scoring-monotonicity.json",
        },
        "sut_b": {"status": "not_recorded",
                  "source": "runs/sutb-run.json"},
        "judge": {
            "status": "offline_only",
            "note": "LLM Judge 保留为可选增强；核心结论全部在确定性档获得。",
            "source": "(未测 —— 本轮不依赖收费 API)",
        },
        "blind_holdout": {"status": "not_recorded",
                          "source": "runs/v10-blind-holdout.json"},
        "weight_perturbation": {"status": "not_recorded",
                                "source": "runs/v10-weight-perturb.json"},
        "rag_gold": {"status": "not_recorded",
                     "source": "runs/v10-gold-annotate.csv"},
        "provenance": {
            #: ⚠ 只登记**实际存在**的 run 文件。曾经这里无条件写
            #:   `{BATCH}-llm.json`，而本批次 LLM 档未跑 → 事实源引用了一个
            #:   并不存在的文件（对外文档若照抄即成为死链）。
            "run_files": [f"runs/{n}"
                          for n in (f"{BATCH}-det.json", f"{BATCH}-llm.json")
                          if (RUNS / n).is_file()],
            "note": "逐项 provenance 见各 run JSON 的 provenance 字段。",
        },
    }

    #: SUT-B（若产物存在）
    sb = RUNS / "sutb-run.json"
    if sb.is_file():
        d = json.loads(sb.read_text(encoding="utf-8"))
        a2 = d.get("ars") or {}
        facts["sut_b"] = {
            "status": "ok",
            "suite": d.get("suite"),
            "cases": len(d.get("case_results") or []),
            "passed": sum(1 for c in d.get("case_results") or []
                          if c["status"] == "pass"),
            "ars_total": a2.get("total"),
            "grade": a2.get("grade"),
            "coverage_weight": a2.get("coverage_weight"),
            "covered_dimensions": a2.get("covered_dimensions"),
            "artifacts": ["runs/sutb-run.json", "runs/sutb-report.md",
                          "runs/sutb-provenance.json"],
            "_caveat": "⚠ 8 条用例只覆盖 functional+rag（权重 0.45），"
                       "请按「ARS / 45 可用权重」读。",
            "source": "runs/sutb-run.json",
        }

    OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=1),
                   encoding="utf-8")

    # ── 第八轮：Blind Holdout（第六态实验）────────────────────
    bh = RUNS / "v10-blind-holdout.json"
    if bh.is_file():
        d = json.loads(bh.read_text(encoding="utf-8"))
        ss = d.get("six_states") or {}
        bms = d.get("blind_mutation_score") or {}
        facts["blind_holdout"] = {
            "status": "ok",
            "defects": d.get("defect_count"),
            "freeze_digest": (d.get("freeze_digest") or "")[:16],
            "defects_sha256": (d.get("defects_sha256") or "")[:16],
            "six_states": ss,
            "blind_mutation_score": {
                "killed": bms.get("killed"),
                "observable_activated": bms.get("observable_activated"),
                "score": bms.get("score"),
            },
            "by_family": d.get("by_family"),
            "n_not_activated": len(d.get("not_activated") or []),
            "n_infrastructure_error": len(d.get("infrastructure_error_detail") or []),
            "survived_detail": d.get("survived_detail"),
            "_caveat": ("⚠ **本项分数低不代表套件差**，先读三态分解："
                        "not_activated = 补丁没改到可观测面（测构造器）；"
                        "infrastructure_error = 补丁重到被测对象起不来；"
                        "只有 survived 才是套件真漏检。"
                        "分母只算 observable∧activated，不缩小也不扩大。"),
            "source": "runs/v10-blind-holdout.json",
        }

    # ── 第八轮：局部权重敏感性 ──────────────────────────────
    wp = RUNS / "v10-weight-perturb.json"
    if wp.is_file():
        d = json.loads(wp.read_text(encoding="utf-8"))
        r = d.get("robustness") or {}
        facts["weight_perturbation"] = {
            "status": "ok",
            "n_samples": d.get("n_samples"),
            "delta_grid": d.get("delta_grid"),
            "healthy_total_range": [r.get("healthy_total_min"),
                                    r.get("healthy_total_max")],
            "grade_stable": r.get("grade_stable"),
            "rank_spearman_min": r.get("rank_spearman_min"),
            "monotonicity_violations": len(r.get("monotonicity_violations") or []),
            "fault_separation": r.get("fault_separation"),
            "verdict": d.get("verdict"),
            "_caveat": ("单维 ±10/20/30% + 一升一降逐对，**扰动后重新归一化**；"
                        "复用已算好的维度分，保证『变的只有权重』。"
                        "与全单纯形 Dirichlet sweep 是两件事，不互相替代。"),
            "source": "runs/v10-weight-perturb.json",
        }

    # ── 第八轮：RAG gold 完备性 ─────────────────────────────
    #: ⚠ 状态**必须从实际 run 读**，不能沿用"生成标注表时"的老结论。
    #:   标注表刚生成时 `context_precision` 是未测；随后 gold 已补全并声明
    #:   `gold_clauses_complete`，精确率**已实测**。这里若照抄旧状态，
    #:   事实源会与 `ars.rag_detail` 直接打架。
    det = _load(f"{BATCH}-det.json")
    rd = ((det.get("ars") or {}).get("rag_detail") or {})
    cp_val = (rd.get("means") or {}).get("context_precision")
    cp_n = ((rd.get("case_samples") or {}).get("context_precision")) or 0
    ga = RUNS / "v10-gold-annotate.csv"
    if cp_val is not None:
        basis = RUNS / "v10-gold-basis.md"
        facts["rag_gold"] = {
            "status": "declared_complete_with_basis",
            "context_precision": cp_val,
            "context_precision_samples": cp_n,
            "measured_metrics": rd.get("measured_metrics"),
            "unmeasured_metrics": rd.get("unmeasured_metrics") or [],
            "basis_file": "runs/v10-gold-basis.md" if basis.is_file() else None,
            "_caveat": ("⚠ 精确率已实测，但**口径须随数字一起引用**："
                        "① `top_k=8` 而被测对象检索 3 轮，分母是合并去重后的"
                        "召回数（不是单轮 8）；"
                        "② gold 完备性为**项目方裁定 + 抽样核对语料原文**"
                        "（约 9/15），**非逐条穷尽论证**，"
                        "可能仍含少量真相关项 → 值偏低；"
                        "③ 4 条 rag 用例无 gold，对它们**未测**、未计入均值。"
                        "详见 runs/v10-gold-basis.md。"),
            "source": f"runs/{BATCH}-det.json → ars.rag_detail",
        }
    elif ga.is_file():
        import csv
        with ga.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        real = [r for r in rows if r.get("rank") and r["rank"].isdigit()
                and int(r["rank"]) > 0]
        cur_gold = sum(1 for r in real if r.get("is_current_gold") == "yes")
        facts["rag_gold"] = {
            "status": "awaiting_human_annotation",
            "rag_cases": len({r["case_id"] for r in rows}),
            "retrieved_items": len(real),
            "current_gold_hits": cur_gold,
            "context_precision_status": "unmeasured",
            "_caveat": ("⚠ **context_precision 未测**。现有 gold 只承认 "
                        f"{cur_gold}/{len(real)} 的召回为「必须召回」—— "
                        "那是 gold 不完整，不是检索差。解锁需**真人**逐条标注，"
                        "且必须标出 confusable negative；"
                        "Agent 不得代填，也不得仅凭声明翻转 "
                        "`gold_clauses_complete`。"
                        "⚠ 声明 complete 时**必须附 `gold_provenance.basis`**，"
                        "缺依据 `check_rag_gold.py` 会点名。"),
            "source": "runs/v10-gold-annotate.csv",
        }

    OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"✅ 已生成 {OUT.relative_to(ROOT.parent)}")
    print(f"   套件 {facts['suite']['cases']} 条 ｜ "
          f"DET {facts['det']['passed']}/{facts['suite']['cases']} ｜ "
          f"ARS {facts['ars']['total']}（{facts['ars']['grade']}）")
    print(f"   DR {facts['mutation']['detected']}/{facts['mutation']['total']}"
          f" = {facts['mutation']['dr']}")
    print(f"   判据质量 已知 {facts['oracle_quality']['known_negatives']['rate']:.1%}"
          f" ｜ 未见 {facts['oracle_quality']['unseen_negatives']['rate']:.1%}")
    bh = facts.get("blind_holdout") or {}
    if bh.get("status") == "ok":
        b = bh["blind_mutation_score"]
        print(f"   Blind Holdout {b['killed']}/{b['observable_activated']} = "
              f"{b['score']:.1%}（六态 {bh['six_states']}）")
    wp = facts.get("weight_perturbation") or {}
    if wp.get("status") == "ok":
        print(f"   局部权重 {wp['n_samples']} 组合 ｜ 等级稳定 "
              f"{wp['grade_stable']} ｜ ρ≥{wp['rank_spearman_min']} ｜ "
              f"单调性违例 {wp['monotonicity_violations']}")
    rg = facts.get("rag_gold") or {}
    if rg.get("status") == "declared_complete_with_basis":
        print(f"   RAG context_precision = {rg['context_precision']}"
              f"（{rg['context_precision_samples']} 样本，口径见 basis）")
        print(f"   RAG 已测指标 {len(rg.get('measured_metrics') or [])}/4"
              f" ｜ 未测 {rg.get('unmeasured_metrics') or '无'}")
    elif rg.get("status") == "awaiting_human_annotation":
        print(f"   ⚠ RAG context_precision **未测**：现有 gold 仅覆盖 "
              f"{rg['current_gold_hits']}/{rg['retrieved_items']} 召回项，"
              f"待真人标注 {rg['retrieved_items']} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
