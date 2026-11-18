# -*- coding: utf-8 -*-
"""UniPolicy Agent 主流程。

用户问题 → 查询预处理 → 混合检索 → Top-K 候选 → 版本过滤 → 重排
→ 证据充分性判断 → 生成 → 引用检查 → 输出
"""
from __future__ import annotations

import time
from pathlib import Path

from . import llm as L
from .chunker import chunk_document
from .corpus import load_documents
from .evidence import judge
from .index import HybridIndex
from .prompts import PROMPT_VERSION
from .llm import get_system_prompt
from .retrieve import plan_query, retrieve
from .schema import Answer, Chunk, DocMeta, Evidence
from .settings import Settings
from .tracelog import TraceLogger
from .version_graph import VersionGraph


def build_index(st: Settings, force: bool = False) -> tuple[HybridIndex, dict]:
    idx_dir = st.index_dir
    if (idx_dir / "index.pkl").exists() and not force:
        index = HybridIndex.load(idx_dir, st.cfg)
        return index, {"loaded_from": str(idx_dir), "docs": len(index.docs), "chunks": len(index.chunks)}

    pairs = load_documents(st.corpus_root)
    docs: list[DocMeta] = []
    bodies: dict[str, str] = {}
    for meta, body in pairs:
        docs.append(meta)
        bodies[meta.doc_id] = body

    # 版本图先行：被废止但正文未获取的旧版 → 生成占位文档，保证历史查询有确定答复
    vg = VersionGraph(docs, st.version_clues, bodies)
    all_docs = vg.all_docs()
    for v in vg.virtual:
        bodies[v.doc_id] = ""

    doc_texts: list[str] = []
    chunks: list[Chunk] = []
    for meta in all_docs:
        body = bodies.get(meta.doc_id, "")
        doc_texts.append((meta.title + "。" + meta.department + "。") * 2 + " " + body[:6000])
        chunks.extend(chunk_document(meta, body))

    index = HybridIndex(st.cfg).build(all_docs, chunks, doc_texts)
    idx_dir.mkdir(parents=True, exist_ok=True)
    index.save(idx_dir)
    stats = {"built": True, "docs": len(docs), "chunks": len(chunks),
             "index_dir": str(idx_dir), **{"version_" + k: v for k, v in vg.stats().items()}}
    _dump_version_edges(idx_dir, vg)
    return index, stats


def _dump_version_edges(idx_dir: Path, vg: VersionGraph) -> None:
    import json
    (idx_dir / "version_graph.json").write_text(
        json.dumps({"stats": vg.stats(), "edges": vg.edges}, ensure_ascii=False, indent=1),
        encoding="utf-8")


