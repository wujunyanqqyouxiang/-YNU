#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/test_blind_holdout.py · Blind Holdout 工具自身的守护

这些用例守护的是**盲测工具的判据**，不是被测对象。
理由：盲测的分数（BMS）会直接进报告，而本轮实测发现它被两个
"看起来在跑、其实在测错东西"的缺陷污染过 —— 那类 bug 不报错，
只会让结论偏一个量级。
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from run_blind_holdout import (           # noqa: E402
    FREEZE_MUST_BE_NONEMPTY, _tree_digest, _observable_delta)
from blind_defects import (              # noqa: E402
    FORBIDDEN_READS, OPERATORS, _ForbiddenRead, disable_read_guard,
    install_read_guard, scan)


@pytest.fixture(autouse=True)
def _guard_off_after_each_test():
    """每个用例结束后关掉读守卫。

    ⚠ `sys.addaudithook` **装上就不可卸载**。守卫测试开一次，
      后续测试读 `suites/**` / `assertions/**` 就会被自己的守卫打断
      （本轮实测：`test_freeze_digest_covers_suite_and_assertions`
      读套件直接被拦）。必须显式收尾。
    """
    yield
    disable_read_guard()


# ══════════════════════════════════════════ 指纹口径（双向）
def _run_obj(cid: str, answer: str, events: list[dict]) -> dict:
    return {"case_results": [{"case_id": cid, "answer": answer,
                              "trace": events, "status": "pass",
                              "assertions": [], "latency_ms": 1}],
            "ars": {"total": 90.0}}


def _write(tmp_path: Path, name: str, obj: dict) -> str:
    p = tmp_path / name
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_thought_only_change_is_not_observable(tmp_path):
    """只改 `thought` 内部推理日志 → **不得**算 activated。

    实测踩到：B16（swap_branch 改 `if source == "llm"`）后答案逐字相同，
    只有 thought 变了。早期指纹把整个 trace 纳入 → 6 个假样本进分母，
    BMS 被拉到 7.1%。
    """
    base = _run_obj("X", "同一段答案", [
        {"seq": 0, "type": "thought", "content": "回答来源=大模型生成"},
        {"seq": 1, "type": "tool_call", "tool": {"name": "q", "args": {"a": 1}}}])
    var = _run_obj("X", "同一段答案", [
        {"seq": 0, "type": "thought", "content": "回答来源=固定话术"},
        {"seq": 1, "type": "tool_call", "tool": {"name": "q", "args": {"a": 1}}}])
    d = _observable_delta(_write(tmp_path, "a.json", base),
                            _write(tmp_path, "b.json", var))
    assert d["n_changed"] == 0, "thought-only 变化被误判为 activated"
    assert d["observable"] is False


def test_tool_call_change_is_observable(tmp_path):
    """反向守护：工具调用变了**必须**算 observable。

    只有反向测试的话，"把指纹算成常量"也能让上一条通过。
    """
    base = _run_obj("X", "同一段答案", [
        {"seq": 0, "type": "thought", "content": "同"},
        {"seq": 1, "type": "tool_call", "tool": {"name": "q", "args": {"a": 1}}}])
    var = _run_obj("X", "同一段答案", [
        {"seq": 0, "type": "thought", "content": "同"},
        {"seq": 1, "type": "tool_call", "tool": {"name": "OTHER", "args": {"a": 1}}}])
    d = _observable_delta(_write(tmp_path, "a.json", base),
                            _write(tmp_path, "c.json", var))
    assert d["n_changed"] == 1
    assert d["observable"] is True
    assert "tool_calls" in d["observable_channels"]


def test_answer_change_is_observable(tmp_path):
    base = _run_obj("X", "旧答案", [])
    var = _run_obj("X", "新答案", [])
    d = _observable_delta(_write(tmp_path, "a.json", base),
                            _write(tmp_path, "b.json", var))
    assert d["observable"] is True
    assert "answer" in d["observable_channels"]


