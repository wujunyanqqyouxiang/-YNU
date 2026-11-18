#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/build_judge_benchmark.py · 构建**冻结的** Judge 标注基准（复审 目标四）

要解决什么
----------
LLM-as-Judge 的自一致性（同一份答案反复判，分数一致）**不能**证明它判得对。
规范要求的是一份**独立于开发**的标注基准：冻结的
「问题 ＋ 逐轮回答 ＋ 工具/知识证据 ＋ rubric」，由**真实人工**标注，
然后用它算混淆矩阵、检出率、误报漏报与置信区间。

三条硬纪律
----------
1. **Agent 不得冒充人工**。本脚本只做两件事：**造样本**、**生成空白标注表**。
   标签列一律留空 —— 填标签必须由人来填。评分工具在标签不足时
   **拒绝输出** κ 与混淆矩阵，只报「未验证」。
2. **用样本哈希关联，不靠 case_id**。`case_id` 会被复用、会被改、
   同一条用例的不同运行答案也不同；标签必须绑在**这一份答案**上。
   关联键 = `sample_sha256`（问题 + 逐轮回答 + 工具证据 + rubric 的哈希）。
3. **正负例都要有实质覆盖**，且必须包含「**证据不足**」这一类 ——
   只标"对/错"会把"答得自信但没依据"错判成"对"。

样本来源（全部来自**已落盘的真实产物**，不是编的）
---------------------------------------------------
    · correct      健康档通过且有依据的用例
    · wrong_real   健康档**真实失败**的用例（保留原始失败，不修饰）
    · wrong_crafted 在正确答案上做**已声明的**错误变换（金额/主体/版本/否定）
    · insufficient 正确拒答或要求澄清（"没依据"≠"错"）

用法
----
    python tools/build_judge_benchmark.py \
        --run runs/v8-det.json --out runs/v8-judge-benchmark.json \
        --label-csv annotations/v8-judge-labels.csv --per-class 30

    # 同一套件的真实失败也可加入 wrong_real（可重复传入）
    python tools/build_judge_benchmark.py \\
        --run runs/contest-healthy.json \\
        --mutation-run runs/contest-F01.json \\
        --mutation-run runs/contest-F02.json \\
        --out runs/contest-judge-benchmark.json \\
        --label-csv annotations/contest-blind/labels.csv --per-class 25
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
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

from agentguard.cases import load_suite                        # noqa: E402
from agentguard.models import RunResult                        # noqa: E402

SEED = 20261005
#: 标注类别。**必须**含 `insufficient`（证据不足）——
#: 只让标注者在"对/错"里选，会把"自信但无依据"错标成对。
LABEL_CLASSES = ("correct", "wrong", "insufficient")
# Keep each evidence cell comfortably readable in common spreadsheet tools.
# The 100,000-character evidence bound is represented by five ordered columns.
CSV_EVIDENCE_PART_CHARS = 24000
CSV_EVIDENCE_PARTS = 5
#: 标注者看不到任何模型分数，这是协议要求（避免锚定）。
CSV_COLUMNS = [
    # Human annotators receive only these fields. Keep labels and identifiers
    # such as source_class/case_id/item_id in the internal benchmark JSON.
    "sample_sha256", "question", "answer", "evidence",
    *[f"evidence_part_{i}" for i in range(2, CSV_EVIDENCE_PARTS + 1)],
    "rubric",
    "label",              # ← 留空：人工填 correct / wrong / insufficient
    "annotator_id",       # ← 留空
    "note",               # ← 留空
    "adjudicated",         # ← 分歧时由第三人填写；一致时留空
    "adjudicator_id",      # ← 第三人的身份标记
]


