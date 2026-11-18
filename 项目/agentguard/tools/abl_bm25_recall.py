#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/abl_bm25_recall.py · 用语料自监督构造的**检索基准**，用来给 `bm25_b` 定参

为什么需要它
------------
`abl_bm25.py` 给出的是**在 212 条测试套件上的**消融。但「哪个 b 让套件分数最高」
**不能**当作定参依据 —— 那就是照着测试集调参，正是本作品明令禁止的做法。

所以要有一个**与测试集无关**的判据。这里用语料自监督构造：

  对每个条款 chunk，取其**区别于所在文档标题**的 top-3 高 IDF 内容词作为查询，
  正确结果 = 该条款所属的 (doc_id, article_no)。

  `title` / 文号 / 章节名一律不进查询 —— 否则每个同文档条款都能靠标题词命中，
  基准就失去区分度（这正是被测对象 BM25 排序退化的同一个病因）。

输出 `Recall@8`、`MRR`、以及对**长条款**（正文 ≥ 120 字的子集）的 Recall@8。
长条款子集是重点：它检验「信息密度高的长条款是否被长度归一化压下去」。

⚠ 这个基准不是"客观真值"，它只是**独立于套件**的第二个视角。
最终取值须两个视角一致才可采信；不一致时以保守（不追分）的一方为准。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

REPO = Path(__file__).resolve().parents[2]
YXY = REPO / "yxy-agent"
sys.path.insert(0, str(YXY))

import yaml  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402


def build(corpus_dir: str):
    from agent.rag import RegulationIndex, _tok  # noqa: PLC0415
    cfg = yaml.safe_load((YXY / "configs" / "agent.yaml").read_text(encoding="utf-8"))
    kb = dict(cfg["kb"])
    kb["dirs"] = [corpus_dir]
    idx = RegulationIndex(kb).build()
    return idx, _tok


def make_queries(idx, tok, n_terms: int = 3) -> list[dict]:
    """自监督构造 (query, gold) 列表。"""
    out = []
    for c in idx.chunks:
        text = c.text or ""
        if len(text) < 24:
            continue
        # 文档标题词 —— 同文档条款共有，作为查询词没有区分度
        title_toks = set(tok(f"{c.title} {c.doc_number} {c.chapter} {c.article_no}"))
        body = [t for t in tok(text) if t not in title_toks and len(t) > 1]
        if not body:
            continue
        # 词频 + IDF 排序取前 n_terms
        tf: dict[str, int] = {}
        for t in body:
            tf[t] = tf.get(t, 0) + 1
        ranked = sorted(tf.items(), key=lambda kv: (-idx.idf(kv[0]) * kv[1], kv[0]))
        terms = [t for t, _ in ranked[:n_terms]]
        if len(terms) < n_terms:
            continue
        out.append({
            "query": " ".join(terms),
            "gold_doc": c.doc_id,
            "gold_article": c.article_no,
            "long": len(text) >= 120,
        })
    return out


def evaluate(idx, tok, queries: list[dict], b: float, k1: float, top_k: int = 8) -> dict:
    corpus = [tok(f"{c.title} {c.doc_number} {c.article_no} {c.chapter} {c.text}")
              for c in idx.chunks]
    bm = BM25Okapi(corpus, k1=k1, b=b)
    allow = {"current", "notice"}
    hit = 0
    rr = 0.0
    hit_long = n_long = 0
    for q in queries:
        toks = [idx._fallback_token(t) for t in tok(q["query"])]
        sc = bm.get_scores(toks)
        rows = []
        for i, c in enumerate(idx.chunks):
            m = idx.docs.get(c.doc_id)
            if m is not None and not m.valid:
                continue
            if c.status not in allow:
                continue
            s = float(sc[i])
            if s <= 0:
                continue
            if c.source_set == "精编知识库":
                s *= 1.25
            rows.append((s, i, c))
        rows.sort(key=lambda x: -x[0])
        top = rows[:top_k]
        rank = None
        for r, (_, _, c) in enumerate(top, 1):
            if c.doc_id == q["gold_doc"] and c.article_no == q["gold_article"]:
                rank = r
                break
        if rank:
            hit += 1
            rr += 1.0 / rank
        if q["long"]:
            n_long += 1
            if rank:
                hit_long += 1
    n = len(queries)
    return {
        "b": b,
        "n_queries": n,
        "recall@8": round(hit / n, 4) if n else None,
        "mrr": round(rr / n, 4) if n else None,
        "long_n": n_long,
        "long_recall@8": round(hit_long / n_long, 4) if n_long else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", default=str(REPO / "方案" / "知识库"))
    ap.add_argument("--b", type=float, nargs="*", default=[0.75, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1])
    ap.add_argument("--k1", type=float, default=1.5)
    ap.add_argument("--out", default="abl_bm25_recall.json")
    a = ap.parse_args()

    os.environ["KB_DIRS"] = a.kb
    idx, tok = build(a.kb)
    queries = make_queries(idx, tok)
    print(f"语料：{a.kb}  chunks={len(idx.chunks)}  自监督查询={len(queries)}"
          f"（长条款 {sum(1 for q in queries if q['long'])}）")
    print(f"{'b':>6} {'Recall@8':>10} {'MRR':>8} {'长条款R@8':>10}")

    rows = []
    for b in a.b:
        r = evaluate(idx, tok, queries, b, a.k1)
        rows.append(r)
        print(f"{b:>6} {r['recall@8']:>10.4f} {r['mrr']:>8.4f} "
              f"{(r['long_recall@8'] if r['long_recall@8'] is not None else float('nan')):>10.4f}")

    dest = REPO / "agentguard" / "runs" / a.out
    dest.write_text(json.dumps({"kb": a.kb, "k1": a.k1, "rows": rows},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
