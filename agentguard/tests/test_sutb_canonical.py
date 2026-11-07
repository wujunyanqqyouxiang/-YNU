#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_sutb_canonical.py · SUT-B canonical 产物门禁（规范 P0-4）。

# 这一组守护什么

规范第十四节点名的失败模式：

> 禁止「artifact 不存在 → pytest skip → 最终仍宣称第二 SUT 成功」。

所以这里**没有 `skip`**。三份产物任一缺失 → **测试红**。

| 文件 | 必须含 |
|---|---|
| `runs/sutb-run.json` | 逐用例 `assertions`（含 evidence）+ `trace` |
| `runs/sutb-report.md` | 结果数字 + **覆盖度披露** + 复现命令 |
| `runs/sutb-provenance.json` | SUT 源码 / 配置 / 语料 / 套件 sha256 + 硬编码审计 |

# 为什么还要查「产物是否过期」

上一轮声称「SUT-B 8/8」，但仓库里只有一份早于**所有**判据改动的
`runs/s2b-sutb.json`。一个不检查新鲜度的门禁，会让**过期产物**蒙混过关。

所以这里比对：产物里记录的 `agentguard_source_sha256` 与**当前源码**
是否一致；不一致 → 红，并提示「重跑 SUT-B」。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runs" / "sutb-run.json"
REPORT = ROOT / "runs" / "sutb-report.md"
PROV = ROOT / "runs" / "sutb-provenance.json"
SUITE = "unipolicy"

#: 核心引擎（规范第十三节：SUT 差异只允许存在于 adapters 层）
CORE_GLOBS = ("agentguard/scoring/**/*.py", "agentguard/assertions/**/*.py",
              "agentguard/cases/**/*.py")
CORE_FILES = ("agentguard/runner.py", "agentguard/models.py",
              "agentguard/cli.py")
SUT_TOKENS = ("unipolicy", "UniPolicy", "sut_b", "sutb", "sut-b")


# ══════════════════════════════════════════════════════════════
# ① 三份产物必须存在（**缺失 → 红，不 skip**）
# ══════════════════════════════════════════════════════════════
def test_sutb_run_exists() -> None:
    assert RUN.is_file(), (
        f"缺 {RUN.name}。规范禁止「artifact 不存在 → skip → 仍宣称 SUT-B 成功」。"
        f"重跑：DEEPSEEK_API_KEY= python -m agentguard.cli run "
        f"--suite unipolicy --agent unipolicy --no-judge --out sutb-run "
        f"--evidence all")


def test_sutb_report_exists() -> None:
    assert REPORT.is_file(), (
        f"缺 {REPORT.name}。生成：python tools/make_sutb_artifacts.py")


def test_sutb_provenance_exists() -> None:
    assert PROV.is_file(), (
        f"缺 {PROV.name}。生成：python tools/make_sutb_artifacts.py")


# ══════════════════════════════════════════════════════════════
# ② run 必须是真的跑出来的（不是空壳）
# ══════════════════════════════════════════════════════════════
def test_sutb_run_has_real_results() -> None:
    d = json.loads(RUN.read_text(encoding="utf-8"))
    assert d["suite"] == SUITE, f"套件不是 {SUITE}：{d['suite']}"
    cases = d.get("case_results") or []
    assert cases, "case_results 为空 —— 那不是一次真实运行"
    assert len(cases) >= 8, f"只有 {len(cases)} 条用例，与套件规模不符"


def test_sutb_cases_carry_case_level_evidence() -> None:
    """逐用例必须带 trace 与答案 —— 缺了就无法复核判定。"""
    d = json.loads(RUN.read_text(encoding="utf-8"))
    for c in d["case_results"]:
        assert c.get("answer"), f"{c['case_id']} 没有答案"
        assert c.get("trace"), f"{c['case_id']} 没有 trace"
        assert c.get("assertions"), f"{c['case_id']} 没有断言记录"
        assert c.get("status") in ("pass", "fail", "error"), c["case_id"]


