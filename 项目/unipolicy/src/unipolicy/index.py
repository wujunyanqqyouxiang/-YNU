# -*- coding: utf-8 -*-
"""混合检索索引。

BM25（稀疏/关键词，chunk 级）
  + LSA 稠密向量（TF-IDF → 截断 SVD，文档级）
→ 混合打分 → 重排

设计取舍：
- 默认稠密通道用 **LSA**（TF-IDF + 截断 SVD，256 维）：零下载、零 API 成本、
  完全确定性，因此 A/B 对比与回归测试可复现。
- 需要真正的神经 embedding 时，把 config.embedding.backend 切到 `api`，
  走 OpenAI 兼容 /embeddings 接口，其余链路不变。
"""
from __future__ import annotations

import math
import pickle
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from .schema import Chunk, DocMeta

CJK = r"\u4e00-\u9fa5"
TOKEN_RE = re.compile(rf"[a-zA-Z]+|\d+(?:\.\d+)?|[{CJK}]")


def tokenize(text: str) -> list[str]:
    """中文：单字 + 相邻二字组；英文/数字：整词。确定性、无外部依赖。"""
    text = (text or "").lower()
    out: list[str] = []
    for raw in TOKEN_RE.findall(text):
        if re.match(rf"^[{CJK}]$", raw):
            out.append(raw)
        else:
            out.append(raw)
    # 补 bigram
    cjk_seq = [t for t in out if re.match(rf"^[{CJK}]$", t)]
    out.extend(a + b for a, b in zip(cjk_seq, cjk_seq[1:]))
    return out


def norm_tokens(text: str) -> list[str]:
    return tokenize(text)


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: list[list[str]] = []
        self.tf: list[Counter] = []
        self.df: Counter = Counter()
        self.avg_len = 0.0
        self.idf: dict[str, float] = {}

    def fit(self, docs: Sequence[Sequence[str]]):
        self.docs = [list(d) for d in docs]
        self.tf = [Counter(d) for d in self.docs]
        for t in self.tf:
            self.df.update(t.keys())
        n = len(self.docs) or 1
        self.avg_len = (sum(len(d) for d in self.docs) / n) or 1.0
        self.idf = {w: math.log(1 + (n - df + 0.5) / (df + 0.5)) for w, df in self.df.items()}
        return self

    def score_chunk(self, i: int, query: Sequence[str]) -> float:
        """只算第 i 个 chunk 的分数（自检索校准时用，避免全量遍历）。"""
        tf = self.tf[i]
        dl = len(self.docs[i]) or 1
        s = 0.0
        for w, qn in Counter(query).items():
            idf = self.idf.get(w)
            f = tf.get(w)
            if idf is None or not f:
                continue
            denom = f + self.k1 * (1 - self.b + self.b * dl / self.avg_len)
            s += idf * (f * (self.k1 + 1)) / denom * min(qn, 3)
        return s

    def scores(self, query: Sequence[str]) -> list[float]:
        out = [0.0] * len(self.docs)
        q = Counter(query)
        for w, qn in q.items():
            idf = self.idf.get(w)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(w)
                if not f:
                    continue
                dl = len(self.docs[i]) or 1
                denom = f + self.k1 * (1 - self.b + self.b * dl / self.avg_len)
                out[i] += idf * (f * (self.k1 + 1)) / denom * min(qn, 3)
        return out


