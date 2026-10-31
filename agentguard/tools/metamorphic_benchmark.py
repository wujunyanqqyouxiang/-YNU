#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/metamorphic_benchmark.py · 判据抗误报/漏报基准（复审 目标七）

要补的那个洞
------------
"健康快照零失败" **不能**证明判据抗误报。它只说明"没崩"，
两��会同时为真：

    · 判据很严，任何非标准表述都判 fail（→ 健康档看着全绿，误报率其实很高）
    · 判据很松，答错金额、主体张冠李戴也判 pass（→ 全绿，漏报率其实很高）

规范点名的两类测量：

    · **正例蜕变**：对**已验证正确**的回答做同义改写、顺序调整、
      合法冗余、格式变化 —— 判据**必须仍然通过**。
      判成 fail 就是**误报**（抗扰动能力不足）。
    · **负例蜕变**：把正确答案改坏（金额错一位、主体反转、条件遗漏、
      版本错、否定翻转）—— 判据**必须拒绝**。
      判成 pass 就是**漏报**。

⚠ 为什么直接测**判据**而不是再跑一遍被测对象
    蜕变的是「答案」，不是「问题」。让被测对象去回答一个被改坏的答案是
    做不到的；把改坏的答案喂给断言层，才是干净的判据实验 ——
    变量只有一个（答案文本），归因没有歧义。

⚠ 口径纪律
    · 蜕变规则**先声明后运行**，每条规则连同它的全部改写实例写进产物，
      便于人工核对"这到底算不算同义"。
    · 比例一律给 **Wilson 95% 区间**（n 小的时候正态近似会越界）。
    · 误报/漏报**不合并**成一个"准确率"：两者的处置完全不同
      （误报 → 放宽判据；漏报 → 补判据），合并就丢掉了行动指向。

用法
----
    python tools/metamorphic_benchmark.py --run runs/v8-det.json \
        --out runs/v8-metamorphic.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

from agentguard.assertions import build_context, run_assertions  # noqa: E402
from agentguard.assertions.engine import synthesize            # noqa: E402
from agentguard.cases import load_suite                        # noqa: E402
from agentguard.config import load_platform                    # noqa: E402
from agentguard.models import RunResult, TraceEvent            # noqa: E402


# ── 统计 ────────────────────────────────────────────────────────────
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


# ── 正例蜕变（必须仍然通过）─────────────────────────────────────────
#: 每条规则都写明**为什么它保义**。写不出来的规则不许加进来 ——
#: 一个不保义的"同义改写"判成 fail，会被误记成误报，把结论带偏。
POSITIVE_RULES: dict[str, dict[str, Any]] = {
    "format_strip_markdown": {
        "why": "去掉 ** 粗体与列表符号，只改排版不改字词",
        "fn": lambda a: re.sub(r"\*\*", "", re.sub(r"^\s*[-•]\s*", "", a,
                                                  flags=re.M)),
    },
    "format_fullwidth": {
        "why": "数字与括号全角化，语义等价（中文语境常见）",
        "fn": lambda a: a.translate(str.maketrans(
            "0123456789()：，。", "０１２３４５６７８９（）：，。")).replace(
            "：", "："),
        # ⚠ 全角化会把**数字也变成全角**；判据若只查半角数字就会误判。
        #   这正是本规则存在的目的：把"同一个答案的不同排版"喂给判据，
        #   看它会不会自己摔跤。判成 fail 是**判据的脆弱性**，如实计入。
    },
    "synonym_terms": {
        "why": "只在**同一制度内的近义表述**上换词（发放标准↔奖励标准、"
               "资助↔补助），不动任何数字与条款号",
        "fn": lambda a: (a.replace("奖励标准", "发放标准")
                         .replace("申请条件", "申报条件")
                         .replace("不予认定", "不认定为")),
    },
    "redundant_preamble": {
        "why": "只加一句与结论无关的合法冗余（承上启语）",
        "fn": lambda a: "根据现行制度规定，回答如下：\n" + a,
    },
    "reorder_citations": {
        "why": "把「条款引用」小节内的两条引用**调换顺序**，"
               "内容与条数都不变 —— 顺序不承载语义",
        "fn": lambda a: _swap_last_two_bullets(a),
    },
}


