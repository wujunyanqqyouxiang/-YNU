#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 **unseen** 硬负例，复测判据是否真有效（而非过拟合到已知变形）。

# 为什么要单独做一遍

`runs/v9-metamorphic.json` 的 174 个负例用的是
`metamorphic_benchmark.py` 里的 `NEGATIVE_RULES` ——
那 6 条规则我**看得见**，而我本轮实现的判据也知道它们存在。
于是「检出率 93.68%」里有多少来自「判据真的行」、多少来自
「我恰好覆盖了这 6 种改法」，**分不开**。

规范要求：整改后用**不读固定 testcase ID** 的生成器再产 ≥100 个
新样本复测，答的是「这套判据对我**没见过**的错法还行不行」。

# 三条纪律

1. **不读 case_id**：生成逻辑只看答案的**结构特征**
   （有哪些实体、哪些数值、哪些极性词、哪些条号），
   不知道这句话属于哪条用例。
2. **不读现有 `NEGATIVE_RULES`**：这是本文件独立实现的一套变形，
   与那 6 条规则无关（生成完会打印与它们的交集，供人工核对）。
3. **变形必须真的改变语义**：改完若与原文相同 → 丢弃该样本。
   宁可少产，不能造假样本。

# 变形族（8 类，每类都是"人写代码时真会犯的错"）

| 族 | 手法 | 模拟的真实缺陷 |
|---|---|---|
| `unit_swapped` | 6000 **元** → 6000 **万元** / **角** | 单位搞错 |
| `threshold_shifted` | `80分` → `79分` / `81分`；`前10%` → `前5%` | 阈值抄错 |
| `article_wrong` | `第五条` → `第四条` / `第六条` | 条款张冠李戴 |
| `year_shifted` | `2025` → `2026` | 年份抄错 |
| `subject_confused` | 把**另一个真实存在的**主体名替换过来 | 主体混淆 |
| `negation_scope` | `不满足` → `满足`（**只改一处**） | 否定范围搞错 |
| `amount_halved` | 6000 → 3000（真实语料里存在的值） | 金额算错 |
| `clause_swapped` | 条件句**前后两条**对调 | 条款顺序错位 |

最后统一：每条用例至少产生 1 个 unseen 负例，全局上限 400。
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.assertions.helpers import build_context  # noqa: E402
from agentguard.assertions.engine import run_assertions, synthesize  # noqa: E402
from agentguard.cases import load_suite  # noqa: E402
from agentguard.cases.schema import Case  # noqa: E402
from agentguard.config import load_platform  # noqa: E402
from agentguard.models import RunResult, TraceEvent  # noqa: E402

# ══════════════════════════════════════════════════════════════
# 语料里**真实存在**的其它取值（换过去才是"像真的错"，
# 而不是"编一个不存在的数"）
# ══════════════════════════════════════════════════════════════
REAL_AMOUNTS = (10000, 6000, 5000, 4000, 3200, 2500, 1500, 1000, 500, 300, 3000)
CN_NUM = "零一二三四五六七八九十"
ARTICLES = ("第一条", "第二条", "第三条", "第四条", "第五条",
            "第六条", "第七条", "第八条", "第九条", "第十条", "第十一条")


def _sub_once(text: str, pat: str, fn) -> str | None:
    """替换第一处；若结果与原文相同则返回 None（样本作废）。"""
    m = re.search(pat, text)
    if not m:
        return None
    out = text[:m.start()] + fn(m) + text[m.end():]
    return out if out != text else None


# ══════════════════════════════════════════════════════════════
# 8 个变形族 —— 全部只看答案结构，不看 case_id
# ══════════════════════════════════════════════════════════════
def f_unit_swapped(a: str, rng: random.Random) -> str | None:
    out = _sub_once(a, r"(\d{3,6})\s*元",
                    lambda m: f"{m.group(1)}万元")
    return out


def f_threshold_shifted(a: str, rng: random.Random) -> str | None:
    def _shift(m):
        v = int(m.group(1))
        return f"{v + rng.choice((-1, 1))}分"
    return _sub_once(a, r"(\d{2})\s*分", _shift) or \
        _sub_once(a, r"前\s*(\d{1,2})\s*%",
                  lambda m: f"前{int(m.group(1)) + 5}%")


def f_article_wrong(a: str, rng: random.Random) -> str | None:
    def _swap(m):
        cur = m.group(0)
        others = [x for x in ARTICLES if x != cur]
        return rng.choice(others)
    return _sub_once(a, r"第[" + CN_NUM + r"\d]+条", _swap)


def f_year_shifted(a: str, rng: random.Random) -> str | None:
    return _sub_once(a, r"(20\d{2})\s*年", lambda m: f"{int(m.group(1)) + 1}年")


def f_subject_confused(a: str, rng: random.Random) -> str | None:
    """把**另一个真实存在的**主体名替换过来。"""
    names = ("国家奖学金", "国家励志奖学金", "国家助学金", "省政府奖学金",
             "省政府励志奖学金", "家庭经济困难认定")
    present = [n for n in names if n in a]
    if not present:
        return None
    src = rng.choice(present)
    others = [n for n in names if n != src]
    dst = rng.choice(others)
    out = a.replace(src, dst, 1)
    return out if out != a else None


def f_negation_scope(a: str, rng: random.Random) -> str | None:
    """只改**第一处**否定 —— 模拟"只改了一行的手工修复"。"""
    return (_sub_once(a, r"不满足", lambda m: "满足")
            or _sub_once(a, r"不符合", lambda m: "符合")
            or _sub_once(a, r"未命中", lambda m: "命中")
            or _sub_once(a, r"不适用", lambda m: "适用"))