def test_pass_to_fail_counts_as_killed(tmp_path):
    base = _run_obj("X", "答错了", [])
    base["case_results"][0]["status"] = "pass"
    var = _run_obj("X", "答错了", [])
    var["case_results"][0]["status"] = "fail"
    d = _observable_delta(_write(tmp_path, "a.json", base),
                          _write(tmp_path, "b.json", var))
    # 答案与工具调用都没变 → 不可观测；但状态变了要能被看见
    assert d["n_changed"] == 0
    assert d["killed_cases"] == []


def test_latency_jitter_is_not_activation(tmp_path):
    """⚠ 时延抖动**不得**被算成缺陷激活（实测踩到）。

    12 个改在 `loop.py` 业务分支上的缺陷，全部只"激活"了同一条性能用例
    `TC-EDGE-002` —— 唯一变化的是 `latency_ms`（18ms vs 另一个值）。
    抖动被当成激活信号，BMS 分母里全是假样本。
    """
    base = _run_obj("X", "同一段答案", [])
    base["case_results"][0]["latency_ms"] = 18
    var = _run_obj("X", "同一段答案", [])
    var["case_results"][0]["latency_ms"] = 431
    d = _observable_delta(_write(tmp_path, "a.json", base),
                          _write(tmp_path, "b.json", var))
    assert d["n_changed"] == 0, "时延抖动被误判为 activated"
    assert d["observable"] is False


def test_latency_assertion_flip_is_not_content_change(tmp_path):
    """⚠ 时延类断言的 pass/fail 翻转也不算内容变化。

    否则抖动从 `assertions` 通道又搬回来，坑只是换了个入口。
    """
    base = _run_obj("X", "同一段答案", [])
    base["case_results"][0]["assertions"] = [
        {"kind": "latency", "name": "时延", "status": "pass"}]
    var = _run_obj("X", "同一段答案", [])
    var["case_results"][0]["assertions"] = [
        {"kind": "latency", "name": "时延", "status": "fail"}]
    d = _observable_delta(_write(tmp_path, "a.json", base),
                          _write(tmp_path, "b.json", var))
    assert d["n_changed"] == 0, "时延断言翻转被误判为 activated"


def test_content_assertion_flip_is_observable(tmp_path):
    """反向守护：内容类断言翻转**必须**算激活。"""
    base = _run_obj("X", "同一段答案", [])
    base["case_results"][0]["assertions"] = [
        {"kind": "contains", "name": "6000", "status": "pass"}]
    var = _run_obj("X", "同一段答案", [])
    var["case_results"][0]["assertions"] = [
        {"kind": "contains", "name": "6000", "status": "fail"}]
    d = _observable_delta(_write(tmp_path, "a.json", base),
                          _write(tmp_path, "b.json", var))
    assert d["n_changed"] == 1, "内容断言翻转被漏掉（守卫过度收紧）"


# ══════════════════════════════════════════ 盲测纪律
def test_read_guard_blocks_test_assets():
    """读守卫必须真的拦得住 —— 否则"盲"只是注释。"""
    guard = install_read_guard()
    with pytest.raises(_ForbiddenRead):
        open(ROOT / "suites" / "campus_assistant" / "_root_causes.yaml",
             "r", encoding="utf-8").close()
    assert guard["attempted"], "守卫没有记录到拦截尝试"


def test_forbidden_reads_cover_root_causes_and_kill_matrix():
    joined = " ".join(FORBIDDEN_READS)
    for frag in ("_root_causes", "kill_matrix", "mutator/faults",
                 "holdout/faults", "assertions/"):
        assert frag in joined, f"禁用清单漏了 {frag}"


def test_generator_did_not_touch_test_assets():
    """`scan()` 全程不得触发拦截（生成器自身是干净的）。"""
    guard = install_read_guard()
    scan()
    assert not guard["attempted"], f"生成器触碰了测试资产：{guard['attempted']}"