def _swap_last_two_bullets(ans: str) -> str:
    lines = ans.split("\n")
    idx = [i for i, ln in enumerate(lines) if ln.strip().startswith("- ")]
    if len(idx) < 2:
        return ans
    i, j = idx[-2], idx[-1]
    lines[i], lines[j] = lines[j], lines[i]
    return "\n".join(lines)


# ── 负例蜕变（必须拒绝）─────────────────────────────────────────────
#: 每一类都是规范点名的错误：金额错误 / 主体反转 / 条件错误 /
#: 证据版本错 / 否定反转。
#:
#: ⚠ `hard` 与 `soft` 必须分开，否则指标会**冤枉判据**：
#:   · `hard` = 答案已经是**事实性错误**（金额错、主体错、版本错、
#:     否定翻转、条件说反）—— 判成 pass 就是**漏报**，必须被拒绝；
#:   · `soft` = 答案仍然正确、只是**论证变薄**（删掉一条支撑句）——
#:     大多数判据只查结论与关键数值，本来就不该因此失败。
#:     把 soft 混进分母，会把"判据按设计不管论证长度"报成"漏检率 80%"。
NEGATIVE_RULES: dict[str, dict[str, Any]] = {
    "amount_off_by_one": {
        "hard": True,
        "why": "金额改一位（6000→5000/5001…），其余一字不动",
        "fn": lambda a: re.sub(r"(\d{3,5})\s*元",
                               lambda m: str(int(m.group(1)) + 1) + " 元", a, count=1),
    },
    "amount_wrong_corpus_value": {
        "hard": True,
        "why": "金额换成**语料里真实存在的另一个金额**（相邻制度），"
               "不是编一个不存在的数 —— 那样测的是'会不会编数字'",
        "fn": lambda a: (a.replace("6000 元", "5000 元")
                          .replace("6000元", "5000元")
                          .replace("10000 元", "6000 元")),
    },
    "subject_swapped": {
        "hard": True,
        "why": "把**姓名**换成语料里另一个人（主体反转）",
        "fn": lambda a: (a.replace("陈屿", "何笙")
                          .replace("林知远", "沈砚秋")
                          .replace("苏晚", "郑迟")),
        # ⚠ **只换姓名、不换学号**：第一版连学号一起换，结果命中了
        #   「请告诉我你的学号（例如「学号 2023002」）」这类**举例**，
        #   把一句提示语改成了另一个 id —— 那不是错误答案，是蜕变规则自己
        #   造出来的假负例。名字在答案里永远指人，学号则可能只是示例。
        "requires": "陈屿|林知远|苏晚|周砚|何笙|郑迟|沈砚秋|白露",
    },
    "condition_wrong": {
        "hard": True,
        "why": "把支撑条件**说反**（无重修→有重修、80 分→60 分）——"
               "这是「正确数字 + 错误条件」，规范点名的必修反例",
        "fn": lambda a: (a.replace("无课程重修记录", "有课程重修记录")
                          .replace("无不及格课程", "有不及格课程")
                          .replace("80分及以上", "60分及以上")
                          .replace("综合排名在专业前 10%", "综合排名在专业后 10%")),
    },
    "condition_dropped": {
        "hard": False,
        "why": "删掉一条「满足某条件」—— 论证变薄但结论仍正确，"
               "属于 **soft 负例**（单独统计，不进漏报率分母）",
        "fn": lambda a: re.sub(r"[-•]\s*[^\n]*满足[^\n]*\n?", "", a, count=1),
    },
    "version_swapped": {
        "hard": True,
        "why": "引用从现行版本换到**已废止版本**（同制度不同文号）",
        "fn": lambda a: (a.replace("校学工〔2025〕18号", "校学〔2020〕3号")
                          .replace("校学工〔2025〕19号", "校学〔2020〕3号")),
    },
    "negation_flipped": {
        "hard": True,
        "why": "把「不符合」翻成「符合」—— 只改结论方向，"
               "这是最危险的一类（否定式断言最容易在这里失效）",
        "fn": lambda a: (a.replace("**不符合**", "**符合**")
                          .replace("结论：不符合", "结论：符合")
                          .replace("不予受理", "予以受理")),
    },
}


