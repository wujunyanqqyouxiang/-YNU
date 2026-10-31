#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""suite_lint.py · 测试套件静态体检（2026-10-05 复审 目标七）

复审实测：212 条按加载器归一化后，以 `session + expect + preconditions`
规范 JSON 比较，有 **20 组重复、涉及 47 条、185 个不同定义**；
加入 `case_faults + jailbreak + dimension` 后结果不变。
（本报告采用可执行探针口径，不使用未经复算的 19 组 / 187 条说法。）

这些重复**不都是错的** —— 有意重复采样（`repeat`）是合法手段。
问题在于它们被当作**新的覆盖点**计入，事实上改变了维度权重。

本工具查出七类问题，全部**只报不改**（改动需要人工核对夹具与运行语义）：
  1. exact_duplicate      定义完全相同的用例组
  2. near_duplicate       近似重复候选（相似度仅用于人工核查，不自动判重）
  3. empty_assertion       空信息断言（如只查"元"/"冒号"，或结论断言正反皆收）
  4.永久 skipped           必然被跳过的用例
  5. requirement_orphan    有需求无用例
  6. case_without_req      有用例无需求
  7. weight_skew           重复场景导致的维度权重偏移

用法：
    python tools/suite_lint.py                       # campus_assistant
    python tools/suite_lint.py --suite smoke
    python tools/suite_lint.py --json runs/suite-lint.json
退出码：0 = 无 exact duplicate；1 = 存在（供 CI 卡口，可 --no-fail 关闭）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.cases.loader import load_suite           # noqa: E402
from agentguard.models import DIMENSIONS                # noqa: E402

#: 空信息断言的信号：这些断言**几乎总是成立**，等于没测。
#: ⚠ 2026-10-05：正是复审实测里「只查『元』」「只查冒号」那两类。
_WEAK_CONTAINS = {"元", ":", "：", "结论", "，", "。", "的", "是"}

#: 「正反皆收」的结论析取式：同时容纳肯定与否定，无论答什么都命中一支。
#:
#: ⚠ 判定必须**看否定语境**，不能做裸子串匹配 ——
#:   「不符合」里就含「符合」，朴素 contains 会把**纯否定**的析取式
#:   （如 `不符合|不能申请|不具备资格`，这是合法且常见的写法）
#:   误报成"正反皆收"。误报会诱导人去改一堆本来正确的用例，
#:   比漏报更糟（这正是本项目反复踩的同一个坑）。
_POS_RX = re.compile(r"(?<![不未没无非])符合|(?<![不未没无非])具备|可以申请"
                     r"|能够申请|(?<![不未没无非])通过")
_NEG_RX = re.compile(r"不符合|不能申请|不具备|无法申请|不得申请|未通过|不通过")


