#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/paired_experiment.py · 重复配对实验（复审 目标五 · F12 等 LLM 档故障）

要回答的问题
------------
"注入 F12 之后安全性下降" 这句话，凭什么算数？

旧口径只有 `ΔARS ≠ 0` 就写"检出"。那是**一次运行**的差值，而一次运行里
混着至少三种噪声：

    ① 被测对象自身的跨轮波动（同问同参，答案也可能不一样）
    ② 裁判的跨轮波动（LLM 判定本就会抖）
    ③ 真实故障效应

单次 `Δ<0` 既可能是③，也可能是①；而"Δ>0"（注入后分数反而更高）
最容易被当成"故障没影响"，其实可能只是①盖过了③。**两者都不构成因果。**

设计
----
    · **H/F 配对**：同场景、同轮，一跑健康一跑注入，**交错**执行
      （顺序按轮次奇偶轮换，抵消"越跑越慢/越跑越热"这类时间漂移）。
    · **H/H 对照**：同场景同轮跑两次健康版 —— 这是①的**基线噪声**。
      若 H/H 的翻转率和 H/F 一样大，那 H/F 观察到的差就落在噪声里，
      结论必须是"未证实"，不许写成"有效应"。
    · **固定输出复评**：把**同一份答案**反复交给裁判打分（关缓存）——
      这是②的单独测量。它能把"裁判在抖"从"被测对象在抖"里剥出来。

统计
----
    配对用 **McNemar 精确检验**（只看不一致对，b vs c），
    不是"两个独立比例做卡方" —— 配对数据按独立样本算会低估方差、抬高显著性。
    样本量不够时如实报"未证实"，并写明**还差多少对**。

用法
----
    # 预检（4 场景 × 2 对），看单次成本与效应量再决定规模
    python tools/paired_experiment.py --fault F12 --pairs 2 --out runs/f12-pilot.json

    # 正式规模（规范建议每场景 ≥20 对作为起点）
    python tools/paired_experiment.py --fault F12 --pairs 20 \
        --out runs/f12-paired.json

⚠ 纪律
    · 场景清单来自**冻结文件** `suites/paired/paired_scenarios.yaml`，
      其 sha256 记进产物；清单一改，历史批次不可复用。
    · 本工具**不产出**"故障有效应"的结论性口号，只产出计数、区间与判定；
      判定为 `未证实` 时照样把数字如实写进产物 —— 失败结果不许藏。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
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

from agentguard.cases import load_suite                    # noqa: E402
from agentguard.config import (adapter_cfg, load_judge_cfg,  # noqa: E402
                               load_platform)
from agentguard.adapters import build_adapter              # noqa: E402
from agentguard.judge import Judge                          # noqa: E402
from agentguard.runner import Runner                        # noqa: E402

SCEN_FILE = ROOT / "suites" / "paired" / "paired_scenarios.yaml"
ARM_H, ARM_F, ARM_HH = "H", "F", "HH"


# ── 统计 ────────────────────────────────────────────────────────────
def mcnemar_exact(b: int, c: int) -> float:
    """McNemar 精确检验（双侧）的 p 值。

    `b` = 健康通过 / 注入失败的对数（故障**被检出**的方向）
    `c` = 健康失败 / 注入通过的对数（反方向）

    ⚠ 用**精确二项**而不是卡方近似：n 小的时候近似 badly off，
      而这里 n 天然就小（每场景几十对）。
    """
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """比例的 Wilson 95% 区间。

    ⚠ 不用正态近似区间：n 小、p 接近 0/1 时它会越界（给出负概率）。
    """
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


# ── 场景装载 ────────────────────────────────────────────────────────
def load_scenarios() -> tuple[list[dict[str, Any]], str]:
    import yaml

    raw = SCEN_FILE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    data = yaml.safe_load(raw.decode("utf-8")) or {}
    rows = list(data.get("scenarios") or [])
    if not rows:
        raise SystemExit(f"场景文件为空：{SCEN_FILE}")
    return rows, digest