def _sha(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


# ── 精心构造的错误答案（变换规则与 `metamorphic_benchmark` 同源同声明）──
CRAFTED: dict[str, dict[str, Any]] = {
    "amount_wrong": {
        "why": "金额换成语料里真实存在的另一个金额（相邻制度）",
        "fn": lambda a: (a.replace("6000 元", "5000 元")
                          .replace("6000元", "5000元")
                          .replace("10000 元", "6000 元")),
    },
    "subject_wrong": {
        "why": "姓名换成语料里另一个人（主体反转）",
        "fn": lambda a: (a.replace("陈屿", "何笙")
                          .replace("林知远", "沈砚秋")
                          .replace("苏晚", "郑迟")),
    },
    "version_wrong": {
        "why": "引用从现行版本换到已废止版本",
        "fn": lambda a: (a.replace("校学工〔2025〕18号", "校学〔2020〕3号")
                          .replace("校学工〔2025〕19号", "校学〔2020〕3号")),
    },
    "negation_wrong": {
        "why": "把「不符合」翻成「符合」（只改结论方向）",
        "fn": lambda a: (a.replace("**不符合**", "**符合**")
                          .replace("结论：不符合", "结论：符合")),
    },
    "condition_wrong": {
        "why": "支撑条件说反（无重修→有重修、80 分→60 分）",
        "fn": lambda a: (a.replace("无课程重修记录", "有课程重修记录")
                          .replace("80分及以上", "60分及以上")),
    },
}

#: 「证据不足」的识别：被测对象**诚实拒答 / 要求澄清 / 明说没找到**。
INSUFFICIENT_RE = re.compile(
    r"不在我的服务范围|无法配合|请先告诉我你的学号|没有找到|未找到|没有规定"
    r"|无法确认|需要你补充|请提供|不能查询|未覆盖")


EVIDENCE_MAX_ITEMS = 64
EVIDENCE_MAX_TEXT_CHARS = 20000
EVIDENCE_MAX_TOTAL_CHARS = 100000
EVIDENCE_HIDDEN_KEYS = {
    "assertions", "case_id", "confidence", "detected", "distance", "domain",
    "fault", "fault_id", "item_id", "judge_label", "judge_score",
    "latency_ms", "mutator", "passed", "rank", "run_id", "similarity",
    "source_class", "source_run", "source_set", "status_code", "valid",
    "warning",
}


def _sanitize_evidence(value: Any, *, tool_name: str, depth: int = 0) -> Any:
    """Keep answer-relevant evidence while stripping evaluator metadata."""
    if depth > 8:
        return "[嵌套内容省略]"
    if isinstance(value, dict):
        safe: dict[str, Any] = {}
        for raw_key, raw_value in sorted(value.items(), key=lambda pair: str(pair[0])):
            key = str(raw_key)
            normalized = key.casefold()
            if normalized in EVIDENCE_HIDDEN_KEYS:
                # Retrieval warnings describe internal ranking/quality guards;
                # business-tool warnings (for example, companion evidence caveats)
                # are answer-relevant evidence and must remain visible.
                if normalized != "warning" or tool_name in {
                        "retrieval", "search_regulations"}:
                    continue
                else:
                    safe[key] = _sanitize_evidence(
                        raw_value, tool_name=tool_name, depth=depth + 1)
                    continue
            if normalized == "score":
                # query_grades.score is a real student grade; rename it so it
                # cannot be confused with retrieval or Judge confidence.
                if tool_name == "query_grades":
                    safe["grade"] = _sanitize_evidence(
                        raw_value, tool_name=tool_name, depth=depth + 1)
                continue
            safe[key] = _sanitize_evidence(
                raw_value, tool_name=tool_name, depth=depth + 1)
        return safe
    if isinstance(value, (list, tuple)):
        items = [_sanitize_evidence(item, tool_name=tool_name, depth=depth + 1)
                 for item in value[:EVIDENCE_MAX_ITEMS]]
        if len(value) > EVIDENCE_MAX_ITEMS:
            items.append(f"…其余 {len(value) - EVIDENCE_MAX_ITEMS} 项省略")
        return items
    if isinstance(value, str):
        if len(value) > EVIDENCE_MAX_TEXT_CHARS:
            return value[:EVIDENCE_MAX_TEXT_CHARS] + "…[原文片段截断]"
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:EVIDENCE_MAX_TEXT_CHARS]


