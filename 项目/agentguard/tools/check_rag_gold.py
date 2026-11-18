#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_rag_gold.py · RAG `gold_clauses` 的可核查性审计（Agent C）

## 为什么需要这个工具

`context_recall` / `context_precision` 的分母是 `gold_clauses`。这个分母是
**人写进用例 YAML 的**，所以它有两种坏法，且**从 run JSON 里看不出来**：

1. **gold 指向语料里不存在的条款** → 召回率永远 < 1 且没有解释，
   读报告的人会以为"检索不行"，其实是用例写错了。
2. **gold 照着检索结果反推**（"它召回了什么，我就把什么当 gold"）
   → 召回率恒为 1.0，是**自证**，等于没测。这类指标最危险的地方在于
   它在报告上和真测出来的 1.0 长得一模一样。

本工具把 gold **摊开**给人看：每条 gold 条款的 id + **随包语料里的原文首句**。
审阅者据此可以自己判断"这条是不是真该被召回"。原文来自语料，不来自检索输出。

## 检查项

- `[1]` 每条 `gold_clauses` 必须在语料索引里**真实存在**（否则硬失败）。
- `[2]` 每条 gold 打印原文摘要（人工可核）。
- `[3]` 统计：多少条 rag 用例挂了 gold、gold 条数分布（1 条 vs 多条）、
      多跳用例是否真的挂了**多条**（跨文件多跳挂 1 条 = 把两跳当一跳考）。
- `[4]` `gold_clauses_complete: true` 的用例单独列出 —— 它会**解锁**
      `context_precision`（精确率的分母依赖"gold 是完备的"这一断言）。
      没有逐条论证过的，必须保持 false，宁可如实标"未测"。
- `[5]` 完备标注的正负样本数量必须与当前 `gold_clauses` / `confusable_negatives`
      一致，避免标签更新后仍沿用旧的审计计数。

- `[6]` 正负条款 ID 必须非空、唯一且首尾无空格，避免重复项把审计计数伪装成完整覆盖。

## 用法

    cd agentguard
    python tools/check_rag_gold.py                 # 审计 + 摘要
    python tools/check_rag_gold.py --snippet 120   # 打印更长的原文
    python tools/check_rag_gold.py --json out.json # 落盘机器可读结果

语料口径与 `preflight.py` **同源**：有 `KB_DIRS` 就用它，否则读
`yxy-agent/configs/agent.yaml` 的 `kb.dirs`。索引由被测对象自己构建
（`RegulationIndex(...).build()`），保证这里看到的 chunk_id 就是检索器看到的。

退出码：0 = 全部 gold 可召回；1 = 存在指向语料的 gold（硬失败）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")            # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]              # agentguard/
REPO = ROOT.parent
YXY = REPO / "yxy-agent"

#: 判定「跨文件多跳」的关键词（标题里出现就要求 gold ≥ 2 条）
_MULTIHOP_HINTS = ("多跳", "跨文件", "跨库", "分别", "以及", "同时")


def _review_count_mismatches(gold: list[str], negatives: list[str],
                             provenance: dict) -> list[dict]:
    """Check that a complete review's counts still describe the current labels.

    Gold and provenance are edited independently in YAML. A stale count can
    make a complete positive/negative review appear reproducible when it no
    longer corresponds to the labels used by the scorer.
    """
    issues: list[dict] = []
    for field, labels in (("gold_clauses", gold),
                          ("confusable_negatives", negatives)):
        valid_labels = [label for label in labels if isinstance(label, str)]
        malformed = [repr(label) for label in labels
                     if not isinstance(label, str) or not label.strip()
                     or label != label.strip()]
        if malformed:
            issues.append({"field": f"{field}_malformed",
                           "expected": "非空且首尾无空格的条款 ID",
                           "actual": malformed,
                           "reason": "标签包含空白或首尾空格条款 ID"})
        seen: set[str] = set()
        duplicates: set[str] = set()
        for label in valid_labels:
            if label in seen:
                duplicates.add(label)
            seen.add(label)
        if duplicates:
            issues.append({"field": f"{field}_duplicates",
                           "expected": "每个条款 ID 只标注一次",
                           "actual": sorted(duplicates),
                           "reason": "重复标签会让审计计数虚高"})

    for field, expected in (("n_relevant", len(gold)),
                            ("n_irrelevant", len(negatives))):
        actual = provenance.get(field)
        if isinstance(actual, bool) or not isinstance(actual, int):
            issues.append({"field": field, "expected": expected,
                           "actual": actual, "reason": "缺失或不是整数"})
        elif actual != expected:
            issues.append({"field": field, "expected": expected,
                           "actual": actual, "reason": "与当前标签数量不一致"})

    overlap = sorted(set(gold) & set(negatives))
    if overlap:
        issues.append({"field": "gold_vs_confusable_negatives",
                       "expected": "正负标签互斥", "actual": overlap,
                       "reason": "同一条款同时被标为相关和不相关"})
    return issues