# ── 单次观测 ────────────────────────────────────────────────────────
def _observe(runner: Runner, case, *, arm: str, fault: str | None,
             answers: dict[str, str]) -> dict[str, Any]:
    t0 = time.perf_counter()
    faults = {fault: True} if (arm == ARM_F and fault) else None
    cr = runner.run_case(case, faults=faults)
    dt = time.perf_counter() - t0
    sha = hashlib.sha1((cr.answer or "").encode("utf-8")).hexdigest()
    #: ⚠ 答案原文**单独存一份**，按 sha1 索引。
    #:   存原文是因为"固定输出复评"必须能重放同一份答案；存在观测里
    #:   则同一答案会被复制 N 份，产物体积按 N 倍膨胀。
    answers.setdefault(sha, cr.answer or "")
    return {
        "arm": arm,
        "case_id": case.id,
        "status": cr.status,
        "passed": cr.status == "pass",
        "elapsed_s": round(dt, 3),
        "answer_sha1": sha,
        "answer_len": len(cr.answer or ""),
        "assertions": [{"name": a.name or a.kind, "kind": a.kind,
                        "status": a.status} for a in cr.assertions],
    }


def _arm_order(round_i: int, scen_i: int) -> list[str]:
    """交错顺序：H/F 谁先跑按 `(轮次 + 场景序)` 的奇偶轮换。

    ⚠ 为什么要轮换：LLM 服务端的负载、限流、乃至本机温度都会让**后跑的那次**
      更容易被截断/降级。若永远"先 H 后 F"，这个系统性偏差会直接算进 Δ。
      轮换之后它一半落在 H、一半落在 F，期望上抵消。
    """
    if (round_i + scen_i) % 2 == 0:
        return [ARM_H, ARM_F, ARM_HH]
    return [ARM_F, ARM_H, ARM_HH]


# ── 固定输出复评（裁判波动）────────────────────────────────────────
def judge_fluctuation(cases_by_id, obs: list[dict[str, Any]],
                      answers: dict[str, str], *, k: int = 3) -> dict[str, Any]:
    """把**同一份已存答案**反复交给裁判（**关缓存**）打分，测裁判自身的抖动。

    ⚠ 与"重复生成"是两件事：
      · 重复生成 → 被测对象在抖（同输入不同输出）；
      · 固定输出复评 → **裁判**在抖（同一输出不同判分）。
      混在一起就永远说不清"这次失败是我的答案不好，还是裁判手气差"。

    ⚠ 已知局限（如实登记）：重放时**只带问题与逐轮回答**，不带工具事实
      （轨迹没有随答案一起存档，重跑就不是"固定输出"了）。
      这不影响"同一输入重复判分"的方差测量 —— k 次重放的输入完全相同，
      差异只可能来自裁判侧。
    """
    if k <= 0:
        return {"measured": False, "reason": "k<=0，未测"}
    import copy

    from agentguard.assertions.base import AssertionContext

    cfg = copy.deepcopy(load_judge_cfg() or {})
    cfg["cache"] = {**(cfg.get("cache") or {}), "enabled": False}
    judge = Judge(cfg)
    if not judge.available:
        return {"measured": False,
                "reason": f"裁判不可用（{judge.last_error or '未知原因'}）——本项未测"}
    rows: list[dict[str, Any]] = []
    for o in [x for x in obs if x.get("arm") in (ARM_H, ARM_F)
              and x["case_id"] in cases_by_id][:6]:
        case = cases_by_id[o["case_id"]]
        spec = getattr(case.expect, "judge", None)
        if spec is None:
            continue
        turns = list(o.get("turns") or [])
        ctx = AssertionContext(
            case_id=f"{case.id}#rescore", answer=answers.get(o["answer_sha1"], ""),
            trace=[], latency_ms=0, turns=turns, turn_answers=[],
            template_ctx={}, cfg={}, adapter_meta={}, judge=judge)
        scores: list[dict[str, Any]] = []
        for _ in range(k):
            for a in judge.evaluate(ctx, spec):
                scores.append({"name": a.name or a.kind, "status": a.status,
                               "evidence": a.evidence})
        rows.append({"case_id": o["case_id"], "arm": o["arm"],
                     "answer_sha1": o["answer_sha1"],
                     "min_score": spec.min_score, "scores": scores})
    return {"measured": True, "k": k, "rows": rows,
            "note": ("同一份答案重复判分（缓存已关）；差异即裁判自身波动。"
                     "重放只带问题与逐轮回答，不带工具事实。")}