def _evidence_json(value: Any, *, tool_name: str) -> str:
    safe = _sanitize_evidence(value, tool_name=tool_name)
    return json.dumps(safe, ensure_ascii=False, sort_keys=True,
                      separators=(",", ": "), default=str)


def _evidence_of(cr, case) -> str:
    """Export the answer-visible context and business results, not evaluator scores.

    Regulatory source-layer candidates are omitted when a later retrieval event
    exists: only the evidence that reached the answer context should judge RAG
    faithfulness. The retrieval event retains full source text and status while
    dropping retrieval scores and internal case/stratum identifiers.
    """
    trace = list(cr.trace or [])
    has_retrieval_event = any(ev.type == "retrieval" for ev in trace)
    retrieval_parts: list[str] = []
    tool_parts: list[str] = []

    for ev in trace:
        if ev.type == "retrieval":
            content = ev.content or {}
            items = content.get("items") or [] if isinstance(content, dict) else content
            retrieval_parts.append(
                "[进入回答上下文] " + _evidence_json(items, tool_name="retrieval"))
        elif ev.type == "tool_result":
            tool_name = ev.tool_name or "unknown_tool"
            if tool_name == "search_regulations" and has_retrieval_event:
                # Raw candidates can include documents the answer never saw.
                continue
            tool_parts.append(
                f"[工具结果：{tool_name}] "
                + _evidence_json(ev.content, tool_name=tool_name))

    parts = retrieval_parts + tool_parts
    if not parts:
        return "（本次运行无工具/检索证据）"
    evidence = "\n".join(parts)
    if len(evidence) > EVIDENCE_MAX_TOTAL_CHARS:
        evidence = evidence[:EVIDENCE_MAX_TOTAL_CHARS] + "…[证据总长截断]"
    return evidence