def test_sutb_all_assertions_have_evidence() -> None:
    """每条断言都须带可复核 evidence，包括关键词命中与结论范围。"""
    d = json.loads(RUN.read_text(encoding="utf-8"))
    missing: list[str] = []
    for c in d["case_results"]:
        for a in c["assertions"]:
            if a.get("evidence") is None:
                missing.append(f"{c['case_id']}/{a.get('name') or a.get('kind')}")
    assert not missing, f"断言缺 evidence：{missing[:8]}"


# ══════════════════════════════════════════════════════════════
# ③ 报告必须披露覆盖度（否则 37.2 分会被读成百分制）
# ══════════════════════════════════════════════════════════════
def test_sutb_report_discloses_coverage() -> None:
    text = REPORT.read_text(encoding="utf-8")
    assert "维度权重" in text or "覆盖度" in text, \
        "报告没披露维度覆盖度 —— 读者会把受限分数当成百分制"
    assert "可用权重" in text, "报告必须给出「X / Y 可用权重」的读法"
    assert "python -m agentguard.cli run" in text, "报告缺复现命令"
    assert "运行数据溯源" in text, "报告未披露运行数据指纹状态"


def test_sutb_report_numbers_match_run() -> None:
    """报告里的用例数/通过数必须与 JSON 一致（防手抄漂移）。"""
    d = json.loads(RUN.read_text(encoding="utf-8"))
    text = REPORT.read_text(encoding="utf-8")
    n = len(d["case_results"])
    p = sum(1 for c in d["case_results"] if c["status"] == "pass")
    assert f"用例 **{n}**" in text, f"报告的用例数与 JSON（{n}）不一致"
    assert f"通过 **{p}**" in text, f"报告的通过数与 JSON（{p}）不一致"


# ══════════════════════════════════════════════════════════════
# ④ provenance 必须可复核
# ══════════════════════════════════════════════════════════════
def test_sutb_provenance_has_hashes() -> None:
    p = json.loads(PROV.read_text(encoding="utf-8"))
    for key in ("sut_source_sha256", "sut_config_sha256", "corpus_sha256",
                "suite_sha256", "agentguard_source_sha256"):
        assert p.get(key), f"provenance 缺 {key}"


def test_sutb_provenance_has_core_scan_audit() -> None:
    p = json.loads(PROV.read_text(encoding="utf-8"))
    audit = (p.get("_sutb_audit") or {}).get("core_hardcoding_scan")
    assert audit is not None, "provenance 缺核心引擎硬编码审计"
    assert audit["files_scanned"] >= 10, \
        f"只扫了 {audit['files_scanned']} 个文件，覆盖面不足"
    assert audit["clean"], f"核心引擎存在 SUT 硬编码：{audit['hits'][:3]}"


# ══════════════════════════════════════════════════════════════
# ⑤ 产物必须**新鲜**（否则过期产物会蒙混过关）
# ══════════════════════════════════════════════════════════════
def _core_sha() -> str:
    """用**平台自己的**算法算源码树哈希。

    ⚠ 第一版自己遍历文件重算 sha256，结果与平台记录的对不上，
      于是新鲜度门禁**误报**"产物过期"—— 一个假的红。
      根因与 `verify_release.py` 那次一样：**不要自己重算平台产出的哈希**，
      要复用平台的函数（`provenance.tree_digest` + `PATTERNS`）。
    """
    from agentguard.provenance import PATTERNS, tree_digest
    digest, _n = tree_digest(ROOT, PATTERNS["agentguard"])
    return digest


def test_sutb_artifact_not_stale() -> None:
    """产物记录的源码哈希必须与**当前源码**一致。

    ⚠ 上一轮就是这么蒙混过关的：仓库里只有一份早于所有判据改动的
      `runs/s2b-sutb.json`，却宣称「8/8」。
      不检查新鲜度的门禁 = 没有门禁。
    """
    d = json.loads(RUN.read_text(encoding="utf-8"))
    recorded = (d.get("provenance") or {}).get("agentguard_source_sha256")
    if not recorded:
        pytest.fail("run 的 provenance 缺 agentguard_source_sha256")
    current = _core_sha()
    assert recorded == current, (
        "SUT-B 产物已过期：记录的源码哈希与当前不符。\n"
        f"  记录 {recorded[:16]}…\n  当前 {current[:16]}…\n"
        "  必须重跑：DEEPSEEK_API_KEY= python -m agentguard.cli run "
        "--suite unipolicy --agent unipolicy --no-judge --out sutb-run "
        "--evidence all")