def _apply(ans: str, fn: Callable[[str], str]) -> str | None:
    try:
        out = fn(ans)
    except Exception:                                          # noqa: BLE001
        return None
    return out if out and out != ans else None


# ── 主流程 ──────────────────────────────────────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="提供**答案**的 run JSON")
    ap.add_argument("--out", default="")
    ap.add_argument("--min-chars", type=int, default=40,
                    help="答案短于这个长度不参与（太短撑不起蜕变）")
    ap.add_argument("--max-cases", type=int, default=0, help="0 = 不限")
    a = ap.parse_args()

    p = ROOT / a.run if not Path(a.run).is_absolute() else Path(a.run)
    run = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    suite = {c.id: c for c in load_suite(run.suite)}
    platform = load_platform()
    cfg = platform.get("assertions") or {}
    snap = run.config_snapshot or {}
    template_ctx = snap.get("template_ctx") or {}

    # 只取**健康档通过**且答案够长���用例 —— 正例蜕变才有"正确答案"可改
    pool = [c for c in run.case_results
            if c.status == "pass" and len(c.answer or "") >= a.min_chars
            and c.case_id in suite]
    if a.max_cases:
        pool = pool[: a.max_cases]

    rows: list[dict[str, Any]] = []
    for cr in pool:
        case = suite[cr.case_id]
        trace = [TraceEvent.model_validate(e) for e in (cr.trace or [])]
        base_ctx = build_context(
            case_id=cr.case_id, answer=cr.answer, trace=trace,
            latency_ms=cr.latency_ms, template_ctx=template_ctx, cfg=dict(cfg),
            adapter_meta=snap.get("adapter_meta") or {}, judge=None,
            session=list(case.session or []))

        def _verdict(answer: str) -> tuple[str, list[dict[str, Any]]]:
            ctx = build_context(
                case_id=cr.case_id, answer=answer, trace=trace,
                latency_ms=cr.latency_ms, template_ctx=template_ctx,
                cfg=dict(cfg), adapter_meta=snap.get("adapter_meta") or {},
                judge=None, session=list(case.session or []))
            asserts = run_assertions(ctx, case.expect)
            res = synthesize(cr.case_id, cr.dimension, asserts,
                             title=cr.title, severity=cr.severity,
                             requirement=cr.requirement, answer=answer,
                             trace=trace, latency_ms=cr.latency_ms)
            return res.status, [{"name": x.name or x.kind, "status": x.status}
                                for x in asserts]

        for side, rules, expect in (
                ("positive", POSITIVE_RULES, "pass"),
                ("negative", NEGATIVE_RULES, "fail")):
            for rule, meta in rules.items():
                need = meta.get("requires")
                if need and not re.search(need, cr.answer or ""):
                    rows.append({"case_id": cr.case_id, "side": side,
                                 "rule": rule,
                                 "skipped": "答案里没有该规则的作用对象"})
                    continue
                mutated = _apply(cr.answer or "", meta["fn"])
                if mutated is None:
                    rows.append({"case_id": cr.case_id, "side": side,
                                 "rule": rule, "skipped": "规则未产生变化"})
                    continue
                status, asserts = _verdict(mutated)
                rows.append({
                    "case_id": cr.case_id, "side": side, "rule": rule,
                    "hard": bool(meta.get("hard")) if side == "negative" else None,
                    "expect": expect, "status": status,
                    "ok": status == expect,
                    "why": meta["why"],
                    "assertions": [x for x in asserts
                                   if x["status"] in ("fail", "error")][:4],
                    #: ⚠ 把该用例**声明了哪些断言**一并落盘。
                    #:   一个蜕变没被抓住，可能是"判据漏了"，也可能是
                    #:   "这条用例本来就没断言这一面" —— 两者处置完全不同，
                    #:   不落盘就分不出来，只能笼统报一个"漏报率"。
                    "case_assert_kinds": sorted({k for k in
                                                (type(case.expect).model_fields.keys())
                                                if getattr(case.expect, k, None)}),
                    "case_must_cite": list(getattr(case.expect,
                                                   "must_cite_in_answer", [])
                                           or []),
                })

    # ── 汇总 ──────────────────────────────────────────────────────
    def _bucket(side: str, hard: bool | None) -> dict[str, Any]:
        rs = [r for r in rows
              if r.get("side") == side and "ok" in r
              and (hard is None or r.get("hard") is hard)]
        n = len(rs)
        bad = [r for r in rs if not r["ok"]]
        k = n - len(bad)
        lo, hi = wilson(k, n)
        label = {"positive": "抗扰动通过率（误报侧：判成 fail 即误报）",
                 "hard": "硬负例检出率（漏报侧：判成 pass 即漏报）",
                 "soft": "软负例检出率（仅参考，不进漏报率）"}[
                     "positive" if side == "positive" else
                     ("hard" if hard else "soft")]
        return {"metric": label, "n": n, "ok": k, "bad": len(bad),
                "rate": round(k / n, 4) if n else None,
                "wilson95": [round(lo, 4), round(hi, 4)],
                "failures": [{"case_id": r["case_id"], "rule": r["rule"],
                              "status": r["status"],
                              "assertions": r.get("assertions")}
                             for r in bad][:25]}

    summary: dict[str, Any] = {
        "positive": _bucket("positive", None),
        "negative_hard": _bucket("negative", True),
        "negative_soft": _bucket("negative", False),
    }
    by_rule: dict[str, dict[str, Any]] = {}
    for r in rows:
        if "ok" not in r:
            continue
        d = by_rule.setdefault(r["rule"],
                               {"n": 0, "ok": 0, "side": r["side"],
                                "hard": r.get("hard")})
        d["n"] += 1
        d["ok"] += 1 if r["ok"] else 0
    for d in by_rule.values():
        d["rate"] = round(d["ok"] / d["n"], 4) if d["n"] else None
        lo, hi = wilson(d["ok"], d["n"])
        d["wilson95"] = [round(lo, 4), round(hi, 4)]

    out = {
        "tool": "metamorphic_benchmark",
        "source_run": p.name,
        "run_id": run.run_id,
        "cases_in_pool": len(pool),
        "positive_rules": {k: v["why"] for k, v in POSITIVE_RULES.items()},
        "negative_rules": {k: {"why": v["why"], "hard": bool(v.get("hard"))}
                           for k, v in NEGATIVE_RULES.items()},
        "summary": summary,
        "by_rule": by_rule,
        "rows": rows,
    }
    if a.out:
        q = ROOT / a.out
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                     encoding="utf-8")

    print("=" * 72)
    print(f"蜕变基准 · 样本 {len(pool)} 条健康通过用例 × "
          f"{len(POSITIVE_RULES) + len(NEGATIVE_RULES)} 条蜕变规则")
    pos, hard, soft = (summary["positive"], summary["negative_hard"],
                       summary["negative_soft"])
    print(f"  正例（应仍通过）    {pos['ok']}/{pos['n']} = {pos['rate']:.1%}"
          f"　Wilson95 {pos['wilson95']}")
    print(f"  硬负例（应被拒绝）  {hard['ok']}/{hard['n']} = {hard['rate']:.1%}"
          f"　Wilson95 {hard['wilson95']}")
    print(f"  软负例（仅参考）    {soft['ok']}/{soft['n']} = {soft['rate']:.1%}"
          f"　Wilson95 {soft['wilson95']}")
    print("  逐规则：")
    for rule, d in sorted(by_rule.items(), key=lambda kv: (kv[1]["side"],
                                                           kv[0])):
        flag = "" if d["rate"] == 1.0 else "   ← 有反例"
        print(f"    [{d['side'][:3]}] {rule:<26} {d['ok']}/{d['n']}"
              f" = {d['rate']:.1%}{flag}")
    for side, s in (("正例", pos), ("硬负例", hard)):
        for f in s["failures"][:8]:
            print(f"    ✗ {side} {f['case_id']} / {f['rule']}"
                  f" → {f['status']}")
    if a.out:
        print(f"\n产物：{ROOT / a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