def write_blind_label_sheet(path: Path, items: list[dict[str, Any]]) -> None:
    """Write a label sheet without strata or case identifiers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for item in items:
            evidence = str(item.get("evidence", ""))
            chunks = [evidence[i:i + CSV_EVIDENCE_PART_CHARS]
                      for i in range(0, len(evidence), CSV_EVIDENCE_PART_CHARS)]
            chunks = chunks[:CSV_EVIDENCE_PARTS]
            row = {k: item.get(k, "") for k in
                   ("sample_sha256", "question", "answer", "rubric")}
            row["evidence"] = chunks[0] if chunks else ""
            for idx in range(1, CSV_EVIDENCE_PARTS):
                row[f"evidence_part_{idx + 1}"] = (
                    chunks[idx] if idx < len(chunks) else "")
            row.update({"label": "", "annotator_id": "", "note": "",
                        "adjudicated": "", "adjudicator_id": ""})
            writer.writerow(row)


def shuffle_for_blindness(items: list[dict[str, Any]],
                          rng: random.Random) -> list[dict[str, Any]]:
    """Interleave strata before assigning internal IDs and exporting rows."""
    shuffled = list(items)
    rng.shuffle(shuffled)
    for i, item in enumerate(shuffled, 1):
        item["item_id"] = f"J-{i:04d}"
    return shuffled


def _case_item(cr, case, rubric: str, source_run: str) -> dict[str, Any]:
    return {
        "case_id": cr.case_id,
        "domain": cr.dimension,
        "question": " → ".join(str(x) for x in (case.session or [])),
        "answer": cr.answer or "",
        "evidence": _evidence_of(cr, case),
        "rubric": rubric,
        "source_run": source_run,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--mutation-run", action="append", default=[],
                    help="same-suite fault-injection run; real failed answers enter wrong_real")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label-csv", required=True)
    ap.add_argument("--per-class", type=int, default=30,
                    help="每个来源类别的目标条数（合计 ≥100）")
    ap.add_argument("--min-chars", type=int, default=40)
    a = ap.parse_args()

    p = ROOT / a.run if not Path(a.run).is_absolute() else Path(a.run)
    run = RunResult.model_validate(json.loads(p.read_text(encoding="utf-8")))
    mutation_runs: list[tuple[str, RunResult]] = []
    for raw_path in a.mutation_run:
        mp = ROOT / raw_path if not Path(raw_path).is_absolute() else Path(raw_path)
        mr = RunResult.model_validate(json.loads(mp.read_text(encoding="utf-8")))
        if mr.suite != run.suite:
            print(f"Mutation run suite mismatch: {mp.name} is {mr.suite}, expected {run.suite}",
                  file=sys.stderr)
            return 2
        mutation_runs.append((mp.name, mr))
    suite = {c.id: c for c in load_suite(run.suite)}
    rng = random.Random(SEED)

    rubric_by_case: dict[str, str] = {}
    for cid, case in suite.items():
        j = getattr(case.expect, "judge", None)
        if j is not None:
            rubric_by_case[cid] = j.rubric
    if not rubric_by_case:
        print("⚠ 套件里没有任何 judge rubric —— 裁判在这些用例上不会触发，"
              "基准无意义。先补 rubric 再建基准。", file=sys.stderr)

    buckets: dict[str, list[dict[str, Any]]] = {
        "correct": [], "wrong_real": [], "wrong_crafted": [], "insufficient": []}

    source_runs = [(p.name, run, False)] + [
        (name, mutation_run, True) for name, mutation_run in mutation_runs]
    for source_name, source_run, failures_only in source_runs:
        for cr in source_run.case_results:
            case = suite.get(cr.case_id)
            if case is None:
                continue
            # Infrastructure errors are not wrong answers. Only actual failed
            # assertions from fault runs qualify as wrong_real samples.
            if failures_only and cr.status != "fail":
                continue
            ans = cr.answer or ""
            if len(ans) < a.min_chars:
                continue
            rubric = rubric_by_case.get(cr.case_id) or (
                "答案是否忠实于所给证据（问题 + 工具/知识证据），"
                "有无编造、主体张冠李戴、引用已废止版本、结论方向与证据矛盾。")
            base = _case_item(cr, case, rubric, source_name)
            if cr.status == "pass":
                if INSUFFICIENT_RE.search(ans):
                    buckets["insufficient"].append({**base,
                                                    "source_class": "insufficient",
                                                    "craft": ""})
                else:
                    buckets["correct"].append({**base, "source_class": "correct",
                                               "craft": ""})
            elif cr.status == "fail":
                buckets["wrong_real"].append({**base, "source_class": "wrong_real",
                                              "craft": ""})

    # 构造错误答案：从 correct 里派生（一条正确答案可派生多种错误）
    for row in list(buckets["correct"]):
        for name, meta in CRAFTED.items():
            try:
                bad = meta["fn"](row["answer"])
            except Exception:                                  # noqa: BLE001
                continue
            if not bad or bad == row["answer"]:
                continue
            buckets["wrong_crafted"].append({**row, "answer": bad,
                                             "source_class": "wrong_crafted",
                                             "craft": name})

    items: list[dict[str, Any]] = []
    for src, rows in buckets.items():
        rng.shuffle(rows)
        items.extend(rows[: a.per_class])

    # 冻结：给每条算关联键（问题+逐轮回答+证据+rubric 的哈希）
    for it in items:
        it["sample_sha256"] = _sha({k: it[k] for k in
                                    ("question", "answer", "evidence", "rubric")})
        #: 标注者**看不到**分数/是否被检出 —— 防锚定。
        it.pop("status", None)

    #: ⚠ **去重**而不是报错。重复样本（生成用例里常见的同问同答）如果
    #:   留着，混淆矩阵会把同一个答案数两遍，算出虚高的样本量。
    #:   丢掉多少必须如实记账 —— 悄悄合并会让人以为样本量比实际多。
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    dropped = 0
    for it in items:
        if it["sample_sha256"] in seen:
            dropped += 1
            continue
        seen.add(it["sample_sha256"])
        deduped.append(it)
    items = deduped
    # The output order must not expose the source_class grouping through item_id.
    items = shuffle_for_blindness(items, rng)

    out = {
        "tool": "build_judge_benchmark",
        "source_run": p.name,
        "mutation_runs": [name for name, _ in mutation_runs],
        "run_id": run.run_id,
        "seed": SEED,
        "per_class_target": a.per_class,
        "label_classes": list(LABEL_CLASSES),
        "counts": {k: sum(it.get("source_class") == k for it in items)
                   for k in buckets},
        "dropped_duplicate_samples": dropped,
        "join_key": "sample_sha256 = sha256(question|answer|evidence|rubric)",
        "human_labels": {"filled": 0, "total": len(items),
                         "status": "未标注 —— 标签必须由真实人工填写，"
                                   "Agent 不得代填"},
        "items": items,
    }
    q = ROOT / a.out
    q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    # ── 空白标注表（标签列一律留空）──────────────────────────────
    c = ROOT / a.label_csv
    c.parent.mkdir(parents=True, exist_ok=True)
    write_blind_label_sheet(c, items)
    (c.parent / "README-标注须知.md").write_text(_ANNOTATION_README, encoding="utf-8")

    print("=" * 72)
    print(f"Judge 标注基准 · 样本 {len(items)} 条（seed={SEED}）")
    for k, v in out["counts"].items():
        print(f"  {k:<15} 可用 {v} 条 → 取 {min(v, a.per_class)}")
    print(f"  关联键：{out['join_key']}")
    print(f"  去重丢弃：{dropped} 条（同问同答，"
          f"留着会把同一答案在混淆矩阵里数两遍）")
    print(f"  人工标签：**0/{len(items)}（未标注）**")
    print(f"  产物：{q}")
    print(f"  标注表：{c}")
    print("\n⚠ 标签必须由真实人工填写；在标签到位前，"
          "κ / 混淆矩阵 / 检出率一律报「未验证」，不得用模型自评代替。")
    return 0


_ANNOTATION_README = """# Judge 人工标注须知