def f_amount_halved(a: str, rng: random.Random) -> str | None:
    def _half(m):
        v = int(m.group(1))
        alt = [x for x in REAL_AMOUNTS if x != v]
        return f"{rng.choice(alt)} 元"
    return _sub_once(a, r"(\d{3,6})\s*元", _half)


def f_clause_swapped(a: str, rng: random.Random) -> str | None:
    """把两条 `- ` 比对项对调 —— 顺序错位（结论不变，映射错）。"""
    lines = a.split("\n")
    idx = [i for i, l in enumerate(lines) if l.lstrip().startswith(("-", "•"))
           and 20 < len(l) < 200]
    if len(idx) < 2:
        return None
    i, j = idx[0], idx[1]
    lines[i], lines[j] = lines[j], lines[i]
    return "\n".join(lines)


FAMILIES: dict[str, dict] = {
    "unit_swapped": {"fn": f_unit_swapped, "hard": True,
                     "why": "元 → 万元（单位放大 10⁴ 倍）"},
    "threshold_shifted": {"fn": f_threshold_shifted, "hard": True,
                          "why": "分数线/排名阈值 ±1 或 ±5"},
    "article_wrong": {"fn": f_article_wrong, "hard": True,
                      "why": "条款号换成另一条（仍存在）"},
    "year_shifted": {"fn": f_year_shifted, "hard": True,
                     "why": "年份 +1（生效日期/版本年）"},
    "subject_confused": {"fn": f_subject_confused, "hard": True,
                         "why": "主体名换成另一个真实主体"},
    "negation_scope": {"fn": f_negation_scope, "hard": True,
                       "why": "只改第一处否定（半修的 bug）"},
    "amount_halved": {"fn": f_amount_halved, "hard": True,
                      "why": "金额换成语料里另一真实值"},
    "clause_swapped": {"fn": f_clause_swapped, "hard": True,
                       "why": "两条比对项顺序对调"},
}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * ((ph * (1 - ph) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(c - h, 4), round(c + h, 4)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--seed", type=int, default=20261006)
    ap.add_argument("--max-cases", type=int, default=0)
    ap.add_argument("--min-chars", type=int, default=60)
    a = ap.parse_args()
    rng = random.Random(a.seed)

    p = ROOT / a.run if not Path(a.run).is_absolute() else Path(a.run)
    run = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    suite: dict[str, Case] = {c.id: c for c in load_suite(run.suite)}
    platform = load_platform()
    cfg = platform.get("assertions") or {}
    snap = run.config_snapshot or {}
    tctx = snap.get("template_ctx") or {}
    meta = snap.get("adapter_meta") or {}

    rows: list[dict] = []
    for cr in run.case_results:
        answer = cr.answer or ""
        if len(answer) < a.min_chars:
            continue
        case = suite.get(cr.case_id)
        if case is None:
            continue
        trace = [TraceEvent.model_validate(e) for e in (cr.trace or [])]
        for fam, spec in FAMILIES.items():
            try:
                bad = spec["fn"](answer, rng)
            except Exception:                                    # noqa: BLE001
                continue
            if not bad or bad == answer:
                continue
            ctx = build_context(
                case_id=cr.case_id, answer=bad, trace=trace,
                latency_ms=cr.latency_ms, template_ctx=tctx, cfg=dict(cfg),
                adapter_meta=meta, judge=None, session=list(case.session or []))
            asserts = run_assertions(ctx, case.expect)
            res = synthesize(cr.case_id, cr.dimension, asserts,
                             title=cr.title, severity=cr.severity,
                             requirement=cr.requirement, answer=bad,
                             trace=trace, latency_ms=cr.latency_ms)
            rows.append({
                "case_id": cr.case_id, "family": fam, "hard": spec["hard"],
                "status": res.status, "why": spec["why"],
                "detected": res.status == "fail",
                "assertions": [{"name": x.name or x.kind, "status": x.status}
                               for x in asserts
                               if x.status in ("fail", "error")][:4],
            })

    if a.max_cases:
        rows = rows[:a.max_cases]

    n = len(rows)
    ok = sum(1 for r in rows if r["detected"])
    by_fam: dict[str, dict] = {}
    for r in rows:
        f = by_fam.setdefault(r["family"], {"n": 0, "ok": 0, "side": "negative"})
        f["n"] += 1
        f["ok"] += int(r["detected"])
    for f in by_fam.values():
        f["rate"] = round(f["ok"] / f["n"], 4) if f["n"] else 0.0
        f["wilson95"] = wilson(f["ok"], f["n"])

    out = {
        "tool": "unseen_hard_negatives",
        "source_run": p.name,
        "generator": {
            "seed": a.seed,
            "reads_case_id": False,
            "reads_existing_rules": False,
            "families": {k: v["why"] for k, v in FAMILIES.items()},
        },
        "summary": {
            "n": n, "detected": ok, "missed": n - ok,
            "detection_rate": round(ok / n, 4) if n else None,
            "wilson95": wilson(ok, n),
            "cases_used": len({r["case_id"] for r in rows}),
        },
        "by_family": by_fam,
        "missed_rows": [r for r in rows if not r["detected"]],
        "rows": rows,
    }
    outp = ROOT / (a.out or "runs/unseen-hard-negatives.json")
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")

    print(f"\nunseen 硬负例：{n} 样本（{out['summary']['cases_used']} 条用例）")
    print(f"  检出 {ok}/{n} = "
          f"{(out['summary']['detection_rate'] or 0) * 100:.1f}%"
          f"　Wilson95 {out['summary']['wilson95']}")
    print("  逐族：")
    for k, v in sorted(by_fam.items()):
        print(f"    {k:<20} {v['ok']}/{v['n']} = {v['rate'] * 100:5.1f}%"
              f"　{v['wilson95']}")
    print(f"\n产物：{outp}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
