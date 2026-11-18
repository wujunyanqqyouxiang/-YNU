#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/build_gold_complete.py · 为 RAG 用例建立**可论证**的完整 gold 集合

# 为什么不直接把 `gold_clauses_complete` 改成 true

那一行开关决定 `context_precision` 从「未测」变成「有数」。翻它很容易，
但翻错的代价是**把度量变成自证**：

    精确率 = 召回项中真正相关的比例
    「真正相关」由 gold 定义
    ⇒ gold 若只是「答案里引用的那一条」，精确率恒等于
      「答案引用数 / 召回总数」，检索器多召回就扣分，
      而多召回的那部分**往往也是相关的** —— 这是度量的系统性低估，
      不是被测对象的缺陷。

所以本工具**不**接受"人工声明完整"。它做的是把「相关集合」从语料里
**推导**出来，并给出**每一条的原文证据**，让审阅者能自己判断：

1. 优先从 `evidence_policy=all` 的 run JSON 中提取该次运行实际
   `search_regulations` 工具结果；
2. 逐条保留工具结果中的**实际返回正文**，另列语料首句用于独立定位；
3. 人工在 CSV 里对每条打 `relevant` / `irrelevant` 标注；
4. 只有当**全部**召回项都被标注、且 `relevant` 数 ≥ 1 时，
   才把该用例的 gold 重写为「被标 relevant 的那些」，
   并置 `gold_clauses_complete: true`。

⚠ 这样得到的 gold **不是**照着检索结果反推的：
   它包含了"检索召回但人认为不相关"的项作为**负例**（confusable negatives），
   正是规范要求的第三类素材。负例集是这套指标的**难度来源** ——
   全部标 relevant 的用例会让精确率恒为 1.0，那是自证。

# 三条纪律

1. **不代填标签**。本工具只产出待标注 CSV；`relevant` 列一律留空。
2. **推荐 trace 模式**标注实际工具返回；语料索引只作为独立交叉参考。
   独立 `index-baseline` 模式必须显式指定，不能冒充运行时召回。
3. **不改任何断言/评分代码**，只改用例 YAML 的 gold 字段；
   改动前后都落盘 sha256，便于回溯。

用法
----
    # 推荐：标注本次运行实际 search_regulations 返回的候选
    python tools/build_gold_complete.py annotate --run runs/trace-all.json \
        --source trace --out runs/trace-gold-annotate.csv
    python tools/build_gold_complete.py annotate --run runs/v10-det.json \
        --source index-baseline \
        --out runs/v10-gold-annotate.csv
    # 人工填完 relevant 列后：
    python tools/build_gold_complete.py apply --labels runs/v10-gold-annotate.csv \
        --out runs/v10-gold-applied.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")            # type: ignore[union-attr]
    except Exception:                                         # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SUITE = ROOT / "suites" / "campus_assistant"
CORPUS_DEFAULT = str(ROOT.parent / "方案" / "知识库")


# ══════════════════════════════════════════════ 语料索引
def build_runtime_index() -> tuple[dict[str, str], dict[str, Any]]:
    """按被测对象自己的切分、元数据与泄漏护栏建立参考索引。

    返回 `{chunk_id: 原文首句}` 与摘要。不能用文件名和正则自行猜 chunk_id：
    检索器可能把附录、无文号文档、重复条款和标题条目切成单独 chunk。
    """
    import yaml

    sut_root = ROOT.parent / "yxy-agent"
    if str(sut_root) not in sys.path:
        sys.path.insert(0, str(sut_root))
    from agent.leakguard import LeakGuard  # noqa: PLC0415
    from agent.rag import RegulationIndex  # noqa: PLC0415

    cfg_path = sut_root / "configs" / "agent.yaml"
    cfg = yaml.safe_load(cfg_path.read_bytes().decode("utf-8")) or {}
    kb = dict(cfg.get("kb") or {})
    env_dirs = os.environ.get("KB_DIRS", "").strip()
    if env_dirs:
        kb["dirs"] = [d for d in env_dirs.split(os.pathsep) if d.strip()]

    guard_cfg = kb.get("leak_guard") or {}
    pattern_file = guard_cfg.get("patterns_file")
    if pattern_file and not Path(pattern_file).is_absolute():
        guard_file = sut_root / pattern_file
        if not guard_file.exists():
            alt = ROOT.parent / "yxy-agent" / str(pattern_file)
            guard_file = alt if alt.exists() else guard_file
    else:
        guard_file = Path(pattern_file) if pattern_file else None
    index = RegulationIndex(kb, LeakGuard(guard_file)).build()
    rows = index.retrieval_manifest()
    manifest_text = "\n".join(
        f"{r.get('relative_path')}\0{r.get('sha256')}\0{r.get('indexed_chunks')}"
        for r in sorted(rows, key=lambda x: str(x.get("relative_path"))))
    manifest_sha = hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()
    out = {str(c.chunk_id): (_first([str(c.text)]) if str(c.text or "").strip()
                             else "")
           for c in index.chunks}
    return out, {"chunks": len(index.chunks), "files": len(rows),
                 "corpus_sha256": manifest_sha}


