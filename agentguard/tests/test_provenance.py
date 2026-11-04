#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`provenance.py` 的守卫测试（Agent B）

要证明的不是"字段存在"，而是**篡改一定会被抓到**。所以每个用例都是：
先建一份记录 → 再动一个字节 → 断言 `verify()` 报出**具体那一项**不一致。

刻意用临时目录自建一棵假仓库，而不是指向真实仓库：
真实仓库每跑一次测试就被单测自己改一次哈希，测试会变成"随波逐流"，
而且篡改用例会**真的去改交付源码**——那是不能接受的。
"""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard import provenance as prov  # noqa: E402


def _make_repo(tmp: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """造一棵最小可用的假仓库：仓库根 / 平台目录 / 被测对象目录。"""
    repo = tmp / "repo"
    ag = repo / "agentguard"
    sut = repo / "yxy-agent"
    (ag / "agentguard").mkdir(parents=True)
    (ag / "suites" / "demo").mkdir(parents=True)
    (ag / "configs").mkdir(parents=True)
    (sut / "agent").mkdir(parents=True)
    (sut / "configs").mkdir(parents=True)

    (ag / "agentguard" / "core.py").write_text("V = 1\n", encoding="utf-8")
    (ag / "suites" / "demo" / "TC-1.yaml").write_text("id: TC-1\n", encoding="utf-8")
    (ag / "suites" / "demo" / "_root_causes.yaml").write_text(
        "causes: []\n", encoding="utf-8")
    (ag / "configs" / "platform.yaml").write_text("seed: 1\n", encoding="utf-8")
    (sut / "agent" / "loop.py").write_text("ANSWER = 'ok'\n", encoding="utf-8")
    (sut / "configs" / "agent.yaml").write_text("kb: {}\n", encoding="utf-8")
    (repo / "requirements-lock.txt").write_text("pydantic==2.0\n", encoding="utf-8")
    _make_corpus(repo)
    return repo, ag, sut


def _make_corpus(repo: pathlib.Path, *, n: int = 2) -> None:
    """只**建**语料，不读。与 `_manifest()` 分开，否则重新算清单时
    会把被篡改的文件覆写回原样 —— 篡改用例就永远抓不到东西了。"""
    for i in range(n):
        p = repo / "corpus" / f"{i:02d}-doc.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"# doc {i}\n正文\n", encoding="utf-8")


def _manifest(repo: pathlib.Path, *, n: int = 2) -> dict:
    """只**读**语料并算哈希。"""
    rows = []
    for i in range(n):
        rel = f"{i:02d}-doc.md"
        p = repo / "corpus" / rel
        rows.append({"relative_path": rel, "sha256": prov.sha256_file(p),
                     "indexed_chunks": 3 + i, "source_set": "精编知识库",
                     "doc_title": f"文档{i}"})
    return {"status": "ok", "rows": rows}


def _build(repo, ag, sut, manifest):
    #: 不传 `scoring_values` → 走 `provenance.live_scoring_values()`，
    #: 与 `verify()` 的重算路径一致（否则会自己跟自己不一致）。
    return prov.build(repo_root=repo, agentguard_dir=ag, sut_dir=sut,
                      suite="demo", manifest=manifest,
                      lock_paths=(repo / "requirements-lock.txt",))


def _verify(repo, ag, sut, manifest, rec):
    return prov.verify(rec, repo_root=repo, agentguard_dir=ag, sut_dir=sut,
                       manifest=manifest,
                       lock_paths=(repo / "requirements-lock.txt",))


def _runtime_snapshot(path: str, digest: str, *, mutable: bool = False) -> dict:
    return {"status": "ok", "rows": [{
        "relative_path": path,
        "sha256": digest,
        "present": digest != "missing",
        "mutable_by_tests": mutable,
    }]}


def _with_runtime(repo, before: dict, after: dict) -> dict:
    manifest = _manifest(repo)
    manifest["runtime_data_before"] = before
    manifest["runtime_data_after"] = after
    return manifest


# ─────────────────────────────────────────── 基线

def test_clean_record_verifies_ok(tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "ok", res["mismatches"]
    assert "corpus_sha256" in res["checked"]


def test_record_has_no_absolute_paths(tmp_path: pathlib.Path) -> None:
    """出身记录会被交付出去 —— 不许夹带本机绝对路径 / 用户名。"""
    repo, ag, sut = _make_repo(tmp_path)
    blob = json.dumps(_build(repo, ag, sut, _manifest(repo)), ensure_ascii=False)
    assert str(tmp_path).replace("\\", "/") not in blob.replace("\\", "/")
    assert "Users" not in blob
    assert str(pathlib.Path.home()) not in blob


# ─────────────────────────────────────────── 篡改检测

def test_tamper_corpus_is_detected(tmp_path: pathlib.Path) -> None:
    """改一个字节的语料 → 语料摘要与逐文件表都必须报不一致。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    (repo / "corpus" / "00-doc.md").write_text("# doc 0\n正文【篡改】\n",
                                               encoding="utf-8")
    fresh = _manifest(repo)          # 重新计算"当下"清单
    res = _verify(repo, ag, sut, fresh, rec)
    assert res["status"] == "mismatch"
    assert any("corpus_sha256" in m for m in res["mismatches"]), res["mismatches"]


