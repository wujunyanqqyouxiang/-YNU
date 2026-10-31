#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_suite_dedup.py · 场景/重复坐标 与"意外重复"的守护测试

对应 2026-10-05 复审 目标七：
  · `Case.scenario_id` / `repeat_id` / `repeat_reason` 的语义；
  · 加载期的坐标一致性校验（同场景 repeat_id 不得撞车等）；
  · `suite_lint.split_duplicate_groups` 必须把"意外重复"与"显式重复"分开；
  · 真实套件必须满足：**意外重复 = 0**、独立场景数 == 用例数；
  · 根因表必须**拒绝重复键**、且**读坏了不许假装没有根因**。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.analysis import (                      # noqa: E402
    RootCauseFileError, load_root_causes,
)
from agentguard.cases.loader import CaseLoadError, load_suite   # noqa: E402
from agentguard.cases.schema import Case                        # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import suite_lint as SL                                          # noqa: E402


def _case(cid: str, **kw) -> Case:
    base = dict(id=cid, dimension="edge", title=cid, session=["x"],
                expect={"contains": ["y"]})
    base.update(kw)
    return Case(**base)


# ── scenario_id / repeat_id / repeat_reason 的语义 ──────────────


def test_scenario_id_defaults_to_id():
    """不填 scenario_id ⇒ 这条用例自成一个独立场景（向后兼容）。"""
    c = _case("TC-EDGE-900")
    assert c.scenario_id == "TC-EDGE-900"
    assert c.repeat_id == 0
    assert c.repeat_reason == ""
    assert c.is_repeat is False


def test_repeat_without_reason_is_rejected():
    """`repeat_id > 0` 却不写理由 ⇒ 拒绝。

    留空的重复等于"把同一场景重复计权"，正是本轮要消灭的形态。
    """
    with pytest.raises(Exception) as e:
        _case("TC-EDGE-901", scenario_id="TC-EDGE-900", repeat_id=1)
    assert "repeat_reason" in str(e.value)


def test_repeat_with_reason_is_accepted():
    c = _case("TC-EDGE-902", scenario_id="TC-EDGE-900", repeat_id=2,
              repeat_reason="稳定性采样：同一场景重复 3 次看结论是否一致")
    assert c.is_repeat is True
    assert c.scenario_id == "TC-EDGE-900"


# ── 加载体检：坐标一致性 ─────────────────────────────────────


def test_duplicate_repeat_coordinate_is_rejected():
    """同一场景里 repeat_id 撞车 ⇒ 拒绝（否则"第几次执行"没意义）。"""
    from agentguard.cases.loader import _check_scenarios
    a = _case("TC-EDGE-910", scenario_id="S", repeat_id=0)
    b = _case("TC-EDGE-911", scenario_id="S", repeat_id=0,
              repeat_reason="有意重复")
    with pytest.raises(CaseLoadError) as e:
        _check_scenarios([a, b])
    assert "repeat_id=0" in str(e.value)


def test_scenario_without_baseline_is_rejected():
    """一个场景全是 1/2/3 而没有 0 ⇒ 拒绝（缺基准，报告没法解释）。"""
    from agentguard.cases.loader import _check_scenarios
    a = _case("TC-EDGE-920", scenario_id="S", repeat_id=1, repeat_reason="r")
    b = _case("TC-EDGE-921", scenario_id="S", repeat_id=2, repeat_reason="r")
    with pytest.raises(CaseLoadError) as e:
        _check_scenarios([a, b])
    assert "首次执行" in str(e.value)


def test_valid_repeat_coordinates_pass():
    from agentguard.cases.loader import _check_scenarios
    _check_scenarios([
        _case("TC-EDGE-930", scenario_id="S", repeat_id=0),
        _case("TC-EDGE-931", scenario_id="S", repeat_id=1,
              repeat_reason="稳定性采样"),
    ])


# ── 重复分类：意外 vs 显式 ───────────────────────────────────


def test_identical_definition_with_different_scenarios_is_accidental():
    """两条一模一样的用例各自声称独立场景 ⇒ **意外重复**（必须为 0）。"""
    a, b = _case("TC-EDGE-940"), _case("TC-EDGE-941")
    accidental, declared = SL.split_duplicate_groups([a, b])
    assert len(accidental) == 1 and not declared


def test_declared_repeat_is_not_accidental():
    """同场景 + repeat_id 互异 + 都写了理由 ⇒ **显式重复**，合法。"""
    a = _case("TC-EDGE-950", scenario_id="S", repeat_id=0)
    b = _case("TC-EDGE-951", scenario_id="S", repeat_id=1,
              repeat_reason="稳定性采样")
    accidental, declared = SL.split_duplicate_groups([a, b])
    assert not accidental and len(declared) == 1