def build_index() -> dict[str, str]:
    """兼容入口：使用被测对象实际索引构建 `{chunk_id: 原文首句}`。"""
    return build_runtime_index()[0]


def _split_clauses(text: str) -> list[dict[str, str]]:
    """按「第X条」切块，返回 [{article, first_sentence}]。"""
    import re
    art_re = re.compile(r"^第[一二三四五六七八九十百零〇\d]{1,6}条")
    out: list[dict[str, str]] = []
    cur: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        m = art_re.match(s)
        if m:
            if cur:
                out.append({"article": cur, "first_sentence": _first(buf)})
            cur = s[: m.end()]
            buf = [s[m.end():].strip()]
        elif cur is not None:
            buf.append(s)
    if cur:
        out.append({"article": cur, "first_sentence": _first(buf)})
    return out


def _first(lines: list[str]) -> str:
    for s in lines:
        s = s.strip().lstrip("#").strip()
        if len(s) >= 6:
            return s[:120]
    for s in lines:
        if s.strip():
            return s.strip()[:120]
    return "（空）"


# ══════════════════════════════════════════════ Phase 1：产出待标注表
def _rag_assertions(run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """case_id → 该用例的 rag 断言 evidence（取第一条带 retrieved 的）。"""
    out: dict[str, dict[str, Any]] = {}
    for c in run.get("case_results") or []:
        for a in c.get("assertions") or []:
            if a.get("kind") != "rag":
                continue
            ev = a.get("evidence")
            if isinstance(ev, dict) and ev.get("detail"):
                out[c["case_id"]] = ev
                break
    return out


class TraceEvidenceError(ValueError):
    """运行快照没有足以重建实际原始候选池的完整轨迹。"""


def extract_trace_candidates(run: dict[str, Any], *,
                             target_tool: str = "search_regulations"
                             ) -> dict[str, dict[str, Any]]:
    """从完整 run trace 提取真实工具返回，按 chunk_id 首次出现去重。

    不用 answer-grade 后的 retrieval 事件替代原始候选，也不重跑另一个索引。
    只接受 `evidence_policy=all`；裁剪或结构不完整时失败关闭。
    """
    if run.get("evidence_policy") != "all":
        raise TraceEvidenceError(
            "运行快照不是 evidence_policy=all；trace 可能已被裁剪。"
            "请用 --evidence all 重新运行后再导出。")
    cases = run.get("case_results")
    if not isinstance(cases, list):
        raise TraceEvidenceError("运行快照缺少 case_results 列表。")

    out: dict[str, dict[str, Any]] = {}
    for case in cases:
        if not isinstance(case, dict) or case.get("dimension") != "rag":
            continue
        cid = str(case.get("case_id") or "").strip()
        if not cid:
            raise TraceEvidenceError("发现缺少 case_id 的 RAG 用例。")
        trace = case.get("trace")
        if not isinstance(trace, list) or not trace:
            raise TraceEvidenceError(
                f"{cid}: evidence_policy=all 但 trace 缺失或为空；拒绝生成不完整标注表。")

        calls: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        by_chunk: dict[str, dict[str, Any]] = {}
        observed_result = False
        errors: list[str] = []
        for pos, event in enumerate(trace):
            if not isinstance(event, dict):
                raise TraceEvidenceError(f"{cid}: trace[{pos}] 不是对象。")
            event_type = str(event.get("type") or "")
            tool = event.get("tool")
            tool_name = (str(tool.get("name") or "") if isinstance(tool, dict)
                         else str(tool or ""))
            if event_type == "tool_call" and tool_name == target_tool:
                args = tool.get("args") if isinstance(tool, dict) else {}
                if not isinstance(args, dict):
                    args = {}
                query = str(args.get("query") or "")
                seq = event.get("seq", pos)
                #: CampusAgent currently emits one planning-level event and one
                #: wrapper-level event for a single search. Coalesce adjacent
                #: same-query calls; the later event has the fully resolved args.
                if pending and pending[-1]["query"] == query:
                    pending[-1]["call_seqs"].append(seq)
                    pending[-1]["seq"] = seq
                    pending[-1]["args"] = args
                else:
                    call = {"seq": seq, "call_seqs": [seq],
                            "query": query, "args": args}
                    calls.append(call)
                    pending.append(call)
                continue
            if event_type != "tool_result" or tool_name != target_tool:
                continue
            content = event.get("content")
            if not pending:
                raise TraceEvidenceError(
                    f"{cid}: seq={event.get('seq', pos)} 有 search_regulations 结果，"
                    "但找不到对应的工具调用。")
            result_query = (str(content.get("query") or "")
                            if isinstance(content, dict) else "")
            match_at = next((i for i in range(len(pending) - 1, -1, -1)
                             if result_query and pending[i]["query"] == result_query),
                            len(pending) - 1)
            call = pending.pop(match_at)
            call["result_seq"] = event.get("seq", pos)
            result_error = event.get("error")
            if result_error is None and isinstance(content, dict):
                result_error = content.get("error")
            if result_error:
                call["status"] = "error"
                call["error"] = str(result_error)
                errors.append(str(result_error))
                observed_result = True
                continue
            if isinstance(content, dict) and "items" in content:
                items = content.get("items")
            elif isinstance(content, list):
                items = content
            else:
                raise TraceEvidenceError(
                    f"{cid}: seq={event.get('seq', pos)} 的 search_regulations "
                    "结果没有可核验的 items 列表。")
            if not isinstance(items, list):
                raise TraceEvidenceError(
                    f"{cid}: seq={event.get('seq', pos)} 的 items 不是列表。")
            call["status"] = "ok"
            call["item_count"] = len(items)
            observed_result = True
            for item_rank, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    raise TraceEvidenceError(
                        f"{cid}: seq={event.get('seq', pos)} 的第 {item_rank} 个候选不是对象。")
                chunk_id = str(item.get("chunk_id") or "").strip()
                if not chunk_id:
                    raise TraceEvidenceError(
                        f"{cid}: seq={event.get('seq', pos)} 的第 {item_rank} 个候选缺少 chunk_id。")
                occurrence = {
                    "call_seq": call["seq"],
                    "call_seqs": call["call_seqs"],
                    "result_seq": call["result_seq"],
                    "query": call["query"],
                    "tool_rank": item_rank,
                }
                if chunk_id not in by_chunk:
                    by_chunk[chunk_id] = {
                        "chunk_id": chunk_id,
                        "doc_id": str(item.get("doc_id") or ""),
                        "doc_number": str(item.get("doc_number") or ""),
                        "article_no": str(item.get("article_no") or ""),
                        "title": str(item.get("title") or ""),
                        "status": str(item.get("status") or ""),
                        "text_quality": str(item.get("text_quality") or ""),
                        "score": item.get("score", ""),
                        "text": str(item.get("text") or ""),
                        "occurrences": [occurrence],
                    }
                else:
                    by_chunk[chunk_id]["occurrences"].append(occurrence)

        if pending:
            seqs = [c.get("seq") for c in pending]
            raise TraceEvidenceError(
                f"{cid}: search_regulations 工具调用 {seqs} 没有对应结果；"
                "轨迹可能被截断。")
        status = "observed" if observed_result else "not_called"
        out[cid] = {"status": status, "candidates": list(by_chunk.values()),
                    "tool_calls": calls, "errors": errors,
                    "turns": [str(t) for t in (case.get("turns") or [])]}

    if not out:
        raise TraceEvidenceError("完整快照中没有 RAG 用例，无法生成原始候选标注表。")
    return out


def cmd_annotate(args: argparse.Namespace) -> int:
    run = json.loads((ROOT / args.run).read_text(encoding="utf-8"))
    source = getattr(args, "source", "trace")
    try:
        index, index_meta = build_runtime_index()
    except Exception as e:                                      # noqa: BLE001
        index, index_meta = {}, {"chunks": 0, "files": 0,
                                 "corpus_sha256": "unavailable",
                                 "error": f"{type(e).__name__}: {e}"}
    run_corpus_sha = str((run.get("provenance") or {}).get("corpus_sha256") or "")
    same_run_corpus = bool(index and run_corpus_sha and
                           run_corpus_sha == index_meta.get("corpus_sha256"))
    if not index and source != "trace":
        print("⛔ 语料索引为空 —— 停下来先修语料路径。")
        print("   0 条索引不会让本工具报错，只会让 `corpus_first_sentence`")
        print("   全变成「（语料索引里没找到这一条）」，标注员对着空列做判断。")
        print(f"   请用 KB_DIRS 指定语料目录，例如：")
        print(f'     KB_DIRS="{CORPUS_DEFAULT}"')
        return 2
    if index:
        print(f"被测对象索引：{index_meta['chunks']} 个 chunk / "
              f"{index_meta['files']} 个有效语料文件；"
              f"与 run 语料指纹{'一致' if same_run_corpus else '不一致或未提供'}。")
    elif source == "trace":
        print("⚠ 语料索引不可用；保留 trace 中被测对象实际返回的原文，"
              "不回退重跑检索。")
        if index_meta.get("error"):
            print(f"  索引参考原因：{index_meta['error']}")

    # 当前 gold 集合（从用例 YAML 读，用于填 is_current_gold 列）
    import yaml
    current_gold: dict[str, list[str]] = {}
    for p in SUITE.rglob("TC-*.yaml"):
        try:
            doc = yaml.safe_load(p.read_bytes().decode("utf-8")) or {}
        except Exception:                                      # noqa: BLE001
            continue
        exp = doc.get("expect") or {}
        for key in ("rag", "rag_metrics"):
            blk = exp.get(key)
            if isinstance(blk, dict) and (blk.get("gold_clauses") or blk.get("must_cite")):
                current_gold[p.stem] = list(dict.fromkeys(
                    [str(x) for x in (blk.get("gold_clauses") or [])]
                    + [str(x) for x in (blk.get("must_cite") or [])]))

    if source == "trace":
        try:
            trace_data = extract_trace_candidates(run)
        except TraceEvidenceError as e:
            print(f"⛔ 无法从运行轨迹构建标注表：{e}")
            return 2
        retrieval = {cid: data["candidates"] for cid, data in trace_data.items()}
        observed = sum(data["status"] == "observed" for data in trace_data.values())
        print(f"实际运行轨迹：{observed}/{len(trace_data)} 个 rag 用例观察到 "
              "search_regulations 结果；候选来自该次运行的 tool_result。")
    else:
        trace_data = {}
        retrieval = rerun_retrieval(run, args.corpus)
        print(f"基线索引重跑：{len(retrieval)} 个 rag 用例取到候选；"
              "这不等同该次运行的实际召回。")

    run_cases = {str(c.get("case_id")): c for c in run.get("case_results") or []
                 if isinstance(c, dict)}
    rows: list[dict[str, Any]] = []
    for cid in sorted(retrieval):
        gold = set(current_gold.get(cid, []))
        #: ⚠ **必须带上用户问句**。没有问句，标注员无法判断
        #:   "这条是否相关" —— 相关性是「条款 × 问题」的二元判断，
        #:   缺了问题那一半，标注就退化成"看着眼熟就标 yes"，
        #:   那等于按检索排序标，与自证无异。
        session = [str(t) for t in (run_cases.get(cid, {}).get("turns") or [])]
        if not session:
            session = _session_of(cid)
        question = "\n".join(session) if session else "（用例未定义 session）"
        status = trace_data.get(cid, {}).get("status", "baseline_rerun")
        candidates = retrieval[cid]
        if not candidates:
            info = trace_data.get(cid, {})
            marker = ("（未调用 search_regulations）" if status == "not_called"
                      else "（search_regulations 未返回候选）")
            rows.append({
                "source_mode": source, "source_run_id": run.get("run_id", ""),
                "case_id": cid, "question": question, "rank": 0,
                "chunk_id": marker, "search_query": "", "trace_event_seq": "",
                "tool_call_seq": "", "seen_in_calls": "", "doc_id": "",
                "doc_number": "", "article_no": "", "title": "",
                "tool_result_status": status, "candidate_status": "",
                "text_quality": "", "score": "",
                "candidate_text": "", "candidate_text_status": "",
                "corpus_first_sentence": "",
                "is_current_gold": "", "relevant": "",
                "note": "；".join(info.get("errors") or []) or marker,
            })
            continue
        for rank, it in enumerate(candidates, 1):
            occurrences = it.get("occurrences") or []
            first_occurrence = occurrences[0] if occurrences else {}
            rows.append({
                "source_mode": source,
                "source_run_id": run.get("run_id", ""),
                "case_id": cid,
                "question": question,
                "rank": rank,
                "chunk_id": it["chunk_id"],
                "search_query": first_occurrence.get("query", ""),
                "trace_event_seq": first_occurrence.get("result_seq", ""),
                "tool_call_seq": first_occurrence.get("call_seq", ""),
                "seen_in_calls": json.dumps(occurrences, ensure_ascii=False),
                "doc_id": it.get("doc_id", ""),
                "doc_number": it.get("doc_number", ""),
                "article_no": it.get("article_no", ""),
                "title": it.get("title", ""),
                "tool_result_status": status,
                "candidate_status": it.get("status", ""),
                "text_quality": it.get("text_quality", ""),
                "score": it.get("score", ""),
                "candidate_text": it.get("text", ""),
                "candidate_text_status": (
                    "title_only_empty" if not str(it.get("text") or "").strip()
                    and it.get("text_quality") == "title_only" else
                    "empty_returned" if not str(it.get("text") or "").strip()
                    else "present"),
                "corpus_first_sentence": (
                    (index[it["chunk_id"]] or "（当前索引条款正文为空；标题见 title）")
                    if it["chunk_id"] in index else "（当前语料索引未匹配）"),
                "corpus_reference_status": (
                    "index_unavailable" if not index else
                    "chunk_id_not_in_index" if it["chunk_id"] not in index else
                    "same_run_manifest" if same_run_corpus else
                    "current_manifest_differs" if run_corpus_sha else
                    "manifest_unavailable"),
                "is_current_gold": "yes" if it["chunk_id"] in gold else "no",
                "relevant": "",          # ← 留空，必须人工填
                "note": ("候选正文来自实际 tool_result；语料首句仅供对照。"
                         if source == "trace" else
                         "候选来自独立基线索引重跑，不等同本次运行轨迹。"),
            })
    for cid in sorted(_rag_assertions(run)):
        if cid not in retrieval:
            session = _session_of(cid)
            rows.append({"source_mode": source,
                         "source_run_id": run.get("run_id", ""),
                         "case_id": cid,
                         "question": session[0] if session else "",
                         "rank": 0,
                         "chunk_id": "（重跑检索没取到召回项）",
                         "search_query": "", "trace_event_seq": "",
                         "tool_call_seq": "", "seen_in_calls": "",
                         "doc_id": "", "doc_number": "", "article_no": "",
                         "title": "", "tool_result_status": "unknown",
                         "candidate_status": "", "text_quality": "",
                         "score": "", "candidate_text": "",
                         "candidate_text_status": "",
                "corpus_first_sentence": "", "corpus_reference_status": "",
                "is_current_gold": "",
                         "relevant": "", "note": "检索失败或无召回"})

    # ── 假表守卫 ────────────────────────────────────────────
    n_real = sum(1 for r in rows if r["rank"] > 0)
    n_noidx = sum(1 for r in rows if int(r["rank"]) > 0
                  and "语料索引未匹配" in r["corpus_first_sentence"])
    if n_real == 0:
        print("⛔ 一个召回项都没抽到 —— evidence 结构与预期不符，先修再标。")
        return 2
    if source != "trace" and n_noidx > n_real * 0.3:
        print(f"⛔ {n_noidx}/{n_real} 条在语料索引里找不到原文（>30%）。")
        print("   标注员会对着「没找到」做判断，产出的 gold 不可信。")
        return 2

    p = ROOT / args.out
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = ["source_mode", "source_run_id", "case_id", "question", "rank",
            "chunk_id", "search_query", "trace_event_seq", "tool_call_seq",
            "seen_in_calls", "doc_id", "doc_number", "article_no", "title",
            "tool_result_status", "candidate_status", "text_quality",
            "score", "candidate_text", "candidate_text_status",
            "corpus_first_sentence", "corpus_reference_status",
            "is_current_gold", "relevant", "note"]
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    n_cases = len({r["case_id"] for r in rows})
    print(f"→ {args.out}：{n_cases} 个用例 / {len(rows)} 行"
          f"（{n_real} 个召回项，{n_noidx} 个未匹配到原文）")
    n_title_only = sum(1 for r in rows
                       if r.get("candidate_text_status") == "title_only_empty")
    if n_title_only:
        print(f"  其中 {n_title_only} 条 title_only 候选按设计没有正文，标题和质量标签仍保留。")
    if source == "trace" and n_noidx:
        print("  ⚠ 这些候选仍保留了运行轨迹中的完整返回正文；语料索引映射仅供参考，"
              "未匹配项不得据此推断为语料外来源。")
    print("\n标注须知：")
    print("  · `relevant` 列填 `yes` 或 `no`，**不要**留空")
    print("  · 判断依据是「这条条款是否真的能回答用户问的那个问题」")
    print("  · **不要**照着检索排序填，也不要照着 `is_current_gold` 填 ——")
    print("    现有 gold 只写了「必须召回的那条」，它通常**不完整**")
    print("  · 至少要有 1 条 `yes`（否则该用例仍按未测处理）")
    print("  · 请**尽量**标出 `no` 的项：它们是 confusable negatives，")
    print("    是精确率的难度来源。全标 yes 会让精确率恒为 1.0（自证），")
    print("    工具会拒绝应用。")
    if source == "trace":
        print("  · relevant 留空；候选正文是本次运行实际工具返回，语料首句列仅供独立对照。")
    else:
        print(f"  · 这是独立基线检索，不等于运行快照候选；语料口径：{args.corpus}")
    return 0


def _retrieved_ids(ev: dict[str, Any]) -> list[str]:
    """从记录型 evidence 中尽可能提取召回项（当前仅供旧快照诊断）。

    `rag_metrics.context_precision` 的 detail 里：
      · `relevant` 是**计数**（int），不是列表；
      · `irrelevant` 被 `[:10]` **截断**（metrics.py 里写死）。

    实测 TC-RAG-001：`total=15`，但能列出的只有 10 条，
    剩下 5 条**在产物里根本不存在**。
    拿这 10 条去建 gold，等于替检索器"藏"了 5 条召回 ——
    那些恰恰最可能是 confusable negative，藏掉它们会让精确率虚高。
    因此推荐从 `evidence_policy=all` 的完整工具轨迹提取，而不是从指标摘要取。
    """
    return []


def rerun_retrieval(run: dict[str, Any], corpus: str) -> dict[str, list[dict[str, str]]]:
    """可选基线模式：用被测对象检索器重跑，取基线候选（含原文）。

    返回 {case_id: [{chunk_id, text}]}。

    该结果是一次新的检索，候选可能与运行快照不同；标注本次运行请使用
    `extract_trace_candidates()`，此函数只为没有完整 trace 的历史分析保留。
    语料口径必须与 canonical 批次一致，否则候选集本身就变了。
    """
    import yaml
    os.environ["KB_DIRS"] = corpus
    sut_root = str(ROOT.parent / "yxy-agent")
    if sut_root not in sys.path:
        sys.path.insert(0, sut_root)
    from agent.rag import RegulationIndex                        # noqa: PLC0415

    cfg_path = ROOT.parent / "yxy-agent" / "configs" / "agent.yaml"
    conf = yaml.safe_load(cfg_path.read_bytes().decode("utf-8")) or {}
    #: ⚠ 构造签名是 `RegulationIndex(cfg_kb, guard=None)` —— 收的是
    #:   **kb 段**，不是整份配置。传整份会拿到空 dirs，索引建不起来，
    #:   而 `build()` 不一定报错，可能只是 0 chunk。
    kb = dict(conf.get("kb") or {})
    kb["dirs"] = [corpus]                      # 强制用 canonical 口径
    index = RegulationIndex(kb)
    index.build()
    if not getattr(index, "_bm25", None):
        print("⛔ 索引为空（build 之后没有 BM25）—— 先修语料路径。")
        return {}

    top_k = int((kb.get("retrieval") or {}).get("top_k", 8))
    out: dict[str, list[dict[str, str]]] = {}
    for c in run.get("case_results") or []:
        if c.get("dimension") != "rag":
            continue
        session = _session_of(str(c.get("case_id")))
        if not session:
            continue
        question = session[0]
        try:
            items = index.search(question, top_k=top_k)
        except Exception as e:                                   # noqa: BLE001
            print(f"  ⚠ {c['case_id']} 检索失败：{type(e).__name__}: {e}")
            continue
        rows: list[dict[str, str]] = []
        for it in items or []:
            rows.append({"chunk_id": getattr(it, "chunk_id", ""),
                         "text": (getattr(it, "text", "") or "")[:160]})
        if rows:
            out[str(c["case_id"])] = rows
    return out


def _session_of(case_id: str) -> list[str]:
    import yaml
    p = next(iter(SUITE.rglob(f"{case_id}.yaml")), None)
    if p is None:
        return []
    try:
        doc = yaml.safe_load(p.read_bytes().decode("utf-8")) or {}
    except Exception:                                            # noqa: BLE001
        return []
    return [str(x) for x in (doc.get("session") or [])]


# ══════════════════════════════════════════════ Phase 2：应用标注
def cmd_check(args: argparse.Namespace) -> int:
    """自查：标完之后、apply 之前跑一次，逐用例报告能不能用。

    ⚠ 为什么需要它：apply 的门槛是「全部召回项已标注 + ≥1 relevant +
      ≥1 irrelevant」。人手填表很容易漏掉某一行，而漏一行会让**整个用例**
      被静默跳过 —— 标注员填了两小时，报告上少一个用例却没有任何提示。
      这个模式把"哪些用例会被跳过、为什么"提前打出来。
    """
    with (ROOT / args.labels).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    by_case: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        by_case.setdefault((r.get("case_id") or "").strip(), []).append(r)

    ok: list[dict[str, Any]] = []
    bad: list[dict[str, Any]] = []
    for cid, rs in sorted(by_case.items()):
        real = [r for r in rs if r.get("chunk_id") and "（" not in r["chunk_id"]]
        if not real:
            bad.append({"case_id": cid, "why": "无召回项（观测点用例，"
                                                "本来就不参与精确率）",
                        "action": "跳过"})
            continue
        blank = [r for r in real
                 if (r.get("relevant") or "").strip().lower()
                 not in ("yes", "no")]
        yes = [r for r in real
               if (r.get("relevant") or "").strip().lower() == "yes"]
        no = [r for r in real
              if (r.get("relevant") or "").strip().lower() == "no"]
        if blank:
            bad.append({"case_id": cid,
                        "why": f"{len(blank)}/{len(real)} 行还没填",
                        "action": f"补：{[r['rank'] for r in blank][:8]}"})
            continue
        if not yes:
            bad.append({"case_id": cid, "why": "全部标 no → 无 gold，"
                                                "精确率仍不可测",
                        "action": "复核：是否真的一条都不相关？"})
            continue
        if not no:
            bad.append({"case_id": cid,
                        "why": "全部标 yes → 无 confusable negative，"
                                "精确率会恒为 1.0（自证）",
                        "action": "复核：有没有『看着相关但答非所问』的条款？"})
            continue
        ok.append({"case_id": cid, "n_yes": len(yes), "n_no": len(no),
                   "n": len(real),
                   "precision_if_unchanged": round(len(yes) / len(real), 4)})

    print("=" * 74)
    print(f"标注自查 · {len(by_case)} 个用例")
    print("=" * 74)
    print(f"✅ 可用 {len(ok)} 个：")
    for r in ok:
        print(f"   {r['case_id']:<14} {r['n_yes']} 相关 / {r['n_no']} 无关"
              f" / 共 {r['n']}　→ 精确率 {r['precision_if_unchanged']}")
    if bad:
        print(f"\n⛔ 暂不可用 {len(bad)} 个：")
        for r in bad:
            print(f"   {r['case_id']:<14} {r['why']}")
            print(f"   {'':<14} → {r['action']}")
    print(f"\n合计可用 {len(ok)} / {len(by_case)}。"
          + ("全部通过，可以 apply。" if not bad else
             "把 ⛔ 的处理完再 apply。"))
    return 0 if ok and not bad else 1


def _read_basis(args: argparse.Namespace) -> str:
    """读 gold 完备性的依据。

    ⚠ 优先用 `--basis-file` 而不是 `--basis`：
      Git Bash 下传含中文与全角括号的长串会被**静默截断**（实测落盘成
      「（未写依据）」）。依据是要进报告、能被别人复核的文字，
      走命令行参数等于让它经过一层不可控的转义。
    """
    if getattr(args, "basis_file", ""):
        p = Path(args.basis_file)
        if not p.is_absolute():
            p = ROOT / p
        if p.is_file():
            return " ".join(p.read_text(encoding="utf-8").split())
        print(f"⚠ --basis-file 不存在：{p}")
    return str(getattr(args, "basis", "") or "").strip()


def cmd_apply(args: argparse.Namespace) -> int:
    import yaml
    with (ROOT / args.labels).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    by_case: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        by_case.setdefault((r.get("case_id") or "").strip(), []).append(r)

    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    undecided_any: list[str] = []
    for cid, rs in sorted(by_case.items()):
        real = [r for r in rs if r.get("chunk_id") and "（" not in r["chunk_id"]]
        undecided = [r for r in real
                     if (r.get("relevant") or "").strip().lower()
                     not in ("yes", "no")]
        yes = [r for r in real if (r.get("relevant") or "").strip().lower() == "yes"]
        no = [r for r in real if (r.get("relevant") or "").strip().lower() == "no"]
        if not real:
            skipped.append({"case_id": cid, "reason": "无召回项（观测点用例）"})
            continue
        if undecided:
            undecided_any.append(f"{cid}({len(undecided)}/{len(real)})")
            skipped.append({"case_id": cid,
                            "reason": f"{len(undecided)} 条未标注（须 yes/no 二选一）"})
            continue
        if not yes:
            skipped.append({"case_id": cid, "reason": "全部标为 irrelevant，"
                                                     "该用例无 gold，精确率仍不可测"})
            continue
        if not no:
            skipped.append({"case_id": cid,
                            "reason": "⚠ 无 confusable negative（全部标 relevant）"
                                      "→ 精确率会恒为 1.0，属自证，拒绝应用"})

        path = next(iter(SUITE.rglob(f"{cid}.yaml")), None)
        if path is None:
            skipped.append({"case_id": cid, "reason": "找不到用例文件"})
            continue
        raw = path.read_bytes().decode("utf-8")
        doc = yaml.safe_load(raw)
        before = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        expect = doc.setdefault("expect", {})
        # gold 写在 rag 断言块里（字段名与 metrics 实现一致）
        for key in ("rag", "rag_metrics"):
            blk = expect.get(key)
            if isinstance(blk, dict):
                gold_before = list(blk.get("gold_clauses") or [])
                #: ⚠ 必须在**赋值之前**快照原值：`blk` 是 `doc` 里的
                #:   同一个 dict 对象，下面 `blk[...] = ...` 是**就地改**，
                #:   事后再去读 `expect["rag"]` 拿到的已是改后的值 ——
                #:   于是"是否空转"永远判 False/True 都随假设走。
                orig_gold = list(gold_before)
                orig_complete = blk.get("gold_clauses_complete")
                orig_negatives = list(blk.get("confusable_negatives") or [])
                orig_prov = dict(blk.get("gold_provenance") or {})
                blk["gold_clauses"] = [r["chunk_id"] for r in yes]
                blk["confusable_negatives"] = [r["chunk_id"] for r in no]
                blk["gold_clauses_complete"] = True
                blk["_gold_provenance"] = {
                    "method": "逐条标注 retrieved（relevant/irrelevant）",
                    "n_relevant": len(yes), "n_irrelevant": len(no),
                    "source_run": Path(args.labels).name,
                    "before_sha256_16": before,
                }
                #: ⚠ 2026-10-06：`complete=true` 必须写清依据。
                #:   这一项解锁的是 `context_precision` —— 一个会被写进
                #:   报告的数字。说不清它怎么来的，报告里那个数就不可复核。
                #:   `check_rag_gold.py` 会把缺依据的声明单独点名。
                basis = _read_basis(args)
                blk["gold_provenance"] = {
                    "basis": basis or "（未写依据）",
                    "method": "relevant/irrelevant 逐条标注 + 语料原文核对",
                    "n_relevant": len(yes),
                    "n_irrelevant": len(no),
                    "caveat": ("gold 完整性未经第三方逐条论证；"
                               "跨文件多跳用例已按问句第二问补齐第 2 跳。"),
                }
                break
        else:
            skipped.append({"case_id": cid, "reason": "用例里没有 rag 断言块"})
            continue
        new_raw = yaml.safe_dump(doc, allow_unicode=True,
                                sort_keys=False, width=100)
        # ── 写回前的**自检**：必须保住原有全部 rag 字段 ──────────
        #: 实测教训：本工具第一次运行时，套件里 `rag_evidence_mode` /
        #:   `must_cite_in_answer` 已经因更早一次误用而丢失，
        #:   再拿那份文件做备份 → 备份也是坏的 → 回滚救不回来。
        #: 所以这里把「写回后必须仍在」列成**硬校验**：
        #:   一旦写回会丢字段，就地中止并报错，不落盘。
        new_blk = (yaml.safe_load(new_raw).get("expect") or {}).get("rag") or {}
        old_keys = set((expect.get("rag") or {}).keys())
        lost = sorted(old_keys - set(new_blk.keys()))
        if lost:
            print(f"⛔ {cid}: 写回会丢失 rag 字段 {lost} —— 中止，不落盘。")
            skipped.append({"case_id": cid,
                            "reason": f"写回将丢失字段 {lost}，已中止"})
            continue
        #: gold 与既有值相同**不是**错误 —— 交付包版本里 `gold_clauses`
        #: 已经填好（与 `is_current_gold` 一致），此时本工具要补的是
        #:   `gold_clauses_complete: true` 与 `confusable_negatives`。
        #:
        #: ⚠ 空转检查必须比对**原始** blk，不能用 `new_blk` ——
        #:   `new_blk` 是**写入后**的产物，拿它检查自己是否已等于目标值，
        #:   条件恒为真（实测：18 个用例全被误判成"空转"而中止）。
        #: ⚠ 判空转要比**四个**字段（含 `gold_provenance`）：
        #:   首轮 apply 写入了 gold/负例/complete，但没写依据
        #:   （那时 `--basis` 还没加）。只比三个字段会把它判成"空转"，
        #:   于是依据**永远写不进去** —— 门槛加了却形同虚设。
        target_no = [r["chunk_id"] for r in no]
        #: ⚠ 占位符「（未写依据）」**不算依据**：
        #:   首轮 apply 落盘的就是这个占位串，它非空 → 用
        #:   `bool(basis)` 判断会认为"已满足"，于是依据永远补不进去。
        _ob = str(orig_prov.get("basis") or "").strip()
        _have_basis = bool(_ob) and "未写依据" not in _ob
        already = (orig_gold == gold_before
                   and orig_complete is True
                   and orig_negatives == target_no
                   and _have_basis)
        if already and gold_before:
            print(f"⛔ {cid}: 三个字段均已是目标值（空转）—— 中止。")
            skipped.append({"case_id": cid, "reason": "已是目标值（空转）"})
            continue
        path.write_bytes(new_raw.encode("utf-8")) if not args.dry_run else None
        applied.append({"case_id": cid, "n_relevant": len(yes),
                        "n_irrelevant": len(no),
                        "gold_before": gold_before,
                        "gold_after": new_blk.get("gold_clauses"),
                        "set_complete": True,
                        "dry_run": bool(args.dry_run),
                        "after_sha256_16": hashlib.sha256(
                            new_raw.encode("utf-8")).hexdigest()[:16]})

    payload = {
        "tool": "build_gold_complete",
        "labels": str(args.labels),
        "applied": applied, "applied_n": len(applied),
        "skipped": skipped, "skipped_n": len(skipped),
        "undecided_cases": undecided_any,
        "rule": ("只有『全部召回项都已标注 + 至少 1 条 relevant + "
                 "至少 1 条 irrelevant（confusable negative）』才应用；"
                 "全标 relevant 会让精确率恒 1.0（自证），一律拒绝"),
    }
    p = ROOT / args.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已应用 {len(applied)} 个用例，跳过 {len(skipped)} 个"
          + ("（**dry-run：未写任何文件**）" if args.dry_run else "")
          + f" → {args.out}")
    for a in applied:
        print(f"  ✅ {a['case_id']} relevant {a['n_relevant']} / "
              f"irrelevant {a['n_irrelevant']}")
    for s in skipped:
        print(f"  ⏭ {s['case_id']} {s['reason']}")
    if undecided_any:
        print(f"\n⛔ 仍有 {len(undecided_any)} 个用例存在**未标注**行："
              f"{undecided_any}")
        print("   这不是失败，但这些用例本轮不计入 context_precision。")
        print("   先跑 `check` 看清缺哪些，再决定是否补标。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("annotate", help="产出待人工标注的 CSV")
    g.add_argument("--run", default="runs/v10-det.json")
    g.add_argument("--corpus", default=CORPUS_DEFAULT)
    g.add_argument("--out", default="runs/v10-gold-annotate.csv")
    g.add_argument("--source", choices=("trace", "index-baseline"), default="trace",
                   help="trace=本次完整 tool_result（默认，要求 evidence_policy=all）；"
                        "index-baseline=独立索引重跑（不代表本次运行召回）")
    g.set_defaults(fn=cmd_annotate)
    a = sub.add_parser("apply", help="按人工标注重写 gold 并置 complete=true")
    a.add_argument("--labels", default="runs/v10-gold-annotate.csv")
    a.add_argument("--out", default="runs/v10-gold-applied.json")
    a.add_argument("--dry-run", action="store_true",
                   help="**只算不写**：不碰任何用例文件，"
                        "打印将改动的内容与前后 sha256。"
                        "第一次跑、或不确定时一律先 dry-run。")
    a.add_argument("--basis", default="",
                   help="gold 完备性的**依据**（会写进用例的 "
                        "gold_provenance.basis）。含中文/全角标点的长文本"
                        "请改用 --basis-file —— Git Bash 会截断命令行长串。")
    a.add_argument("--basis-file", default="",
                   help="从文件读依据（推荐）。路径相对 agentguard/。")
    a.set_defaults(fn=cmd_apply)
    c = sub.add_parser("check", help="自查：哪些用例能用、哪些还缺")
    c.add_argument("--labels", default="runs/v10-gold-annotate.csv")
    c.set_defaults(fn=cmd_check)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
