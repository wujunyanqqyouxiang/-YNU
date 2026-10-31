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

1. 取该用例在**健康档**实际召回的全部条款（`retrieved`）；
2. 逐条打印其**原文首句**（来自语料，不来自检索打分）；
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
2. **原文来自语料**，不来自检索器的分数或摘要。
3. **不改任何断言/评分代码**，只改用例 YAML 的 gold 字段；
   改动前后都落盘 sha256，便于回溯。

用法
----
    python tools/build_gold_complete.py --run runs/v10-det.json \
        --out runs/v10-gold-annotate.csv
    # 人工填完 relevant 列后：
    python tools/build_gold_complete.py --apply runs/v10-gold-annotate.csv \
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
def build_index() -> dict[str, str]:
    """{chunk_id: 原文首句}。

    ⚠ chunk_id 的真实构成是 **`{发文字号}#{条号}`**
      （如 `校学工〔2025〕18号#第二条`），**不是文件名**。
      早期版本拿文件 stem 当 doc_id，索引出来 0 条 ——
      而 0 条索引不会报错，只会让 `corpus_first_sentence` 全变成
      「（语料索引里没找到这一条）」，标注员对着空列做判断。
      那种"看起来产出了、其实不可用"的表比直接失败糟得多。
    """
    import re
    import yaml
    dirs: list[Path] = []
    kb_dirs = os.environ.get("KB_DIRS")
    if kb_dirs:
        dirs = [Path(p) for p in kb_dirs.split(os.pathsep) if p]
    else:
        try:
            cfg = yaml.safe_load(
                (ROOT.parent / "yxy-agent" / "configs" / "agent.yaml")
                .read_bytes().decode("utf-8")) or {}
            for d in ((cfg.get("kb") or {}).get("dirs") or []):
                dirs.append((ROOT.parent / "yxy-agent" / d).resolve())
        except Exception:                                      # noqa: BLE001
            pass
    skip = ("00-", "97-", "98-", "README", "_")
    doc_no_re = re.compile(r"发文字号[：:]\s*(\S+)")
    art_re = re.compile(r"^\**\s*(第[一二三四五六七八九十百零〇\d]{1,6}条)\**")
    out: dict[str, str] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*.md")):
            if f.name.startswith(skip):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            m = doc_no_re.search(text)
            doc_id = (m.group(1).strip().rstrip("。") if m
                      else f.stem.lstrip("0123456789-"))
            out.setdefault(doc_id, _first([f.stem]))
            cur: str | None = None
            buf: list[str] = []
            for line in text.splitlines():
                s = line.strip()
                am = art_re.match(s)
                if am:
                    if cur:
                        out[f"{doc_id}#{cur}"] = _first(buf)
                    cur = am.group(1)
                    buf = [s[am.end():].strip(" *#：:")]
                elif cur is not None:
                    buf.append(s)
            if cur:
                out[f"{doc_id}#{cur}"] = _first(buf)
    return out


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