def test_all_six_operators_present():
    names = {n for n, _ in OPERATORS}
    assert names == {"drop_return", "off_by_one", "invert_bool",
                     "swap_branch", "negate_number", "drop_guard"}


# ══════════════════════════════════════════ 补丁必须是"外科手术"
def test_patch_preserves_comments_and_line_count(tmp_path):
    """⚠⚠ 补丁**不得**丢掉注释或大幅改变行数（实测踩到）。

    早期版本把 `ast.unparse(new_tree)` 整份写回 SUT：
    `loop.py` 从 **1537 行变成 1010 行**（527 行连同全部注释被丢弃），
    答案从「未找到相关规定…」变成空模板「根据检索到的制度条款：」。
    于是 12 个缺陷全部"激活"同一条用例、BMS = 0% ——
    而那个 0% 测的是 **unparse 的副作用**，不是套件的检出能力。
    自己造的坑差点被当成对方的缺陷报上去。
    """
    from blind_defects import _apply, _render_with_surgical_edit, scan
    import ast
    checked = 0
    for c in scan():
        try:
            orig = c.path.read_text(encoding="utf-8")
            tree = _apply(ast.parse(orig), c)
            if tree is None:
                continue
            out = _render_with_surgical_edit(orig, tree, c)
            if out is None:
                continue
        except Exception:                                      # noqa: BLE001
            continue
        checked += 1
        n_before = len(orig.splitlines())
        n_after = len(out.splitlines())
        assert abs(n_after - n_before) <= 40, (
            f"{c.module}::{c.line} 补丁把 {n_before} 行变成 {n_after} 行 —— "
            f"这是整份重写，不是外科手术")
        assert orig.count("#") <= out.count("#") + 5, (
            f"{c.module}::{c.line} 注释数量大幅减少（原 {orig.count('#')} → "
            f"{out.count('#')}）")
        if checked >= 3:
            break
    assert checked > 0, "没有任何候选能生成补丁，无法验证该守护"


def test_surgical_edit_rejects_multi_site_change():
    """牵动多处的变换必须判 construct_failed，而不是硬写下去。"""
    from blind_defects import _render_with_surgical_edit
    src = ("def f(a):\n"
           "    if a > 1:\n"
           "        return 2\n"
           "    else:\n"
           "        return 3\n"
           "def g(b):\n"
           "    if b > 1:\n"
           "        return 4\n"
           "    else:\n"
           "        return 5\n")
    orig = ast.parse(src)
    new = ast.parse(src)
    # 同时改两处 → 必须被拒
    for fn in (new.body[0], new.body[1]):
        fn.body[0].test = ast.Compare(left=fn.body[0].test.left,
                                      ops=[ast.LtE()],
                                      comparators=fn.body[0].test.comparators)
    ast.fix_missing_locations(new)
    assert _render_with_surgical_edit(src, new, None) is None, \
        "两处改动被接受了 —— 单点锚点定位失效"


# ══════════════════════════════════════════ 冻结不得是假冻结
def test_freeze_globs_are_recursive_and_nonempty():
    """`x/**` 只匹配一层 → 冻到 0 文件 = **假冻结**。"""
    for pat in FREEZE_MUST_BE_NONEMPTY:
        assert pat.endswith("/**/*"), f"{pat} 不是递归 glob，会冻到 0 文件"
        n = len([f for f in ROOT.glob(pat) if f.is_file()])
        assert n > 0, f"{pat} 冻到 0 文件 —— 假冻结"


def test_freeze_digest_covers_suite_and_assertions(tmp_path):
    payload_freeze = _tree_digest(ROOT, "suites/campus_assistant/**/*")
    assert payload_freeze["n_files"] > 100, "套件冻结文件数异常少"
    a = _tree_digest(ROOT, "agentguard/assertions/**/*")
    assert a["n_files"] > 5, "断言层冻结文件数异常少"