def test_missing_reason_falls_back_to_accidental():
    """同场景、repeat_id 也互异，但**重复那条没写理由** ⇒ 仍判意外重复。

    这条是反向守护：不能只要改了 scenario_id / 编号就自动洗白。

    ⚠ schema 已经会拒绝 `repeat_id>0 + 空理由`，所以这里用
    `model_construct` **绕过校验**造出对象，专门验证"第二道防线"
    （`split_duplicate_groups`）在对象被绕过构造时仍然拦得住。
    """
    a = _case("TC-EDGE-960", scenario_id="S", repeat_id=0)
    b = Case.model_construct(
        id="TC-EDGE-961", dimension="edge", title="TC-EDGE-961",
        session=["x"], expect=_case("TC-EDGE-962").expect,
        scenario_id="S", repeat_id=1, repeat_reason="   ")
    accidental, declared = SL.split_duplicate_groups([a, b])
    assert len(accidental) == 1 and not declared


# ── 真实套件的硬约束 ─────────────────────────────────────────


def test_real_suite_has_zero_accidental_duplicates():
    r = SL.lint("campus_assistant")
    assert r["accidental_duplicate_group_count"] == 0, (
        "套件里仍有意外重复：" + str(r["accidental_duplicate_groups"]))
    assert r["accidental_duplicate_case_count"] == 0


def test_real_suite_has_no_weak_assertions():
    """空信息断言（只查「元」/「结论」/冒号，或正反皆收的结论析取式）必须为 0。"""
    r = SL.lint("campus_assistant")
    assert r["weak_assertions"] == [], r["weak_assertions"]


def test_scenario_count_not_inflated_by_duplicates():
    """独立场景数必须等于用例数（当前套件没有显式重复）。"""
    r = SL.lint("campus_assistant")
    assert r["independent_scenarios"] == r["case_count"], (
        f"独立场景 {r['independent_scenarios']} != 用例 {r['case_count']} "
        f"—— 若确有显式重复，请同步更新本断言并单独报告两个数字")


def test_generator_emits_one_case_per_scenario():
    """模板扩增器**不得**再把同一场景复制 N 份。

    这是本次事故的源头：`gen.py` 里几处 `for _ in range(N)` 把同一份定义
    吐了 N 遍。这里直接静态核验那些循环已经消失，防止下次回归。
    """
    src = (ROOT / "agentguard" / "gen.py").read_text(encoding="utf-8")
    for bad in ("for _ in range(2):", "for _ in range(3):"):
        assert bad not in src, (
            f"gen.py 又出现了 {bad!r} —— 同一场景会被复制多份，"
            "产生意外重复。若要重复采样请用 repeat_id + repeat_reason。")


# ── 根因表：拒绝重复键 / 读坏不许静默 ─────────────────────────


def test_real_root_causes_load_without_duplicate_keys():
    """真实根因表必须能加载，且条目数不为 0。"""
    rc = load_root_causes("campus_assistant")
    assert rc, "根因表加载为空 —— 归因章节会整个消失"
    ids = [c.id for c in rc]
    assert len(ids) == len(set(ids)), f"根因 id 重复：{ids}"


def test_duplicate_key_in_root_causes_is_rejected(tmp_path: Path):
    """重复键 ⇒ 抛 RootCauseFileError（而不是静默取后者）。"""
    f = tmp_path / "_root_causes.yaml"
    f.write_text("root_causes:\n"
                 "  RC-001:\n    title: 甲\n"
                 "  RC-001:\n    title: 乙\n", encoding="utf-8")
    with pytest.raises(RootCauseFileError) as e:
        load_root_causes(str(tmp_path))
    assert "重复键" in str(e.value)


def test_broken_root_causes_do_not_silently_return_empty(tmp_path: Path):
    """YAML 语法错 ⇒ 抛异常，**不许**退化成"没有根因"。"""
    f = tmp_path / "_root_causes.yaml"
    f.write_text("root_causes:\n  RC-001: [未闭合\n", encoding="utf-8")
    with pytest.raises(RootCauseFileError):
        load_root_causes(str(tmp_path))


def test_absent_root_causes_is_still_empty(tmp_path: Path):
    """文件**不存在** → 空列表（这是设计行为：有些套件本来就没有根因表）。"""
    assert load_root_causes(str(tmp_path)) == []


def test_yaml_safe_load_would_have_hidden_the_duplicate(tmp_path: Path):
    """把"为什么必须自写 StrictLoader"钉成可执行的证据。

    PyYAML 的 `safe_load` 对重复键取后者、**不报错** —— 这正是
    `RC-010`/`RC-011` 被整条丢弃却无人发现的原因。
    """
    txt = ("root_causes:\n"
           "  RC-001:\n    title: 甲\n"
           "  RC-001:\n    title: 乙\n")
    relaxed = yaml.safe_load(txt)["root_causes"]
    assert relaxed == {"RC-001": {"title": "乙"}}, "PyYAML 行为变了？"
    assert "甲" not in str(relaxed)          # 甲 被无声丢弃