class LSAEmbedder:
    """文档级稠密向量：TF-IDF → 截断 SVD（Gram 技巧，避免大矩阵分解）。"""

    def __init__(self, dim: int = 256, min_df: int = 2, max_vocab: int = 12000):
        self.dim, self.min_df, self.max_vocab = dim, min_df, max_vocab
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.U: np.ndarray | None = None     # (n_docs, k) 行已单位范数
        self.S: np.ndarray | None = None
        self.M: np.ndarray | None = None     # (n_docs, V) tf-idf
        self.ready = False

    def _vectorize(self, docs: Sequence[Sequence[str]]) -> tuple[np.ndarray, dict[str, int]]:
        df: Counter = Counter()
        tfs: list[Counter] = []
        for d in docs:
            c = Counter(d)
            tfs.append(c)
            df.update(c.keys())
        terms = [w for w, c in df.items() if c >= self.min_df]
        terms.sort(key=lambda w: (-df[w], w))
        terms = terms[: self.max_vocab]
        vocab = {w: i for i, w in enumerate(terms)}
        n, V = len(docs), len(vocab)
        M = np.zeros((n, V), dtype=np.float32)
        for i, c in enumerate(tfs):
            for w, f in c.items():
                j = vocab.get(w)
                if j is None:
                    continue
                M[i, j] = 1.0 + math.log(f)
        idf = np.array([math.log(1 + n / (df[w] + 1)) for w in terms], dtype=np.float32)
        M *= idf
        # 行单位化
        norms = np.linalg.norm(M, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        M /= norms
        return M, vocab

    def fit(self, docs: Sequence[Sequence[str]]):
        if not docs:
            return self
        M, vocab = self._vectorize(docs)
        self.M, self.vocab = M, vocab
        n = M.shape[0]
        G = M @ M.T
        eigvals, eigvecs = np.linalg.eigh(G.astype(np.float64))
        order = np.argsort(eigvals)[::-1]
        k = min(self.dim, n)
        idx = order[:k]
        vals = np.clip(eigvals[idx], 1e-9, None)
        self.U = eigvecs[:, idx].astype(np.float32)
        self.S = np.sqrt(vals).astype(np.float32)
        self.ready = True
        return self

    def _query_vec(self, tokens: Sequence[str]) -> np.ndarray:
        c = Counter(tokens)
        v = np.zeros(len(self.vocab), dtype=np.float32)
        for w, f in c.items():
            j = self.vocab.get(w)
            if j is not None:
                v[j] = 1.0 + math.log(f)
        nv = np.linalg.norm(v)
        if nv:
            v /= nv
        return v

    def embed_query(self, tokens: Sequence[str]) -> np.ndarray | None:
        if not self.ready:
            return None
        s = self.M @ self._query_vec(tokens)      # (n_docs,)
        proj = self.U.T @ s                       # (k,)
        emb = proj / self.S
        nn = np.linalg.norm(emb)
        return emb / nn if nn else emb

    def doc_sims(self, tokens: Sequence[str]) -> np.ndarray | None:
        emb = self.embed_query(tokens)
        if emb is None:
            return None
        return self.U @ emb


class HybridIndex:
    def __init__(self, cfg: dict):
        r = cfg["retrieval"]
        self.k1, self.b = r["bm25_k1"], r["bm25_b"]
        self.alpha = r["alpha"]
        # bm25_ref 支持 "auto"：按语料自检索校准（见 calibrate_bm25_ref）。
        # 固定值只在"语料规模与校准时相近"时才成立 —— 10 份文档的小语料上
        # 强匹配也只能拿到 0.48 分，永远够不到 A 级阈值。
        self.bm25_ref_cfg = r.get("bm25_ref", "auto")
        self.bm25_ref = 110.0
        self.chunk_topk = r["chunk_topk"]
        self.doc_topk = r["doc_topk"]
        e = cfg["embedding"]
        self.emb_cfg = e
        self.bm25 = BM25(self.k1, self.b)
        self.lsa = LSAEmbedder(e["dim"], e["min_df"], e["max_vocab"])
        self.chunks: list[Chunk] = []
        self.docs: list[DocMeta] = []
        self.doc_of_chunk: list[int] = []
        self._last_raw: dict[int, tuple[float, float]] = {}
        # 语料级高频词（校名、部门名等）：篇篇都出现的词没有区分度，自动过滤。
        # 这样源码里不需要硬编码任何院校标识，换学校也不用改代码。
        self.auto_stopwords: set[str] = set()

    def build(self, docs: list[DocMeta], chunks: list[Chunk], doc_texts: list[str]):
        self.docs, self.chunks = docs, chunks
        didx = {d.doc_id: i for i, d in enumerate(docs)}
        self.doc_of_chunk = [didx[c.doc_id] for c in chunks]
        self.bm25.fit([tokenize(c.text) for c in chunks])
        self.lsa.fit([tokenize(t) for t in doc_texts])
        self.auto_stopwords = self._learn_stopwords(len(docs))
        self.bm25_ref = self.calibrate_bm25_ref()
        return self

    def calibrate_bm25_ref(self, pct: float = 0.75, sample: int = 300,
                           floor: float = 18.0) -> float:
        """自检索校准：用每份文档的标题去查它自己，取得分的 pct 分位作为参考值。

        "一个真正对上的查询应当拿到多少分" 会随语料规模与文档长度大幅变化，
        所以这个参考值必须从语料本身推出来，不能写死。
        """
        if isinstance(self.bm25_ref_cfg, (int, float)):
            return float(self.bm25_ref_cfg)
        n = len(self.chunks)
        if not n:
            return 110.0
        step = max(1, n // sample)
        vals: list[float] = []
        for i in range(0, n, step):
            q = tokenize(self.docs[self.doc_of_chunk[i]].title)
            if q:
                vals.append(self.bm25.score_chunk(i, q))
        if not vals:
            return 110.0
        vals.sort()
        v = vals[min(len(vals) - 1, int(len(vals) * pct))]
        return float(max(floor, round(v, 2)))

    def _learn_stopwords(self, n_docs: int, ratio: float = 0.22) -> set[str]:
        """df 占比超过阈值、且长度 ≥2 的词，在本语料中不具区分度。"""
        if not n_docs:
            return set()
        thr = max(3, int(n_docs * ratio))
        out = set()
        for w, df in self.bm25.df.items():
            if len(w) >= 2 and df >= thr and re.match(r"^[一-龥]+$", w):
                out.add(w)
        return out

    # ---- 持久化 ----
    def save(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        with open(path / "index.pkl", "wb") as f:
            pickle.dump({
                "docs": [d.to_dict() for d in self.docs],
                "chunks": [c.to_dict() for c in self.chunks],
                "doc_of_chunk": self.doc_of_chunk,
                "bm25": self.bm25, "lsa": self.lsa,
                "bm25_ref": self.bm25_ref,
            }, f, protocol=4)

    @classmethod
    def load(cls, path: Path, cfg: dict) -> "HybridIndex":
        from .schema import DocMeta, Chunk
        obj = cls(cfg)
        with open(path / "index.pkl", "rb") as f:
            d = pickle.load(f)
        obj.docs = [DocMeta(**x) for x in d["docs"]]
        obj.chunks = [Chunk(**x) for x in d["chunks"]]
        obj.doc_of_chunk = d["doc_of_chunk"]
        obj.bm25 = d["bm25"]
        obj.lsa = d["lsa"]
        obj.bm25_ref = d.get("bm25_ref", 110.0)
        return obj

    # ---- 检索 ----
    def search(self, q_tokens: list[str], chunk_topk: int | None = None,
               doc_topk: int | None = None) -> tuple[list[int], list[float], dict]:
        ct = chunk_topk or self.chunk_topk
        dt = doc_topk or self.doc_topk
        b = self.bm25.scores(q_tokens)
        order = sorted(range(len(b)), key=lambda i: -b[i])[:ct]
        dense = self.lsa.doc_sims(q_tokens) if self.lsa.ready else None
        dorder: list[int] = []
        if dense is not None:
            dorder = sorted(range(len(dense)), key=lambda i: -dense[i])[:dt]
        dset = set(dorder)
        # 稠密通道命中的文档，其所有 chunk 进入候选（保证语义召回不被切分粒度割裂）
        cand = list(order)
        if dset:
            cand += [i for i, di in enumerate(self.doc_of_chunk) if di in dset]
        cand = list(dict.fromkeys(cand))

        # BM25 用「绝对参考值」归一，而不是按本次查询的最大值归一。
        # 否则任何查询都会有一个"满分"结果，弱匹配也会被抬到高分区。
        ref = float(getattr(self, "bm25_ref", 110.0)) or 110.0
        dmax = float(np.max(dense)) if dense is not None and len(dense) else 1.0
        dmax = dmax or 1.0
        scored = []
        for i in cand:
            bn = min(1.0, b[i] / ref)
            dn = (float(dense[self.doc_of_chunk[i]]) / dmax) if dense is not None else 0.0
            scored.append((i, self.alpha * bn + (1 - self.alpha) * dn, b[i], dn))
        scored.sort(key=lambda x: -x[1])
        meta = {
            "bm25_top": order[:10], "dense_top_docs": dorder[:10],
            "candidates": len(cand),
        }
        # 附带原始分，供报告与调参使用
        self._last_raw = {s[0]: (s[2], s[3]) for s in scored}
        return [s[0] for s in scored], [s[1] for s in scored], meta