def test_sutb_run_hashes_its_actual_source_tree() -> None:
    """SUT-B provenance must cover UniPolicy source files, not SUT-A fallback."""
    from agentguard.provenance import PATTERNS, tree_digest

    d = json.loads(RUN.read_text(encoding="utf-8"))
    recorded = d["provenance"]["sut_source_sha256"]
    current, files = tree_digest(ROOT.parent / "unipolicy", PATTERNS["sut"])
    assert files > 0, "SUT-B source glob matched no files"
    assert recorded == current, "SUT-B run provenance hashes the wrong source tree"


def test_sutb_runtime_provenance_is_complete_and_stable() -> None:
    d = json.loads(RUN.read_text(encoding="utf-8"))
    p = d.get("provenance") or {}
    assert p.get("runtime_data_status") == "ok", p.get("runtime_data_reason")
    assert p.get("runtime_data_inputs_stable") is True
    assert p.get("runtime_data_unexpected_changes") == []
    files = p.get("runtime_data_readonly_after_files") or {}
    assert "config/default.yaml" in files
    assert "effective/config" in files
    assert any(path.endswith("index-synthetic/index.pkl") for path in files)


def test_sutb_provenance_verifier_uses_the_declared_adapter() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "verify_provenance.py"),
         "--run", "sutb-run"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "[sutb-run] ✅ ok" in result.stdout, result.stdout


def test_unipolicy_runtime_manifest_fingerprints_active_inputs(monkeypatch) -> None:
    """Only safe aliases and hashes for the active UniPolicy inputs are exposed."""
    monkeypatch.setenv("UNIPOLICY_CORPUS", "synthetic")
    monkeypatch.setenv("UNIPOLICY_PUBLIC", "true")
    monkeypatch.setenv("UNIPOLICY_LLM_PROVIDER", "extractive")
    from agentguard.adapters.unipolicy_agent import UniPolicyAdapter

    adapter = UniPolicyAdapter({"agent_root": str(ROOT.parent / "unipolicy")})
    manifest = adapter.runtime_data_manifest()
    assert manifest.get("status") == "ok", manifest
    rows = manifest.get("rows")
    assert isinstance(rows, list) and rows
    paths = [row["relative_path"] for row in rows]
    assert len(paths) == len(set(paths)), "runtime manifest paths must be unique"
    assert "config/default.yaml" in paths
    assert "effective/config" in paths
    assert any(path.endswith("98-版本沿革线索.md") for path in paths)
    assert any(path.endswith("index-synthetic/index.pkl") for path in paths)
    for row in rows:
        path = row["relative_path"]
        assert not path.startswith(("/", "\\")), path
        assert ":" not in path and "\\" not in path, path
        assert ".." not in Path(path).parts, path
        assert row["present"] is True, path
        assert row["mutable_by_tests"] is False, path
        assert len(row["sha256"]) == 64
        assert all(c in "0123456789abcdef" for c in row["sha256"])


# ══════════════════════════════════════════════════════════════
# ⑥ 核心引擎不得出现 SUT 硬编码（独立于产物，现场扫）
# ══════════════════════════════════════════════════════════════
def test_core_engine_has_no_sut_branch() -> None:
    hits: list[str] = []
    files: list[Path] = []
    for g in CORE_GLOBS:
        files += sorted(ROOT.glob(g))
    for f in CORE_FILES:
        p = ROOT / f
        if p.is_file():
            files.append(p)
    for f in files:
        if "__pycache__" in f.parts:
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8",
                                              errors="ignore").splitlines(), 1):
            if any(t in line for t in SUT_TOKENS):
                hits.append(f"{f.relative_to(ROOT).as_posix()}:{i}")
    assert not hits, (
        f"核心引擎出现 SUT 标识词 {hits[:5]}。\n"
        "规范第十三节：SUT 差异只能由 Adapter / Event Mapping 层隔离，"
        "Case / Assertion / Scoring Engine 里不得有针对某个 SUT 的分支。")