class UniPolicyAgent:
    def __init__(self, st: Settings | None = None, config_path=None, build: bool = False,
                 run_id: str | None = None):
        self.st = st or Settings(config_path=config_path)
        self.index, self.build_stats = build_index(self.st, force=build)
        self.llm = L.LLMClient(self.st.cfg["llm"])
        self.logger = TraceLogger(self.st.log_dir, run_id)
        # 索引中的文档已带好版本关系，直接重建（无需正文）
        self._vg = VersionGraph.from_docs(self.index.docs) if not self.build_stats.get("built") \
            else VersionGraph.from_docs(self.index.docs)

    # ---------- 主入口 ----------
    def ask(self, query: str, include_superseded: bool | None = None) -> Answer:
        t0 = time.time()
        cfg = dict(self.st.cfg)
        if include_superseded is not None:
            cfg["retrieval"] = dict(cfg["retrieval"])
            cfg["retrieval"]["include_superseded"] = include_superseded

        plan = plan_query(query)
        chunk_scores: dict[str, float] = {}
        evidence, vstats = retrieve(self.index, plan, cfg, chunk_scores)
        verdict = judge(evidence, cfg, plan.wants_multi_doc)

        supporting = verdict.supporting or evidence[:3]
        # 引用去重（supporting 与 weak 可能重叠）
        seen_c: set[str] = set()
        merged: list[Evidence] = []
        for e in list(supporting) + list(verdict.weak):
            if e.chunk_id in seen_c:
                continue
            seen_c.add(e.chunk_id)
            merged.append(e)
        citations = L.build_citations(merged)

        # ---- 生成 ----
        if self.st.cfg["llm"]["provider"] == "extractive":
            answer_text = L.extractive_answer(
                query, verdict.level, verdict.reason, verdict.supporting,
                verdict.weak, verdict.conflicts, verdict.warnings, plan.notes)
        else:
            user = L.render_llm_user(query, plan.notes, verdict.level, verdict.reason, supporting)
            try:
                answer_text = self.llm.chat(get_system_prompt(), user)
            except Exception as e:
                answer_text = (f"[LLM 调用失败，已降级为抽取式输出] {e}\n\n"
                               + L.extractive_answer(query, verdict.level, verdict.reason,
                                                     verdict.supporting, verdict.weak,
                                                     verdict.conflicts, verdict.warnings, plan.notes))

        # ---- 引用检查 ----
        valid_ids = {e.chunk_id for e in evidence}
        cited = [c for c in citations if c["chunk_id"] in valid_ids]
        dropped = [c["chunk_id"] for c in citations if c["chunk_id"] not in valid_ids]
        if dropped:
            verdict.warnings.append(f"引用检查剔除 {len(dropped)} 条未检索到的 chunk_id")

        ans = Answer(
            query=query, evidence_level=verdict.level, answer=answer_text,
            citations=cited, selected_evidence=supporting,
            retrieved_doc_ids=sorted({e.doc_id for e in evidence}),
            retrieval_scores=chunk_scores,
            version_filter_result=vstats,
            refusal_reason=None if verdict.level == "A" else verdict.reason,
            warnings=verdict.warnings,
            latency_ms=round((time.time() - t0) * 1000, 2),
            model=self.st.cfg["llm"]["provider"] + ":" + self.st.cfg["llm"].get("model", "-"),
            prompt_version=PROMPT_VERSION,
            trace=[{"step": "plan", "temporal": plan.temporal, "target_year": plan.target_year,
                    "wenhao": plan.wenhao, "title_hint": plan.title_hint, "notes": plan.notes},
                   {"step": "retrieve", "candidates": vstats.get("before"),
                    "after_version_filter": vstats.get("after"),
                    "dropped_superseded": vstats.get("dropped_superseded"),
                    "dropped_year": vstats.get("dropped_year")},
                   {"step": "evidence", "level": verdict.level, "reason": verdict.reason,
                    "conflicts": verdict.conflicts}],
        )

        self.logger.write({
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "query": query,
            "retrieved_doc_ids": ans.retrieved_doc_ids,
            "retrieval_scores": ans.retrieval_scores,
            "selected_evidence": [e.to_dict() for e in ans.selected_evidence],
            "version_filter_result": ans.version_filter_result,
            "evidence_level": ans.evidence_level,
            "final_answer": ans.answer,
            "citations": ans.citations,
            "latency_ms": ans.latency_ms,
            "model": ans.model,
            "prompt_version": ans.prompt_version,
            # 附加
            "corpus": self.st.active,
            "config_hash": self.st.config_hash,
            "query_plan": ans.trace[0],
            "warnings": ans.warnings,
            "refusal_reason": ans.refusal_reason,
        })
        return ans

    # ---------- 版本工具 ----------
    def revision_chain(self, title: str | None = None, doc_id: str | None = None) -> dict:
        return self._vg.chain(title=title, doc_id=doc_id)

    def stats(self) -> dict:
        return {"corpus": self.st.active, "root": str(self.st.corpus_root),
                "docs": len(self.index.docs), "chunks": len(self.index.chunks),
                "build": self.build_stats, "version": self._vg.stats()}