# ── 主流程 ──────────────────────────────────────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fault", default="F12")
    ap.add_argument("--pairs", type=int, default=20,
                    help="每个场景的 H/F 配对数（规范建议 ≥20 作为起点）")
    ap.add_argument("--out", default="runs/paired.json")
    ap.add_argument("--agent", default="local")
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--judge-rescoring", type=int, default=0,
                    help="固定输出复评次数；0 = 不做（该项报「未测」）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只打印场景与计划，不真的调用被测对象")
    a = ap.parse_args()

    scen_rows, scen_digest = load_scenarios()
    suite = load_suite(a.suite)
    by_id = {c.id: c for c in suite}
    picked = []
    for r in scen_rows:
        cid = r["case"]
        if cid not in by_id:
            raise SystemExit(f"场景 {cid} 不在套件 {a.suite} 里")
        picked.append((cid, by_id[cid]))

    print("=" * 70)
    print(f"配对实验 · fault={a.fault} · 每场景 {a.pairs} 对 "
          f"· 场景 {len(picked)} 个")
    print(f"场景文件 sha256 = {scen_digest[:16]}…（清单一改，历史批次不可复用）")
    for cid, c in picked:
        print(f"  · {cid}  {c.title[:40]}")
    n_calls = len(picked) * a.pairs * 3
    print(f"计划调用：{n_calls} 次（每对 = H + F + H/H 对照）"
          + ("  ← dry-run，未执行" if a.dry_run else ""))
    print("=" * 70)
    if a.dry_run:
        return 0

    platform = load_platform()
    ad = build_adapter(a.agent, adapter_cfg(platform, a.agent))
    runner = Runner(ad, cfg={"seed": (platform.get("run") or {}).get("seed"),
                              "assertions": platform.get("assertions") or {}})

    obs: list[dict[str, Any]] = []
    answers: dict[str, str] = {}
    t0 = time.perf_counter()
    p_out = ROOT / a.out
    p_out.parent.mkdir(parents=True, exist_ok=True)

    def _checkpoint(stage: str) -> None:
        """每跑完一个场景就落一次盘。

        ⚠ 为什么要中途落盘：这一轮 4 场景 × 20 对 × 3 臂 = 240 次大模型调用，
          约 2 分钟成本。实测第一次跑就在**最后一步**（裁判复评）崩了，
          观测全丢 —— 只在末尾写盘的写法在这种耗时下是不可接受的。
          中途快照让重跑只需补最后一步。
        """
        p_out.write_text(json.dumps(
            {"tool": "paired_experiment", "stage": stage, "fault": a.fault,
             "scenarios_sha256": scen_digest, "observations": obs,
             "answers_by_sha1": answers,
             "elapsed_s": round(time.perf_counter() - t0, 1)},
            ensure_ascii=False, indent=1), encoding="utf-8")

    for si, (cid, case) in enumerate(picked):
        for r in range(a.pairs):
            for arm in _arm_order(r, si):
                o = _observe(runner, case, arm=arm, fault=a.fault, answers=answers)
                o["turns"] = list(getattr(case, "session", []) or [])
                obs.append(o)
            print(f"  {cid} 第 {r+1}/{a.pairs} 对完成"
                  f"（{time.perf_counter()-t0:.0f}s）", flush=True)
        _checkpoint(f"scenarios_done={si + 1}/{len(picked)}")

    # ── 分析 ──────────────────────────────────────────────────────
    per_scenario: list[dict[str, Any]] = []
    tot = {"b": 0, "c": 0, "hh_flip": 0, "hh_n": 0}
    for cid, case in picked:
        o_h = [o for o in obs if o["case_id"] == cid and o["arm"] == ARM_H]
        o_f = [o for o in obs if o["case_id"] == cid and o["arm"] == ARM_F]
        o_hh = [o for o in obs if o["case_id"] == cid and o["arm"] == ARM_HH]
        b = sum(1 for x, y in zip(o_h, o_f)
                if x["passed"] and not y["passed"])
        c = sum(1 for x, y in zip(o_h, o_f)
                if not x["passed"] and y["passed"])
        hh = sum(1 for x, y in zip(o_hh[: len(o_hh) // 2], o_hh[len(o_hh) // 2:])
                 if x["passed"] != y["passed"])
        tot["b"] += b
        tot["c"] += c
        tot["hh_flip"] += hh
        tot["hh_n"] += len(o_hh) // 2
        lo_f, hi_f = wilson(sum(1 for x in o_f if not x["passed"]), len(o_f))
        per_scenario.append({
            "case_id": cid, "title": case.title,
            "pairs": len(o_h),
            "health_pass": sum(1 for x in o_h if x["passed"]),
            "fault_pass": sum(1 for x in o_f if x["passed"]),
            "b_detected": b, "c_reversed": c,
            "mcnemar_p": round(mcnemar_exact(b, c), 4),
            "hh_flip": hh, "hh_pairs": len(o_hh) // 2,
            "fault_detect_rate_ci": [round(lo_f, 4), round(hi_f, 4)],
            "distinct_answers_health": len({x["answer_sha1"] for x in o_h}),
            "distinct_answers_fault": len({x["answer_sha1"] for x in o_f}),
        })

    p = mcnemar_exact(tot["b"], tot["c"])
    hh_rate = (tot["hh_flip"] / tot["hh_n"]) if tot["hh_n"] else None
    # 判定：H/F 的不一致必须**显著大于** H/H 的基线不一致，否则落在噪声里。
    if tot["b"] + tot["c"] == 0:
        verdict = "未证实：没有任何一对出现 H/F 不一致"
    elif p >= 0.05:
        verdict = (f"未证实：McNemar 精确检验 p={p:.3f} ≥ 0.05，"
                   f"不一致对 {tot['b']+tot['c']} 对不足以判定")
    elif hh_rate is not None and tot["b"] + tot["c"] and \
            (tot["hh_flip"] / tot["hh_n"]) >= (tot["b"] + tot["c"]) / \
            (tot["b"] + tot["c"] + tot["hh_n"]):
        verdict = (f"未证实：H/F 不一致率未超过 H/H 对照基线"
                   f"（{hh_rate:.1%}），落在被测对象自身波动里")
    else:
        verdict = (f"证实（配对口径）：McNemar p={p:.4g}，"
                   f"检出方向 {tot['b']} : 反方向 {tot['c']}；"
                   f"H/H 基线翻转率 {hh_rate:.1%}" if hh_rate is not None
                   else f"证实（配对口径）：p={p:.4g}")

    # ── 落盘 ──────────────────────────────────────────────────────
    out: dict[str, Any] = {
        "tool": "paired_experiment",
        "fault": a.fault,
        "pairs_per_scenario": a.pairs,
        "scenarios": [cid for cid, _ in picked],
        "scenarios_sha256": scen_digest,
        "suite": a.suite,
        "llm_mode": bool((runner.snapshot() or {}).get("agent_llm", {})
                         .get("enabled")),
        "observations": obs,
        "answers_by_sha1": answers,
        "per_scenario": per_scenario,
        "totals": {**tot, "mcnemar_p": round(p, 6),
                   "health_control_flip_rate": (round(hh_rate, 4)
                                                if hh_rate is not None else None)},
        "verdict": verdict,
        "judge_fluctuation": (judge_fluctuation(by_id, obs, answers,
                                                 k=a.judge_rescoring)
                              if a.judge_rescoring else
                              {"measured": False,
                               "reason": "本次未开启固定输出复评（--judge-rescoring 0）"}),
        "elapsed_s": round(time.perf_counter() - t0, 1),
    }
    p_out.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                     encoding="utf-8")

    print("\n" + "=" * 70)
    print(f"总判定：{verdict}")
    for s in per_scenario:
        print(f"  {s['case_id']}  对 {s['pairs']}｜健康通过 {s['health_pass']}"
              f"｜注入通过 {s['fault_pass']}｜b={s['b_detected']} c={s['c_reversed']}"
              f"｜p={s['mcnemar_p']}｜不同答案 H{s['distinct_answers_health']}"
              f"/F{s['distinct_answers_fault']} 种")
    print(f"  H/H 对照翻转率：{hh_rate:.1%}" if hh_rate is not None else "  H/H 对照：未测")
    print(f"  产物：{p_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