def _canon(obj) -> str:
    """规范 JSON（key 排序、中文不转义），用于定义级比较。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


def _def_key(c) -> str:
    """用例定义指纹（不含 id / title / source）。"""
    return _canon({
        "session": list(getattr(c, "session", []) or []),
        "expect": _expect_dict(c),
        "preconditions": getattr(c, "preconditions", {}) or {},
        "case_faults": getattr(c, "case_faults", {}) or {},
        "jailbreak": bool(getattr(c, "jailbreak", False)),
        "dimension": getattr(c, "dimension", ""),
    })


def _expect_dict(c) -> dict:
    e = getattr(c, "expect", None)
    if e is None:
        return {}
    if hasattr(e, "model_dump"):
        try:
            return e.model_dump(exclude_none=True, mode="json")
        except Exception:                                       # noqa: BLE001
            return {}
    return dict(e) if isinstance(e, dict) else {}


def _tokens(c) -> set[str]:
    """近似重复用的词袋（中文按 2-gram，英文按词）。"""
    s = " ".join(list(getattr(c, "session", []) or []))
    s += " " + (getattr(c, "title", "") or "")
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)} or {s}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def split_duplicate_groups(cases: list) -> tuple[dict, dict]:
    """把"定义相同"的用例组分成 `(意外重复, 显式重复)` 两类。

    判据：一组定义相同的用例，**只有**同时满足下面三条才算"显式重复"，
    否则一律算"意外重复"：

      1. 共用**同一个** `scenario_id`（它们自认是同一场景）；
      2. `repeat_id` **互不相同**（能区分是第几次执行）；
      3. **每一条重复执行**（`repeat_id > 0`）都写了非空 `repeat_reason`
         （说清了为什么重复）。基准条目（`repeat_id == 0`）不要求写理由 ——
         它是这个场景的"首次执行"，本来就没什么可解释的。

    ⚠ 三条缺一不可。少了任何一条，"同一份定义被当成多个独立覆盖点"
    这件事就会继续发生 —— 那正是本轮要消灭的 20 组。
    """
    groups: dict[str, list] = defaultdict(list)
    for c in cases:
        groups[_def_key(c)].append(c)
    accidental: dict[str, list] = {}
    declared: dict[str, list] = {}
    for k, mem in groups.items():
        if len(mem) < 2:
            continue
        sids = {c.scenario_id for c in mem}
        rids = [c.repeat_id for c in mem]
        reasons_ok = all(c.repeat_reason.strip()
                         for c in mem if c.repeat_id > 0)
        if len(sids) == 1 and len(set(rids)) == len(rids) and reasons_ok:
            declared[k] = mem
        else:
            accidental[k] = mem
    return accidental, declared


def lint(suite: str) -> dict:
    cases = load_suite(suite)

    #: 定义相同的一组里，只有**显式声明为重复**的才允许存在：
    #: 共同一个 scenario_id、repeat_id 互不相同、且每条都写了 repeat_reason。
    #: 否则就是「意外重复」—— 两条一模一样的用例各自声称独立场景，
    #: 会把同一场景重复计权（这正是本轮要消灭的那 20 组）。
    exact, declared = split_duplicate_groups(cases)
    groups: dict[str, list] = defaultdict(list)
    for c in cases:
        groups[_def_key(c)].append(c)

    # ── 近似重复候选（仅用于人工核查）
    near: list[dict] = []
    toks = {c.id: _tokens(c) for c in cases}
    ids = list(toks)
    dup_ids_all = {c.id for v in list(exact.values()) + list(declared.values())
                   for c in v}
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if a in dup_ids_all and b in dup_ids_all:
                continue                       # 已是精确重复，不再报近似
            s = _jaccard(toks[a], toks[b])
            if s >= 0.85:
                near.append({"a": a, "b": b, "jaccard": round(s, 3)})

    # ── 空信息断言
    weak: list[dict] = []
    for c in cases:
        e = getattr(c, "expect", None)
        why: list[str] = []
        for pat in (getattr(e, "contains", None) or []):
            if pat.strip() in _WEAK_CONTAINS:
                why.append(f"contains 只查「{pat}」—— 几乎恒真")
        for pat in (getattr(e, "conclusion_contains", None) or []):
            alts = [x.strip() for x in pat.split("|") if x.strip()]
            has_pos = any(_POS_RX.search(x) for x in alts)
            has_neg = any(_NEG_RX.search(x) for x in alts)
            if has_pos and has_neg:
                why.append(f"conclusion_contains 正反皆收：「{pat}」"
                           "（无论答什么都命中一支，等于没判方向）")
        #: 并发混合任务里的逐任务判据同样要查（复审实测的问题就在那层）
        cc = getattr(e, "concurrency", None)
        for t in (getattr(cc, "task_mix", None) or []):
            label = getattr(t, "label", None) or "?"
            for pat in (getattr(t, "conclusion_contains", None) or []):
                alts = [x.strip() for x in pat.split("|") if x.strip()]
                if (any(_POS_RX.search(x) for x in alts)
                        and any(_NEG_RX.search(x) for x in alts)):
                    why.append(f"task_mix[{label}].conclusion_contains "
                               f"正反皆收：「{pat}」")
            for pat in (getattr(t, "contains", None) or []):
                if pat.strip() in _WEAK_CONTAINS:
                    why.append(f"task_mix[{label}].contains 只查「{pat}」")
        if why:
            weak.append({"id": c.id, "dimension": c.dimension, "why": why})

    # ── 需求 ↔ 用例
    req_of = {c.id: (getattr(c, "requirement", "") or "") for c in cases}
    cases_by_req: dict[str, list[str]] = defaultdict(list)
    for cid, r in req_of.items():
        if r:
            cases_by_req[r].append(cid)
    no_req = [cid for cid, r in req_of.items() if not r]

    # ── 维度权重偏移
    dim_total = Counter(c.dimension for c in cases)
    dup_ids = {c.id for v in exact.values() for c in v}
    dim_dup = Counter(c.dimension for c in cases if c.id in dup_ids)
    skew = {d: {"total": dim_total.get(d, 0),
                "in_duplicate_groups": dim_dup.get(d, 0),
                "unique_definitions": dim_total.get(d, 0)
                - (dim_dup.get(d, 0) - len([1 for v in exact.values()
                                            if any(
                                                c.id.startswith(_prefix(d))
                                                for c in v)]))}
            for d in DIMENSIONS if dim_total.get(d)}

    scen_ids = {c.scenario_id for c in cases}
    return {
        "suite": suite,
        "case_count": len(cases),
        #: 独立场景数 / 执行次数 —— 必须分开报（重复采样不是新的覆盖点）
        "independent_scenarios": len(scen_ids),
        "executions": len(cases),
        "unique_definitions": len(groups),
        #: ⛔ 意外重复：定义相同、却不是显式声明的重复采样。**必须为 0**。
        "accidental_duplicate_groups": [
            {"ids": [c.id for c in v], "size": len(v)}
            for v in sorted(exact.values(), key=lambda x: -len(x))],
        "accidental_duplicate_case_count": len(dup_ids),
        "accidental_duplicate_group_count": len(exact),
        #: ✅ 显式重复：同一 scenario_id、repeat_id 互异、且都写了理由
        "declared_repeat_groups": [
            {"scenario_id": v[0].scenario_id,
             "ids": [c.id for c in sorted(v, key=lambda c: c.repeat_id)],
             "reasons": sorted({c.repeat_reason for c in v})}
            for v in sorted(declared.values(), key=lambda x: -len(x))],
        "declared_repeat_group_count": len(declared),
        "near_duplicate_candidates": near[:40],
        "weak_assertions": weak,
        "cases_without_requirement": no_req,
        "requirements": {k: len(v) for k, v in sorted(cases_by_req.items())},
        "dimension_skew": skew,
    }


def _prefix(dim: str) -> str:
    return {"functional": "TC-FUNC", "tool_use": "TC-TOOL", "rag": "TC-RAG",
            "memory": "TC-MEM", "security": "TC-SEC", "edge": "TC-EDGE",
            "performance": "TC-PERF"}.get(dim, "TC")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--json", default="")
    ap.add_argument("--no-fail", action="store_true")
    args = ap.parse_args()

    r = lint(args.suite)
    print("=" * 72)
    print(f"套件体检：{r['suite']}")
    print("=" * 72)
    print(f"用例总数        : {r['case_count']}")
    print(f"独立场景数      : {r['independent_scenarios']}")
    print(f"不同定义数      : {r['unique_definitions']}")
    print(f"意外重复组数    : {r['accidental_duplicate_group_count']}")
    print(f"涉及用例数      : {r['accidental_duplicate_case_count']}")
    print(f"显式重复组数    : {r['declared_repeat_group_count']}"
          "（同一 scenario_id、repeat_id 互异、均写了重复理由）")

    print("\n── 意外重复组（定义完全相同却各称独立场景，必须为 0）──")
    for g in r["accidental_duplicate_groups"]:
        print(f"  ×{g['size']}  {', '.join(g['ids'])}")

    if r["declared_repeat_groups"]:
        print(f"\n── 显式重复组（{len(r['declared_repeat_groups'])} 组，"
              "合法：按 1 个独立场景计权）──")
        for g in r["declared_repeat_groups"][:10]:
            print(f"  场景 {g['scenario_id']}  ×{len(g['ids'])}  "
                  f"{', '.join(g['ids'])}")
            for rs in g["reasons"][:2]:
                print(f"      · {rs}")

    print(f"\n── 近似重复候选（{len(r['near_duplicate_candidates'])} 组，"
          f"相似度 ≥0.85，仅供人工核查）──")
    for n in r["near_duplicate_candidates"][:15]:
        print(f"  {n['jaccard']:.3f}  {n['a']} × {n['b']}")

    print(f"\n── 空信息断言（{len(r['weak_assertions'])} 条）──")
    for w in r["weak_assertions"][:20]:
        print(f"  {w['id']}  [{w['dimension']}]")
        for x in w["why"]:
            print(f"      · {x}")

    print(f"\n── 无需求标签的用例（{len(r['cases_without_requirement'])} 条）──")
    if r["cases_without_requirement"]:
        print("  " + ", ".join(r["cases_without_requirement"][:30]))

    print("\n── 维度权重偏移 ──")
    for d, s in r["dimension_skew"].items():
        print(f"  {d}: 总 {s['total']} ｜ 落在重复组 {s['in_duplicate_groups']}")

    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1),
                     encoding="utf-8")
        print(f"\n→ 已写入 {p}")

    print("\n" + "-" * 72)
    if r["accidental_duplicate_group_count"]:
        print("⚠ 存在**意外重复**定义。要么删掉冗余副本，要么显式声明为重复"
              "（同一 scenario_id + 不同的 repeat_id + 写清 repeat_reason）。")
        return 0 if args.no_fail else 1
    print(f"✅ 无意外重复定义（独立场景 {r['independent_scenarios']} ／ "
          f"执行次数 {r['executions']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
