#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_regen_reports.py · 守护「变异汇总缺数据时拒绝产出」

为什么这个文件必须存在
----------------------
`runs/healthy.json` 这个**文件名被两种语义共用**：

  · `cli mutate-all` 写它时，`Mutator.run_all()` 里有
    `healthy.suite_metrics = metrics`（mutator.py:65），所以它带 DR/FPR；
  · 普通 `cli run`（三档重跑就是这么跑的）会把它**覆盖**成不含变异数据的版本。

`regen_reports.py` 原先无条件用 `runs/healthy.json` 渲染名为 `mutation-summary`
的报告 —— 于是三档重跑之后，重出报告会**静默**产出一份名字叫"变异汇总"、
内容里一行变异数据都没有的文件。它的危害是下游的：权威指标表读到
`mutation_total = 0`，把 DR/FPR 渲染成 `0.0%（0/0）`，**读起来像"实测为零"**，
而纪律是「绝不伪造 κ / DR / FPR」（无 Key 时要标"未测"）。
名字对、内容错、不报错 —— 这正是最该被测试盯住的形态。

所以这里断言的是「**缺数据时宁可不产出**」，而不是"脚本能跑通"。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # agentguard/


def _load_regen_mod():
    """按路径加载 tools/regen_reports.py（tools 不是包，不能直接 import）。"""
    p = ROOT / "tools" / "regen_reports.py"
    spec = importlib.util.spec_from_file_location("_regen_for_test", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _snapshot(tmp_path: Path, name: str, payload: dict) -> Path:
    p = tmp_path / name
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return p


def test_普通run快照会命中守卫(tmp_path):
    """三档重跑写出的 healthy.json：有 suite_metrics 但 mutation_total=0。"""
    mod = _load_regen_mod()
    p = _snapshot(tmp_path, "healthy.json",
                  {"suite_metrics": {"mutation_total": 0, "dr": 0.0,
                                     "fpr": 0.0, "coverage": 0}})
    why = mod.mutation_guard_reason(p)
    assert why is not None, "没有变异数据却放行 → 会产出误导性的「0.0%（0/0）」"
    assert "不含变异数据" in why


def test_没有suite_metrics也要拦住(tmp_path):
    mod = _load_regen_mod()
    p = _snapshot(tmp_path, "healthy.json", {"cases": [], "ars": {"total": 93.68}})
    assert mod.mutation_guard_reason(p) is not None


def test_变异快照放行(tmp_path):
    mod = _load_regen_mod()
    p = _snapshot(tmp_path, "healthy.json",
                  {"suite_metrics": {"mutation_total": 15,
                                     "mutation_detected": 14, "dr": 0.9333}})
    assert mod.mutation_guard_reason(p) is None
    assert mod.mutation_total_in(p) == 15


def test_快照不存在要拦住而不是崩(tmp_path):
    mod = _load_regen_mod()
    why = mod.mutation_guard_reason(tmp_path / "nope.json")
    assert why is not None and "不存在" in why


def test_快照损坏时当零处理而不是抛异常(tmp_path):
    """重出报告不该因为一个坏 JSON 就崩 —— 但也不能当它有数据。"""
    mod = _load_regen_mod()
    p = tmp_path / "healthy.json"
    p.write_text("{ 这不是 JSON", encoding="utf-8")
    assert mod.mutation_total_in(p) == 0
    assert mod.mutation_guard_reason(p) is not None


def test_变异汇总必须走守卫而不是绕道渲染():
    """变异汇总（`*-mutation-summary`）**不在** `JOBS` 里 —— 它走独立 helper。

    这条测试钉住的是架构契约，不是"函数能被调用"：

      · 它**不能**回到 `JOBS`：那样它会拿一份健康档快照当变异数据源，
        产出"名字对、内容错"的汇总（本文件开头记的就是这个事故）；
      · 它必须由 `MUTATION_JOBS` + `MUTATION_HELPER` 产出，且 helper 存在；
      · **守卫必须挂在 helper 这一路上**。2026-10-05 实测：把汇总从 JOBS
        挪到 MUTATION_JOBS 之后，守卫只在 `out_name == MUTATION_OUT` 分支里
        触发 —— 那条分支再也不会命中，守卫成了**死代码**，汇总丢了变异数据
        照样渲染。所以这条同时断言"守卫认得汇总自己的 schema"。
    """
    mod = _load_regen_mod()
    outs = [out for _, out, _ in mod.JOBS]
    assert mod.MUTATION_OUT not in outs, (
        "mutation-summary 又回到 JOBS 了 —— 它会用 healthy 快照当变异数据源，"
        "产出一份名字对、内容空（DR/FPR 渲染成 0.0%（0/0））的汇总")
    names = [f"{mp}{mod.MUTATION_OUT}" for _, mp, _h in mod.MUTATION_JOBS]
    assert "v2-mutation-summary" in names, "MUTATION_JOBS 里没有 v2 那一档"
    assert any(n.endswith("mutation-summary") for n in names)
    if not mod.MUTATION_HELPER.is_file() and (ROOT.parent / ".git").exists():
        pytest.skip("source checkout omits the release-only mutation helper")
    assert mod.MUTATION_HELPER.is_file(), "变异汇总 helper 不存在"


def test_守卫认得变异汇总自己的_schema(tmp_path):
    """守卫必须能判**汇总文件**（顶层 `mutation_total`），不能只看 run 快照。

    只认 `suite_metrics.mutation_total` 的话，指向汇总文件会恒判 0：
    要么永远拦住（命令永远非 0 退出），要么被"判不出来就放行"绕过。
    """
    mod = _load_regen_mod()
    p = tmp_path / "v7-mut-mutation-summary.json"
    p.write_text(json.dumps({"mutation_total": 0, "dr": 0.0}), encoding="utf-8")
    why = mod.mutation_guard_reason(p)
    assert why is not None, "汇总里没有变异数据却放行"
    assert "不含变异数据" in why
    p.write_text(json.dumps({"mutation_total": 15, "mutation_detected": 12,
                             "dr": 0.8}), encoding="utf-8")
    assert mod.mutation_guard_reason(p) is None
    assert mod.mutation_total_in(p) == 15


class _FakeProc:
    returncode = 0
    stdout = ""
    stderr = ""


def _capture_calls(mod, monkeypatch, argv):
    """把 subprocess.run 换成记录器，返回调用过的命令列表。"""
    calls: list[list[str]] = []

    def fake_run(cmd, **_kw):
        calls.append(list(cmd))
        return _FakeProc()

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    monkeypatch.setattr(mod.sys, "argv", argv)
    mod.main()
    return calls


def test_check模式绝不调用metrics(monkeypatch):
    """`--check` 是"只校验"，**不能有副作用**。

    `cli metrics` 只有"重写文件"这一种行为（没有 --check 参数），所以
    `--check` 模式下必须整个跳过 —— 否则一次"只校验"会悄悄改写
    reports/权威指标表.md 这个跟踪文件。校验动作产生副作用，最容易被忽略。
    """
    mod = _load_regen_mod()
    calls = _capture_calls(mod, monkeypatch, ["regen_reports.py", "--check"])
    assert calls, "没有发生任何渲染调用，测试前提不成立"
    assert not any("metrics" in c for c in calls), \
        "--check 调用了 cli metrics → 会改写跟踪文件"
    assert all("--check" in c for c in calls), \
        "报告任务没有带上 --check"


def test_非check模式会刷新指标表(monkeypatch):
    mod = _load_regen_mod()
    calls = _capture_calls(mod, monkeypatch, ["regen_reports.py"])
    assert any("metrics" in c for c in calls), \
        "正常模式必须刷新权威指标表，否则交付数字会和报告脱节"