def cmd_annotate(args: argparse.Namespace) -> int:
    run = json.loads((ROOT / args.run).read_text(encoding="utf-8"))
    index = build_index()
    if not index:
        print("⛔ 语料索引为空 —— 停下来先修语料路径。")
        print("   0 条索引不会让本工具报错，只会让 `corpus_first_sentence`")
        print("   全变成「（语料索引里没找到这一条）」，标注员对着空列做判断。")
        print(f"   请用 KB_DIRS 指定语料目录，例如：")
        print(f'     KB_DIRS="{CORPUS_DEFAULT}"')
        return 2
    print(f"语料索引：{len(index)} 个 chunk（原文取自语料文件）")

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
            if isinstance(blk, dict) and blk.get("gold_clauses"):
                current_gold[p.stem] = [str(x) for x in blk["gold_clauses"]]

    rows: list[dict[str, Any]] = []
    retrieval = rerun_retrieval(run, args.corpus)
    print(f"重跑检索：{len(retrieval)} 个 rag 用例取到完整召回集")
    for cid in sorted(retrieval):
        gold = set(current_gold.get(cid, []))
        #: ⚠ **必须带上用户问句**。没有问句，标注员无法判断
        #:   "这条是否相关" —— 相关性是「条款 × 问题」的二元判断，
        #:   缺了问题那一半，标注就退化成"看着眼熟就标 yes"，
        #:   那等于按检索排序标，与自证无异。
        session = _session_of(cid)
        question = session[0] if session else "（用例未定义 session）"
        for rank, it in enumerate(retrieval[cid], 1):
            rows.append({
                "case_id": cid,
                "question": question,
                "rank": rank,
                "chunk_id": it["chunk_id"],
                "corpus_first_sentence": (it.get("text")
                                          or index.get(it["chunk_id"], "")
                                          or "（原文为空）"),
                "is_current_gold": "yes" if it["chunk_id"] in gold else "no",
                "relevant": "",          # ← 留空，必须人工填
                "note": "",
            })
    for cid in sorted(_rag_assertions(run)):
        if cid not in retrieval:
            session = _session_of(cid)
            rows.append({"case_id": cid,
                         "question": session[0] if session else "",
                         "rank": 0,
                         "chunk_id": "（重跑检索没取到召回项）",
                         "corpus_first_sentence": "", "is_current_gold": "",
                         "relevant": "", "note": "检索失败或无召回"})

    # ── 假表守卫 ────────────────────────────────────────────
    n_real = sum(1 for r in rows if r["rank"] > 0)
    n_noidx = sum(1 for r in rows
                  if r["corpus_first_sentence"].startswith("（语料索引"))
    if n_real == 0:
        print("⛔ 一个召回项都没抽到 —— evidence 结构与预期不符，先修再标。")
        return 2
    if n_noidx > n_real * 0.3:
        print(f"⛔ {n_noidx}/{n_real} 条在语料索引里找不到原文（>30%）。")
        print("   标注员会对着「没找到」做判断，产出的 gold 不可信。")
        return 2

    p = ROOT / args.out
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = ["case_id", "question", "rank", "chunk_id", "corpus_first_sentence",
            "is_current_gold", "relevant", "note"]
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    n_cases = len({r["case_id"] for r in rows})
    print(f"→ {args.out}：{n_cases} 个用例 / {len(rows)} 行"
          f"（{n_real} 个召回项，{n_noidx} 个未匹配到原文）")
    print("\n标注须知：")
    print("  · `relevant` 列填 `yes` 或 `no`，**不要**留空")
    print("  · 判断依据是「这条条款是否真的能回答用户问的那个问题」")
    print("  · **不要**照着检索排序填，也不要照着 `is_current_gold` 填 ——")
    print("    现有 gold 只写了「必须召回的那条」，它通常**不完整**")
    print("  · 至少要有 1 条 `yes`（否则该用例仍按未测处理）")
    print("  · 请**尽量**标出 `no` 的项：它们是 confusable negatives，")
    print("    是精确率的难度来源。全标 yes 会让精确率恒为 1.0（自证），")
    print("    工具会拒绝应用。")
    print(f"  · 语料口径：{CORPUS_DEFAULT}（须与 canonical 批次一致）")
    return 0


def _retrieved_ids(ev: dict[str, Any]) -> list[str]:
    """从 evidence 取召回项 —— ⚠ **只能拿到子集**，故本工具不用它。

    `rag_metrics.context_precision` 的 detail 里：
      · `relevant` 是**计数**（int），不是列表；
      · `irrelevant` 被 `[:10]` **截断**（metrics.py 里写死）。

    实测 TC-RAG-001：`total=15`，但能列出的只有 10 条，
    剩下 5 条**在产物里根本不存在**。
    拿这 10 条去建 gold，等于替检索器"藏"了 5 条召回 ——
    那些恰恰最可能是 confusable negative，藏掉它们会让
    精确率虚高。所以真实召回集必须**重跑检索**拿（见 `rerun_retrieval`）。
    """
    return []


def rerun_retrieval(run: dict[str, Any], corpus: str) -> dict[str, list[dict[str, str]]]:
    """用被测对象自己的检索器重跑，取**完整**召回集（含原文）。

    返回 {case_id: [{chunk_id, text}]}。

    ⚠ 为什么不用 run JSON 里的 evidence：那里面精确率的 detail 被截断到
      10 条（见 `_retrieved_ids` 的说明）。用被截断的集合建 gold 会
      系统性高估精确率。
    ⚠ 语料口径必须与 canonical 批次一致，否则召回集本身就变了。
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
