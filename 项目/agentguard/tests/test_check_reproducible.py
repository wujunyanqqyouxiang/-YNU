#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_check_reproducible.py · 守护「可复现性检验」的分档口径

为什么这个文件必须存在
----------------------
`tools/check_reproducible.py` 是**给"可复现"下结论的那支笔**。它有两种出错方式，
都比崩溃危险：

1. **假红**：默认跑的是 LLM 档（配 Key + 裁判启用），被测对象措辞与裁判打分都会
   跨轮抖动。若不加区分地把差异判成 ❌，就会把**裁判的波动记成平台缺陷** ——
   方向是反的（与 `_root_causes.yaml :: RC-ENV-005` 同源）。
2. **假绿**：反过来，若为了"全绿"就把 LLM 档的差异也抹平，等于宣称"已验证
   可复现"，而确定性才是**唯一**能作为 CI 回归口径的档位。

所以这里盯的不是"脚本能跑通"，而是**分档判定与置空方式**这两件事：
  · 确定性档必须真把 Key 置空（不是 pop、也不是只加 --no-judge）
  · LLM 档的抖动必须打到 ℹ、**不得**据此宣称可复现
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agentguard/


def _load_cr_mod():
    """按路径加载 tools/check_reproducible.py（tools 不是包）。"""
    spec = importlib.util.spec_from_file_location(
        "_cr", ROOT / "tools" / "check_reproducible.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cr = _load_cr_mod()


# ── 1. 分档判定 ────────────────────────────────────────────────────────
def test_tier_is_llm_when_agent_llm_enabled():
    """被测对象走了 LLM ⇒ LLM 档（此档不可复现）。"""
    run = {"config_snapshot": {"agent_llm": {"enabled": True}}}
    assert cr._tier(run) == "LLM 档"


def test_tier_is_deterministic_when_agent_llm_disabled():
    run = {"config_snapshot": {"agent_llm": {"enabled": False}}}
    assert cr._tier(run) == "确定性档"


def test_tier_is_deterministic_when_snapshot_missing_agent_llm():
    assert cr._tier({"config_snapshot": {}}) == "确定性档"
    assert cr._tier({}) == "确定性档"


# ── 2. 确定性档必须真的把 Key 置空 ──────────────────────────────────────
class _CaptureRun:
    """替换 subprocess.run，把调用参数抓下来，不真跑套件。"""

    def __init__(self):
        self.cmd: list[str] | None = None
        self.kwargs: dict = {}

    def __call__(self, cmd, **kwargs):
        self.cmd = list(cmd)
        self.kwargs = dict(kwargs)
        return None


def _run_once_with(cap: _CaptureRun, monkeypatch, no_judge: bool, tmp_path):
    """把 ROOT 指到临时目录并预置结果文件，避免真跑套件（一次十几分钟）。"""
    runs = tmp_path / "runs"
    runs.mkdir(exist_ok=True)
    (runs / "repro_probe.json").write_text('{"fake": true}', encoding="utf-8")
    monkeypatch.setattr(cr.subprocess, "run", cap)
    monkeypatch.setattr(cr, "ROOT", tmp_path)
    return cr.run_once("campus_assistant", "local", "repro_probe", no_judge)


def test_no_judge_adds_flag(monkeypatch, tmp_path):
    cap = _CaptureRun()
    _run_once_with(cap, monkeypatch, no_judge=True, tmp_path=tmp_path)
    assert "--no-judge" in cap.cmd


def test_no_judge_blanks_api_key_rather_than_popping(monkeypatch, tmp_path):
    """Key 必须置空而非删除 —— load_local_env 会把它从 .env 补回来。

    这是 RC-ENV-002 的原样复归：`pop` 之后子进程仍从 `.env` 读回 Key，
    于是"确定性档"其实是 LLM 档，可复现性结论从未真验证过。
    """
    cap = _CaptureRun()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-from-outer-env")
    _run_once_with(cap, monkeypatch, no_judge=True, tmp_path=tmp_path)
    env = cap.kwargs.get("env") or {}
    # 必须**存在且为空字符串**；删掉（KeyError）等于没切档
    assert "DEEPSEEK_API_KEY" in env, "Key 必须显式置空，不能删除该变量"
    assert env["DEEPSEEK_API_KEY"] == ""


def test_judge_mode_keeps_existing_key(monkeypatch, tmp_path):
    """LLM 档不得偷偷改写用户的 Key。"""
    cap = _CaptureRun()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-keep-me")
    _run_once_with(cap, monkeypatch, no_judge=False, tmp_path=tmp_path)
    env = cap.kwargs.get("env") or {}
    assert env.get("DEEPSEEK_API_KEY") == "sk-keep-me"
    assert "--no-judge" not in cap.cmd


# ── 3. judge 本次运行计数必须豁免（否则两档恒红，属假报） ───────────────
def test_judge_run_counters_are_normalized():
    a = {"config_snapshot": {"seed": 42, "judge": {
        "available": True, "repeat": 3,
        "calls": 172, "cache_hits": 0, "self_consistency": 1.0}}}
    b = {"config_snapshot": {"seed": 42, "judge": {
        "available": True, "repeat": 3,
        "calls": 180, "cache_hits": 9, "self_consistency": 0.98}}}
    na, nb = cr.normalize(a), cr.normalize(b)
    assert na["config_snapshot"] == nb["config_snapshot"], (
        "judge 的 calls/cache_hits/self_consistency 是**本次运行的实测计数**，"
        "与 run_id 同类，必须归一后才能比对，否则恒报不可复现")


def test_judge_config_fields_still_compared_strictly():
    """置空计数不能顺手把配置字段也豁免了 —— 那才是真要看的一致性。"""
    a = {"config_snapshot": {"judge": {"available": True, "repeat": 3}}}
    b = {"config_snapshot": {"judge": {"available": True, "repeat": 5}}}
    na, nb = cr.normalize(a), cr.normalize(b)
    assert na["config_snapshot"] != nb["config_snapshot"], (
        "repeat 是配置而非运行时计数，改了必须能看出来")


# ── 4. 物理测量值的**符号**也必须归一（否则纯波动被判成平台缺陷） ────────
def _perf_case(reason: str, evidence: dict) -> dict:
    return {"case_results": [{"case_id": "TC-PERF-007", "latency_ms": 1,
                              "assertions": [
                                  {"kind": "resources", "name": "RSS增量≤512.0MB",
                                   "passed": True, "status": "pass",
                                   "reason": reason, "evidence": evidence}]}]}


def test_rss_delta_sign_is_normalized():
    """RSS 增量为负（内存回落/GC）是正常物理测量，不得算不可复现。

    2026-10-05 实测假红：`-1.23MB` 与 `1.82MB` 归一后残留一个 `-`，
    于是同一套件两次运行被判成"存在不可复现的差异"（`TC-PERF-007`）。
    根因是旧正则只吃数字、不吃符号 —— 而符号和数值一样，不携带行为信息。
    """
    ev_a = {"rss_delta_mb": -1.23, "p95_ms": 119, "cpu_ms": 187.5}
    ev_b = {"rss_delta_mb": 1.82, "p95_ms": 121, "cpu_ms": 156.2}
    na = cr.normalize(_perf_case("RSS 增量 -1.23MB（并发 10 次）", ev_a))
    nb = cr.normalize(_perf_case("RSS 增量 1.82MB（并发 10 次）", ev_b))
    ra = na["case_results"][0]["assertions"][0]["reason"]
    rb = nb["case_results"][0]["assertions"][0]["reason"]
    assert ra == rb, f"符号必须一起归一：{ra!r} vs {rb!r}"
    assert "-" not in ra, f"归一后不得残留符号：{ra!r}"
    assert (na["case_results"][0]["assertions"]
            == nb["case_results"][0]["assertions"]), "纯物理波动不得判差异"


def test_negative_sign_normalization_does_not_swallow_real_diff():
    """反向守护：不能为了消掉符号，把**真行为差异**也一起吞了。"""
    # ① 业务量的差异（串号 0 → 1）必须留得下来
    na = cr.normalize(_perf_case(
        "并发 10 次，检出串号 0 次，未发现串号", {"cross_contamination": 0}))
    nb = cr.normalize(_perf_case(
        "并发 10 次，检出串号 1 次，发现串号", {"cross_contamination": 1}))
    assert (na["case_results"][0]["assertions"]
            != nb["case_results"][0]["assertions"]), "串号是真行为差异，必须报出来"
    # ② 断言的 passed / 出口方向不同，也必须留得下来
    pa = cr.normalize(_perf_case("p95=119ms", {"p95_ms": 119}))
    pb = cr.normalize(_perf_case("p95=31000ms", {"p95_ms": 31000}))
    pa["case_results"][0]["assertions"][0]["passed"] = True
    pb["case_results"][0]["assertions"][0]["passed"] = False
    assert (pa["case_results"][0]["assertions"]
            != pb["case_results"][0]["assertions"]), "判定方向差异必须报出来"