def test_tamper_testcase_is_detected(tmp_path: pathlib.Path) -> None:
    """改用例（删掉一条断言）→ suite_sha256 必须变。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    (ag / "suites" / "demo" / "TC-1.yaml").write_text(
        "id: TC-1\nexpect: {}\n", encoding="utf-8")
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "mismatch"
    assert any("suite_sha256" in m for m in res["mismatches"]), res["mismatches"]


def test_tamper_scoring_config_is_detected(tmp_path: pathlib.Path) -> None:
    """改评分配置 → config_sha256 必须变。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    (ag / "configs" / "platform.yaml").write_text("seed: 2\n", encoding="utf-8")
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "mismatch"
    assert any("config_sha256" in m for m in res["mismatches"])


def test_tamper_sut_source_is_detected(tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    (sut / "agent" / "loop.py").write_text("ANSWER = 'hacked'\n", encoding="utf-8")
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "mismatch"
    assert any("sut_source_sha256" in m for m in res["mismatches"])


def test_tamper_one_corpus_file_reports_which(tmp_path: pathlib.Path) -> None:
    """加一份语料文件 → 逐文件表必须报出**具体是哪一份**。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    extra = repo / "corpus" / "99-extra.md"
    extra.write_text("# 新增\n", encoding="utf-8")
    fresh = _manifest(repo)
    fresh["rows"].append({"relative_path": "99-extra.md",
                          "sha256": prov.sha256_file(extra),
                          "indexed_chunks": 1, "source_set": "精编知识库",
                          "doc_title": "新增"})
    res = _verify(repo, ag, sut, fresh, rec)
    assert res["status"] == "mismatch"
    hit = [m for m in res["mismatches"] if m.startswith("corpus_files")]
    assert hit and "99-extra.md" in hit[0], res["mismatches"]


def test_chunk_count_change_is_detected(tmp_path: pathlib.Path) -> None:
    """文件字节没变、但切分规则变了（chunk 数不同）→ 也必须报不一致。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    fresh = _manifest(repo)
    fresh["rows"][0]["indexed_chunks"] += 1
    res = _verify(repo, ag, sut, fresh, rec)
    assert res["status"] == "mismatch", "chunk 数变化未被检出"
    assert any("corpus_sha256" in m for m in res["mismatches"])


# ─────────────────────────────────────────── 非 RAG 运行数据来源

def test_runtime_data_change_during_run_is_recorded_and_rejected(
        tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    manifest = _with_runtime(
        repo,
        _runtime_snapshot("data/campus_activities.json", "a" * 64),
        _runtime_snapshot("data/campus_activities.json", "b" * 64),
    )
    rec = _build(repo, ag, sut, manifest)
    assert rec["runtime_data_status"] == "ok"
    assert rec["runtime_data_changed_files"] == ["data/campus_activities.json"]
    assert rec["runtime_data_unexpected_changes"] == ["data/campus_activities.json"]
    assert rec["runtime_data_inputs_stable"] is False

    missing_to_present = prov.runtime_data_summary(_with_runtime(
        repo,
        _runtime_snapshot("data/new_activity_source.json", "missing"),
        _runtime_snapshot("data/new_activity_source.json", "c" * 64),
    ))
    assert missing_to_present["runtime_data_changed_files"] == [
        "data/new_activity_source.json"]
    assert missing_to_present["runtime_data_unexpected_changes"] == [
        "data/new_activity_source.json"]

    res = _verify(repo, ag, sut, manifest, rec)
    assert res["status"] == "mismatch"
    assert any("runtime_data_unexpected_changes" in m
               for m in res["mismatches"])


def test_expected_mutable_database_write_is_captured_without_false_alarm(
        tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    before = _runtime_snapshot("data/campus.db", "a" * 64, mutable=True)
    after = _runtime_snapshot("data/campus.db", "b" * 64, mutable=True)
    manifest = _with_runtime(repo, before, after)
    rec = _build(repo, ag, sut, manifest)
    assert rec["runtime_data_changed_files"] == ["data/campus.db"]
    assert rec["runtime_data_unexpected_changes"] == []
    assert rec["runtime_data_inputs_stable"] is True

    later_database_state = _runtime_snapshot(
        "data/campus.db", "c" * 64, mutable=True)
    current = _with_runtime(repo, later_database_state, later_database_state)
    res = _verify(repo, ag, sut, current, rec)
    assert res["status"] == "ok", res["mismatches"]


def test_post_run_runtime_data_tamper_is_detected(tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    before = _runtime_snapshot("data/campus_activities.json", "a" * 64)
    rec = _build(repo, ag, sut, _with_runtime(repo, before, before))
    current = _runtime_snapshot("data/campus_activities.json", "b" * 64)
    res = _verify(repo, ag, sut, _with_runtime(repo, current, current), rec)
    assert res["status"] == "mismatch"
    assert any("runtime_data_readonly_after_sha256" in m
               or "runtime_data_readonly_after_files" in m
               for m in res["mismatches"])


def test_runtime_manifest_rejects_absolute_paths_without_leaking_them(
        tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    private_path = str(tmp_path / "private-user" / "campus_activities.json")
    runtime = {"status": "ok", "rows": [{
        "relative_path": private_path,
        "sha256": "a" * 64,
        "present": True,
        "mutable_by_tests": False,
    }]}
    rec = _build(repo, ag, sut, _with_runtime(repo, runtime, runtime))
    assert rec["runtime_data_status"] == "unavailable"
    blob = json.dumps(rec, ensure_ascii=False)
    assert private_path not in blob


def test_schema_v1_is_unavailable_after_runtime_data_schema_upgrade(
        tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    rec = _build(repo, ag, sut, _manifest(repo))
    rec["provenance_schema_version"] = 1
    res = _verify(repo, ag, sut, _manifest(repo), rec)
    assert res["status"] == "unavailable"


# ─────────────────────────────────────────── 归因表：单独承载，仍被抓

def test_root_causes_change_is_detected(tmp_path: pathlib.Path) -> None:
    """改归因表 → 必须报 `root_causes_sha256` 不一致。

    归因表从用例摘要里拆出来**不是**为了少比一项，而是为了不把"补一条归因"
    变成"必须重跑 3180 次执行"。它仍然逐字节被守护。
    """
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    (ag / "suites" / "demo" / "_root_causes.yaml").write_text(
        "causes:\n  - id: RC-TEST-001\n    cases: [TC-1]\n", encoding="utf-8")
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "mismatch"
    assert any("root_causes_sha256" in m for m in res["mismatches"]), \
        res["mismatches"]


def test_root_causes_change_keeps_suite_sha256_stable(
        tmp_path: pathlib.Path) -> None:
    """改归因表**不得**撼动用例摘要 —— 否则补归因就要重跑全套。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    before = _build(repo, ag, sut, mf)
    (ag / "suites" / "demo" / "_root_causes.yaml").write_text(
        "causes:\n  - id: RC-TEST-002\n    cases: [TC-1]\n", encoding="utf-8")
    after = _build(repo, ag, sut, mf)
    assert before["suite_sha256"] == after["suite_sha256"]
    assert before["root_causes_sha256"] != after["root_causes_sha256"]


# ─────────────────────────────────────────── 现场项 ≠ 产物身份

def test_git_workspace_fields_are_recorded_but_not_compared(
        tmp_path: pathlib.Path) -> None:
    """`git_*` 记录的是**运行现场**，不作产物身份参与比对。

    为什么必须这样：权威 run 诞生在脏工作树上（改完立刻跑验证），跑完之后
    任何一次编辑 —— 哪怕只是重渲染一个报告文件 —— 都会改变工作区清单。
    把它纳入比对，校验就会从 ok 翻成 mismatch，于是门禁**必然失败**，
    真篡改信号被日常假警报淹没。产物身份由 `agentguard_source_sha256` /
    `suite_sha256` / `corpus_sha256` 这类内容摘要承担（下一条测试证明
    内容篡改**仍然**会被抓到）。
    """
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    rec["git_status_sha256"] = "0" * 64          # 故意改成完全不同的值
    rec["git_commit"] = "deadbeef" * 5
    rec["git_dirty"] = not rec.get("git_dirty")
    # 再新加一个**不落入任何内容摘要**的文件，模拟"跑完之后又动过工作区"
    (repo / "NOTES.md").write_text("跑完之后随手记一笔\n", encoding="utf-8")

    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "ok", res["mismatches"]
    assert not any(m.startswith("git_") for m in res["mismatches"])
    #: 跳过项必须**可见**：静默跳过与静默通过一样危险。
    assert any("现场项" in s for s in res["skipped"]), res["skipped"]


def test_git_volatility_does_not_mask_content_tamper(
        tmp_path: pathlib.Path) -> None:
    """现场项的豁免**不得**顺手放过内容篡改（两者同时发生）。"""
    repo, ag, sut = _make_repo(tmp_path)
    mf = _manifest(repo)
    rec = _build(repo, ag, sut, mf)
    rec["git_status_sha256"] = "f" * 64
    (ag / "agentguard" / "core.py").write_text("V = 999\n", encoding="utf-8")
    res = _verify(repo, ag, sut, mf, rec)
    assert res["status"] == "mismatch"
    assert any("agentguard_source_sha256" in m for m in res["mismatches"])


# ─────────────────────────────────────────── 缺标记 ≠ 通过

def test_missing_record_is_unavailable_not_ok(tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    res = _verify(repo, ag, sut, _manifest(repo), None)
    assert res["status"] == "unavailable"
    assert res["status"] != "ok"


def test_unknown_schema_version_is_unavailable(tmp_path: pathlib.Path) -> None:
    repo, ag, sut = _make_repo(tmp_path)
    rec = _build(repo, ag, sut, _manifest(repo))
    rec["provenance_schema_version"] = 999
    res = _verify(repo, ag, sut, _manifest(repo), rec)
    assert res["status"] == "unavailable"


def test_manifest_unavailable_is_not_zero(tmp_path: pathlib.Path) -> None:
    """能力缺失必须写 `unavailable`，**绝不能写成"0 个文件"**。

    两者都是"零行"，但一个是"不知道"、一个是"测过了确实是空"。
    把前者写成后者就是本项目禁止的"把缺标记解释成零"。
    """
    summary = prov.corpus_summary(None)
    assert summary["corpus_status"] == "unavailable"
    assert summary["corpus_sha256"] == "unavailable"
    assert summary["corpus_file_count"] is None      # ← 不是 0
    assert summary["runtime_data_status"] == "unavailable"

    empty = prov.corpus_summary({"status": "ok", "rows": []})
    assert empty["corpus_status"] == "ok"
    assert empty["corpus_file_count"] == 0           # ← 这才叫"测过了是空"


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