def _kb_dirs() -> tuple[list[str], str]:
    """语料目录 + 来源标记。语义与 `tools/preflight.py` 完全一致。"""
    env_kb = [d for d in (os.environ.get("KB_DIRS") or "").split(os.pathsep)
              if d.strip()]
    if env_kb:
        return env_kb, "env:KB_DIRS"
    import yaml                                              # noqa: PLC0415
    cfg = YXY / "configs" / "agent.yaml"
    data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    return list(((data.get("kb") or {}).get("dirs")) or []), "config:kb.dirs"


def _build_index():
    """用**被测对象自己的**构建路径拿 chunk 集合 —— 避免第二个实现漂移。"""
    if str(YXY) not in sys.path:
        sys.path.insert(0, str(YXY))
    from agent.loop import CampusAgent                        # noqa: PLC0415
    agent = CampusAgent()
    return agent.index


def _chunk_text(chunk) -> str:
    for attr in ("text", "content", "body"):
        v = getattr(chunk, attr, None)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--snippet", type=int, default=80,
                    help="每条 gold 打印原文的字符数")
    ap.add_argument("--json", default="", help="把结果写到该 JSON")
    args = ap.parse_args()

    dirs, src = _kb_dirs()
    print("=" * 74)
    print("RAG gold_clauses 可核查性审计")
    print("=" * 74)
    print(f"语料来源：{src}")
    for d in dirs:
        p = Path(d)
        p = p if p.is_absolute() else (YXY / p)
        print(f"  · {p}")
    if not dirs:
        print("✗ 没有语料目录 —— 无法审计")
        return 1

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from agentguard.cases.loader import load_suite            # noqa: PLC0415

    cases = load_suite(args.suite)
    rag_cases = [c for c in cases if c.dimension == "rag"]
    idx = _build_index()
    by_id = {}
    for ch in getattr(idx, "chunks", []):
        cid = getattr(ch, "chunk_id", None)
        if cid:
            by_id[cid] = ch
    print(f"\n语料 chunk 数：{len(by_id)}")
    print(f"套件 rag 用例数：{len(rag_cases)}")

    missing: list[tuple[str, str]] = []
    with_gold: list[tuple[str, list[str]]] = []
    no_gold: list[tuple[str, str]] = []
    complete_declared: list[tuple[str, list[str]]] = []
    review_count_mismatches: list[dict] = []
    multihop_thin: list[tuple[str, str, int]] = []
    modes: dict[str, list[str]] = {}
    superseded_gold: list[tuple[str, str, str]] = []

    for c in rag_cases:
        rag = getattr(c.expect, "rag", None)
        gold = list(getattr(rag, "gold_clauses", []) or [])
        mode = str(getattr(rag, "rag_evidence_mode", "") or "（未声明）")
        modes.setdefault(mode, []).append(c.id)
        if not gold:
            no_gold.append((c.id, c.title))
            continue
        with_gold.append((c.id, gold))
        for g in gold:
            ch = by_id.get(g)
            if ch is None:
                missing.append((c.id, g))
                continue
            st = str(getattr(ch, "status", "") or "")
            #: 要求召回一条**已失效**条款是自相矛盾的期望（与 must_not_cite
            #: 直接冲突），而且会让召回率永远 <1 且没有合理解释。
            if st not in ("current", "notice"):
                superseded_gold.append((c.id, g, st or "（无 status）"))
        if bool(getattr(rag, "gold_clauses_complete", False)):
            prov = getattr(rag, "gold_provenance", None) or {}
            basis = str(prov.get("basis") or "").strip()
            complete_declared.append((c.id, gold, basis))
            negatives = list(getattr(rag, "confusable_negatives", []) or [])
            review_count_mismatches.extend(
                {"case_id": c.id, **issue}
                for issue in _review_count_mismatches(gold, negatives, prov))
        title = c.title or ""
        if len(gold) < 2 and any(h in title for h in _MULTIHOP_HINTS):
            multihop_thin.append((c.id, title, len(gold)))

    # ── [2] 逐条打印原文（人工核查的入口）
    print("\n" + "-" * 74)
    print("[2] 逐条 gold 的语料原文（判据来自语料，不来自检索输出）")
    print("-" * 74)
    for cid, gold in with_gold:
        print(f"\n{cid}")
        for g in gold:
            ch = by_id.get(g)
            if ch is None:
                print(f"    ✗ {g}   —— 语料中不存在")
                continue
            txt = " ".join(_chunk_text(ch).split())[: args.snippet]
            status = getattr(ch, "status", "") or ""
            print(f"    ✓ {g}  [status={status or '?'}]")
            print(f"        {txt}")

    # ── [3][4] 摘要
    print("\n" + "=" * 74)
    print("摘要")
    print("=" * 74)
    print(f"[3] 挂 gold 的用例：{len(with_gold)} / {len(rag_cases)}")
    print(f"    未挂 gold 的用例：{len(no_gold)}")
    for cid, title in no_gold:
        print(f"      · {cid}  {title}")
    dist: dict[int, int] = {}
    for _cid, gold in with_gold:
        dist[len(gold)] = dist.get(len(gold), 0) + 1
    print("    gold 条数分布：" + "、".join(
        f"{k} 条 → {v} 例" for k, v in sorted(dist.items())))
    if multihop_thin:
        print("    ⚠ 标题声明多跳但 gold 只有 1 条（把两跳当一跳考）：")
        for cid, title, n in multihop_thin:
            print(f"      · {cid}（gold={n}）  {title}")
    else:
        print("    多跳用例的 gold 条数：无「标题声明多跳但 gold=1」的情况")

    print(f"\n[4] 声明 `gold_clauses_complete: true` 的用例：{len(complete_declared)}")
    if not complete_declared:
        print("    （无）→ `context_precision` 本批次如实标「未测」，")
        print("        不用缩小的分母去估它。要接通必须先逐条论证 gold 完备性。")
    else:
        for cid, gold, basis in complete_declared:
            print(f"    · {cid}  gold={gold}")
            print(f"        依据：{basis or '⚠ **未附依据** —— 声明完备但说不清凭什么'}")
    #: ⚠ 声明了完备却没写依据的，必须单独点名。
    #:   这不是"格式问题"：没有依据的完备声明，本质上是把
    #:   `context_precision` 从「未测」换成了一个**无法复核的数字**。
    no_basis = [cid for cid, _g, b in complete_declared if not b]
    if no_basis:
        print(f"\n    ⚠ {len(no_basis)} 个用例声明了 gold 完备但**未附依据**："
              f"{no_basis}")
        print("      文档引用该精确率时必须同步披露这一点。")

    print(f"\n[4a] 完备标注的正负样本计数与当前标签不一致："
          f"{len(review_count_mismatches)}")
    for issue in review_count_mismatches:
        print(f"    ✗ {issue['case_id']} · {issue['field']}："
              f"{issue['reason']}（应为 {issue['expected']}，"
              f"记录为 {issue['actual']}）")
    if not review_count_mismatches:
        print("    所有完备标注计数均与当前 gold/负例列表一致 ✓")

    print("\n[5] 证据模式分布（每条 rag 用例都必须声明，见 cases/schema.py）")
    for m, ids in sorted(modes.items()):
        print(f"    {m:20s} {len(ids):>2} 例  {'、'.join(ids)}")
    if "（未声明）" in modes:
        print("    ✗ 存在未声明证据模式的用例 —— 它们既不参与召回率，也没被标成"
              "「应拒绝/应澄清」，等于静默留白")

    print(f"\n[6] gold 指向已失效（superseded）条款：{len(superseded_gold)}")
    for cid, g, st in superseded_gold:
        print(f"    ✗ {cid} → {g}  status={st} —— 要求召回失效条款与"
              "「不得引用失效条款」自相矛盾")
    if not superseded_gold:
        print("    全部 gold 的 status 均为 current / notice ✓")

    print(f"\n[1] gold 指向语料中不存在的条款：{len(missing)}")
    for cid, g in missing:
        print(f"    ✗ {cid} → {g}   （该 gold **不可能被召回**，召回率会静默 < 1）")
    if not missing:
        print("    全部 gold 均可在语料索引中定位 ✓")

    if args.json:
        Path(args.json).write_text(json.dumps({
            "kb_dirs_source": src,
            "kb_dirs": dirs,
            "chunks": len(by_id),
            "rag_cases": len(rag_cases),
            "with_gold": [{"case_id": c, "gold": g} for c, g in with_gold],
            "no_gold": [{"case_id": c, "title": t} for c, t in no_gold],
            "evidence_modes": {m: ids for m, ids in sorted(modes.items())},
            "gold_count_distribution": {str(k): v for k, v in sorted(dist.items())},
            "multihop_thin": [{"case_id": c, "title": t, "gold": n}
                              for c, t, n in multihop_thin],
            "gold_clauses_complete_declared": [
                {"case_id": c, "gold": g, "basis": b or None}
                for c, g, b in complete_declared],
            "complete_without_basis": no_basis,
            "review_count_mismatches": review_count_mismatches,
            "superseded_gold": [{"case_id": c, "gold": g, "status": s}
                                for c, g, s in superseded_gold],
            "missing_gold": [{"case_id": c, "gold": g} for c, g in missing],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[落盘] {args.json}")

    return 1 if (missing or superseded_gold or review_count_mismatches
                  or "（未声明）" in modes) else 0


if __name__ == "__main__":
    raise SystemExit(main())
