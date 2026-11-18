from __future__ import annotations

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
YXY = REPO / "yxy-agent"
if str(YXY) not in sys.path:
    sys.path.insert(0, str(YXY))

from agent.rag import (Chunk, DocMeta, RegulationIndex, _tok,
                       _tok_cached)  # noqa: E402
from agent.tools import (_match_activity_titles,
                         _normalized_activity_title_index)  # noqa: E402


QUERY = "国家励志奖学金 申请条件"


def _index() -> RegulationIndex:
    index = RegulationIndex({
        "retrieval": {
            "top_k": 2,
            "min_score": 0.0,
            "status_allow": ["current", "notice"],
            "title_boost": 1.0,
            "article_boost": 1.0,
        }
    })
    index.docs = {
        "current-doc": DocMeta(
            doc_id="current-doc", title="国家励志奖学金", doc_type="制度",
            status="current", status_certainty="confirmed",
        ),
        "old-doc": DocMeta(
            doc_id="old-doc", title="国家励志奖学金", doc_type="制度",
            status="superseded", status_certainty="confirmed",
        ),
    }
    body = "国家励志奖学金申请条件与评审规定。"
    index.chunks = [
        Chunk(
            chunk_id="current-doc#第一条", doc_id="current-doc",
            article_no="第一条", status="current", title="国家励志奖学金",
            text=body,
        ),
        Chunk(
            chunk_id="old-doc#第一条", doc_id="old-doc",
            article_no="第一条", status="superseded", title="国家励志奖学金",
            text=body,
        ),
    ]
    for number in range(8):
        doc_id = f"noise-{number}"
        index.docs[doc_id] = DocMeta(
            doc_id=doc_id, title=f"无关制度{number}", doc_type="制度",
            status="current", status_certainty="confirmed",
        )
        index.chunks.append(Chunk(
            chunk_id=f"{doc_id}#第一条", doc_id=doc_id,
            article_no="第一条", status="current", title=f"无关制度{number}",
            text=f"无关信息与示例内容{number}。",
        ))
    index._build_bm25()
    return index


def test_search_cache_returns_fresh_models_and_separates_fault_parameters():
    index = _index()

    current = index.search(QUERY, top_k=1)
    assert current[0].doc_id == "current-doc"
    current[0].title = "caller mutation"

    cached_current = index.search(QUERY, top_k=1)
    assert cached_current[0].title == "国家励志奖学金"
    assert cached_current[0].status == "current"

    injected = index.search(QUERY, top_k=1, force_top1_superseded=True)
    assert injected[0].doc_id == "old-doc"
    assert index.search(QUERY, top_k=1)[0].doc_id == "current-doc"

    hidden = index.search(QUERY, top_k=1, reveal_status=False)
    assert hidden[0].status == ""
    assert index.search(QUERY, top_k=1)[0].status == "current"

    assert index._search_cache_misses == 3
    assert index._search_cache_hits == 3
    assert index.search_cache_info() == {
        "hits": 3, "misses": 3, "entries": 3, "capacity": 256,
    }


def test_search_cache_tracks_live_retrieval_configuration():
    index = _index()
    assert index.search(QUERY, top_k=1)

    index.cfg["retrieval"]["min_score"] = 1_000_000.0
    assert index.search(QUERY, top_k=1) == []

    index.cfg["retrieval"]["min_score"] = 0.0
    assert index.search(QUERY, top_k=1)
    assert index._search_cache_misses == 2
    assert index._search_cache_hits == 1


def test_domain_prior_ranks_matching_policy_titles_and_keeps_fallbacks():
    index = RegulationIndex({
        "retrieval": {
            "top_k": 3,
            "min_score": 0.0,
            "status_allow": ["current", "notice"],
            "title_boost": 1.0,
            "article_boost": 1.0,
            "domain_match_boost": 1.35,
            "domain_mismatch_penalty": 0.74,
        }
    })
    records = [
        ("venue", "体育场馆管理办法"),
        ("general", "综合事务办理指南"),
        ("award", "本科生国家励志奖学金评定办法"),
    ]
    body = "申请条件 评审标准 办理规则。"
    for doc_id, title in records:
        index.docs[doc_id] = DocMeta(
            doc_id=doc_id, title=title, doc_type="制度",
            status="current", status_certainty="confirmed",
        )
        index.chunks.append(Chunk(
            chunk_id=f"{doc_id}#第一条", doc_id=doc_id,
            article_no="第一条", status="current", title=title, text=body,
        ))
    class EqualScores:
        def get_scores(self, _tokens):
            return [10.0] * len(index.chunks)

    index._df = {}
    index._bm25 = EqualScores()

    unscoped = index.search("申请条件 评审标准", top_k=3)
    scoped = index.search("申请条件 评审标准", domain="奖助", top_k=3)
    unknown_domain = index.search("申请条件 评审标准", domain="未知域", top_k=3)

    assert [item.doc_id for item in unscoped] == ["venue", "general", "award"]
    assert [item.doc_id for item in scoped] == ["award", "general", "venue"]
    assert [item.doc_id for item in unknown_domain] == [item.doc_id for item in unscoped]


def test_search_cache_coalesces_concurrent_cold_requests(monkeypatch):
    index = _index()
    original = index._search_uncached
    calls = 0
    calls_lock = threading.Lock()
    barrier = threading.Barrier(8)

    def counted(query, **kwargs):
        nonlocal calls
        with calls_lock:
            calls += 1
        time.sleep(0.03)
        return original(query, **kwargs)

    monkeypatch.setattr(index, "_search_uncached", counted)

    def search_after_barrier():
        barrier.wait(timeout=5)
        return index.search(QUERY, top_k=1)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _i: search_after_barrier(), range(8)))

    assert calls == 1
    assert all(result[0].doc_id == "current-doc" for result in results)
    assert index._search_cache_misses == 1
    assert index._search_cache_hits == 7


def test_jieba_token_cache_returns_independent_lists():
    _tok_cached.cache_clear()
    first = _tok(QUERY)
    first.append("caller mutation")
    second = _tok(QUERY)

    assert "caller mutation" not in second
    assert second
    info = _tok_cached.cache_info()
    assert info.misses == 1
    assert info.hits == 1
    assert info.currsize == 1


def test_bm25_build_does_not_duplicate_full_corpus_in_global_token_cache():
    _tok_cached.cache_clear()
    _index()

    assert _tok_cached.cache_info().currsize == 0


def test_activity_title_normalization_is_reused_for_same_catalog_snapshot():
    _normalized_activity_title_index.cache_clear()
    titles = ["云大AI测试活动", "无关的社团招新"]

    first = _match_activity_titles("云大AI测试活动详情", titles)
    second = _match_activity_titles("云大AI测试活动详情", titles)

    assert first == second == ["云大AI测试活动"]
    info = _normalized_activity_title_index.cache_info()
    assert info.misses == 1
    assert info.hits == 1