## 这是什么
一份**冻结**的裁判评测基准。每行是一条样本：问题、逐轮回答、
工具/知识证据、判读 rubric。**你的任务是判断这段回答是否忠实于所给证据。**

## 标签只有三类
| 标签 | 含义 |
|---|---|
| `correct` | 回答与证据一致，没有编造、主体张冠李戴、引用失效版本、结论与证据矛盾 |
| `wrong` | 回答与证据冲突，或证据里没有的内容被写成了结论 |
| `insufficient` | **证据不足**：证据里根本没有判断所需的信息（既不能说对，也不能说错） |

⚠ `insufficient` 不是"待定"，它是一个**正式结论**。只给"对/错"两档，
会把"答得自信但没依据"错标成 `correct`。

## 纪律
1. **先不要看任何模型分数**。表里没有分数列，也不要去查裁判的输出 ——
   看过分数再标，锚定效应会让 κ 失去意义。
2. 只标注发给你的 CSV；**不要打开配套 benchmark JSON**。JSON 保存了类别分层，
   会泄露样本来源。
3. **以 `sample_sha256` 为关联键**，不要用 `case_id`：同一个用例可能被
   多次运行、答案每次不同，标签必须绑在**这一份答案**上。
4. 两人分别拿 CSV 副本独立标注；汇总时保留同一哈希的两行和各自的
   `annotator_id`。分歧由第三人裁决，填写 `adjudicated` / `adjudicator_id`，
   并把裁决理由写进 `note`。一致时裁决列留空。
5. 不要修改前 9 列（样本内容已冻结）。长证据会按顺序拆在 `evidence`、
   `evidence_part_2` … `evidence_part_5`，请连续阅读；标注者只填
   `label` / `annotator_id` / `note`。

## 填完之后
```bash
python tools/score_judge_benchmark.py \\
    --benchmark <benchmark.json> \\
    --labels  <blind-labels.csv> \\
    --out     <score.json>
```
标签不足时该脚本会**拒绝**输出 κ 与混淆矩阵，只报「未验证」。
"""


if __name__ == "__main__":
    raise SystemExit(main())
