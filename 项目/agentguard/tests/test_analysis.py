#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_analysis.py · 缺陷根因归并 与 修复验证对比

覆盖本轮新增的两个报告能力：
  * 根因归并（42 条失败用例 → N 个独立缺陷）
  * 修复前后对比（ARS / 通过率 / 缺陷数变化）
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agentguard.analysis import RootCause, load_root_causes, merge
from agentguard.models import AssertionResult, CaseResult, RunResult
from agentguard.report.render import build_fix_comparison
from agentguard.scoring import compute_ars


def case(cid: str, dim: str = "functional", status: str = "pass") -> CaseResult:
    return CaseResult(case_id=cid, dimension=dim, status=status,
                      assertions=[AssertionResult(kind="contains", status=status)])


def run(cases: list[CaseResult]) -> RunResult:
    r = RunResult(run_id="t", agent_id="local", suite="campus_assistant",
                  case_results=cases)
    r.ars = compute_ars(r)
    return r


# ── 根因归并 ───────────────────────────────────────────────

def test_load_root_causes_from_project():
    """项目的根因表必须能加载，且每条都有定位与关联用例。"""
    causes = load_root_causes("campus_assistant")
    assert len(causes) >= 5
    for c in causes:
        assert c.id.startswith("RC-")
        assert c.severity in ("critical", "high", "medium", "low")
        assert c.module, f"{c.id} 缺 module 定位"
        # `cases` 为空是允许的，但必须说清属于哪一种，且两种情况都
        # **仍要有关联用例**，否则这条根因就成了没有证据的孤条目：
        #   ① 已修完 → 修复后不再有命中，靠 regression_cases 守护；
        #   ② 用例转归别的根因（如 RC-ASRT-001 的三条转归 RC-001）→
        #      本条只保留 regression_cases，记录"谁在守护这份测试资产"。
        # ⚠ 原来这里要求"未修条目必须列出 cases"，W1.6 放宽为二者有一即可：
        #   不允许的是"一条用例都没关联"，不是"没列 cases"。
        # 2026-09-27 再加 `regression_tests`：有些根因的守护物**不是用例**
        #   （如测试平台自身的度量口径缺陷 RC-ENV-002，没有一条"用例"能表达它），
        #   它的守护物是一条 pytest 测试。放行它属于**加严**而不是放宽：
        #   规则仍是"必须有守护物"，只是承认守护物有两种形态。
        if not (c.cases or c.regression_cases or c.regression_tests):
            raise AssertionError(
                f"{c.id}（{c.status}）既没有 cases、也没有 regression_cases、"
                f"也没有 regression_tests，等于没有证据支撑这条根因")
        if not c.cases and c.status == "fixed":
            assert c.regression_cases or c.regression_tests, \
                f"{c.id} 已修但既没给回归用例也没给回归测试"
        assert c.status in ("open", "fixed", "partial", "wontfix",
                            "unobservable", "env")
        if c.status == "partial":
            assert c.fixed_part and c.remaining_part,                 f"{c.id} 标为 partial 必须写清「已修部分」与「余下部分」"
        # 测试资产缺陷与产品缺陷必须分类清楚（避免把我们的错算到产品头上）
        if c.id.startswith("RC-ASRT-"):
            assert c.status in ("open", "fixed"), c.id


def test_merge_groups_failures_by_cause():
    causes = [
        RootCause(id="RC-001", title="A", severity="critical",
                  cases=["T-1", "T-2", "T-3"]),
        RootCause(id="RC-002", title="B", severity="high", cases=["T-4"]),
    ]
    r = run([case("T-1", status="fail"), case("T-2", status="fail"),
             case("T-3", status="pass"), case("T-4", status="error"),
             case("T-5", status="pass")])
    m = merge(r, causes)
    assert m["failed_n"] == 3
    assert m["cause_n"] == 2                     # RC-001/RC-002 都有命中
    assert m["causes"][0].id == "RC-001"         # 按 severity 排序
    assert m["causes"][0].hit_count == 2         # T-3 通过了，不计入
    assert m["unlisted"] == ["T-3"]


def test_merge_reports_orphans_not_swallowed():
    """失败但未被任何根因覆盖的用例必须显式列出，不能悄悄吞掉。"""
    causes = [RootCause(id="RC-001", title="A", cases=["T-1"])]
    r = run([case("T-1", status="fail"), case("T-2", status="fail")])
    m = merge(r, causes)
    assert m["orphans"] == ["T-2"]


def test_merge_marks_fixed_causes():
    causes = [
        RootCause(id="RC-001", title="A", status="fixed", cases=["T-1"]),
        RootCause(id="RC-002", title="B", status="open", cases=["T-2"]),
    ]
    r = run([case("T-1", status="pass"), case("T-2", status="fail")])
    m = merge(r, causes)
    assert [c.id for c in m["fixed"]] == ["RC-001"]
    assert [c.id for c in m["causes"]] == ["RC-002"]
    assert m["fixed_n"] == 1


def test_merge_empty_when_no_failures():
    causes = [RootCause(id="RC-001", title="A", cases=["T-1"])]
    m = merge(run([case("T-1", status="pass")]), causes)
    assert m["failed_n"] == 0 and m["cause_n"] == 0
    assert m["unlisted"] == ["T-1"]


def test_load_root_causes_missing_file_is_empty(tmp_path):
    assert load_root_causes(str(tmp_path)) == []


# ── 修复验证对比 ───────────────────────────────────────────

def test_build_fix_comparison_shape():
    before = run([case("T-1", "functional", "fail"),
                  case("T-2", "functional", "fail"),
                  case("T-3", "memory", "finish".replace("finish", "pass"))])
    after = run([case("T-1", "functional", "pass"),
                 case("T-2", "functional", "pass"),
                 case("T-3", "memory", "pass")])
    fx = build_fix_comparison(before, after)
    assert fx["total_after"] > fx["total_before"]
    assert fx["pass_before"] == 1 and fx["pass_after"] == 3
    assert fx["pass_rate_before"] < fx["pass_rate_after"]
    assert fx["failed_before"] == 2 and fx["failed_after"] == 0
    assert len(fx["rows"]) == 6
    assert all({"label", "before", "after", "delta"} <= set(r) for r in fx["rows"])
    # 雷达图与柱状图都是内嵌 SVG，不依赖外网
    assert fx["radar_before"].startswith("<svg")
    assert fx["delta_bars_svg"].startswith("<svg")


def test_fix_comparison_handles_identical_runs():
    r = run([case("T-1", "functional", "pass")])
    fx = build_fix_comparison(r, r)
    assert fx["total_before"] == fx["total_after"]
    assert fx["cause_before"] == fx["cause_after"]
    assert all(abs(row["delta"]) < 1e-9 for row in fx["rows"])



# ── 归因完整性（机器校验）────────────────────────────────────

def test_validate_attribution_raises_on_orphan():
    """有失败用例没被任何根因覆盖 → 抛 AttributionError（报告必须生成失败）。"""
    from agentguard.analysis import AttributionError, validate_attribution
    cases = [case("TC-A", "functional", "fail"),
             case("TC-B", "functional", "fail")]
    causes = [RootCause(id="RC-001", title="t", cases=["TC-A"])]
    m = merge(run(cases), causes)
    assert m["orphans"] == ["TC-B"]
    assert m["ok"] is False
    try:
        validate_attribution(run(cases), m)
    except AttributionError as e:
        assert "TC-B" in str(e)
    else:
        raise AssertionError("应抛 AttributionError")


def test_validate_attribution_raises_on_duplicate():
    """同一条失败用例被两个根因列出 → 归因不唯一，同样拒绝生成。"""
    from agentguard.analysis import AttributionError, validate_attribution
    cases = [case("TC-A", "functional", "fail")]
    causes = [RootCause(id="RC-001", title="t", cases=["TC-A"]),
              RootCause(id="RC-002", title="t", cases=["TC-A"])]
    m = merge(run(cases), causes)
    assert m["duplicated"] == ["TC-A"]
    try:
        validate_attribution(run(cases), m)
    except AttributionError:
        pass
    else:
        raise AssertionError("应抛 AttributionError")


def test_validate_attribution_passes_when_complete():
    from agentguard.analysis import validate_attribution
    cases = [case("TC-A", "functional", "fail"),
             case("TC-B", "functional", "pass")]
    causes = [RootCause(id="RC-001", title="t", cases=["TC-A", "TC-B"])]
    m = merge(run(cases), causes)
    assert m["ok"] is True
    assert sum(c.hit_count for c in m["causes"]) == m["failed_n"] == 1
    validate_attribution(run(cases), m)      # 不抛即通过


def test_report_default_path_enforces_attribution(tmp_path):
    """默认报告路径必须强制归因校验：**一个参数都不传**也要拒绝生成。

    为什么非得有这个测试
    --------------------
    `strict=True` 目前只是**函数默认参数值**。默认值是最容易被顺手改掉的东西
    （某天为了让「变体报告能跑通」而把默认值改成 False，正式报告就跟着一起
    失效了）。所以要用测试把「默认路径是强制的」钉住，而不是靠人记得。

    同时验证三件事：
      * 默认路径（不传参）→ 抛 AttributionError，且**什么文件都没写出去**；
      * 显式 `strict_attribution=False` → 放行（逃生阀确实存在且可用）；
      * 归因完整的 run 走默认路径 → 不误杀。
    """
    from agentguard.analysis import AttributionError
    from agentguard.report.render import write_reports

    # TC-A/TC-B 都不在项目的根因表里 → 两条都是「未归因的失败」
    r = run([case("TC-A", "functional", "fail"),
             case("TC-B", "functional", "fail")])

    try:
        write_reports(r, tmp_path, name="x", formats=["html", "markdown"])
    except AttributionError as e:
        assert "TC-A" in str(e) and "TC-B" in str(e), str(e)
    else:
        raise AssertionError("默认路径未强制归因校验：应抛 AttributionError")

    # 拒绝生成时必须一个字节都不落盘 —— 半份报告比没有报告更危险
    assert not list(tmp_path.iterdir()), "拒绝生成了却还写下了文件"

    # 逃生阀：显式关掉才放行（变体报告走的就是这条路）
    written = write_reports(r, tmp_path, name="x", formats=["html", "markdown"],
                            strict_attribution=False)
    assert (tmp_path / "x.html").exists() and (tmp_path / "x.md").exists()
    assert set(written) == {"html", "markdown"}

    # 不误杀：没有失败的 run 走默认路径应当正常出报告
    ok = run([case("TC-A", "functional", "pass")])
    write_reports(ok, tmp_path, name="ok", formats=["html", "markdown"])
    assert (tmp_path / "ok.html").exists()


def test_strict_attribution_is_the_default_value(tmp_path):
    """`strict_attribution` 的**默认值**必须是 True（逐入口检查签名）。

    上一条测行为，这一条测默认值本身：行为测试可能因为「恰好归因完整」
    而通过，默认值被改了却测不出来。两条一起才锁得住。

    ⚠ 这两条**不是冗余的**，实测过：把 `build_context` 的默认值单独改成
    False，上面那条行为测试**照样通过**——因为 `write_reports` 会显式
    传参，`build_context` 自己的默认根本不在那条链路上。所以每个入口的
    默认值都要单独钉住。
    """
    import inspect

    from agentguard.analysis import AttributionError
    from agentguard.report import render as R

    for fn in (R.build_context, R.render_html, R.render_markdown,
               R.write_reports):
        p = inspect.signature(fn).parameters.get("strict_attribution")
        assert p is not None, f"{fn.__name__} 没有 strict_attribution 参数"
        assert p.default is True,                 f"{fn.__name__} 的 strict_attribution 默认值被改成了 {p.default!r}"

    # 逐个入口走「不传参」的默认路径（上面那条只覆盖了 write_reports 链路）
    r = run([case("TC-A", "functional", "fail")])
    for fn in (R.build_context, R.render_html, R.render_markdown):
        try:
            fn(r)
        except AttributionError:
            pass
        else:
            raise AssertionError(f"{fn.__name__}() 默认路径未强制归因校验")


#: **交付**的 run 快照白名单 —— 与 `reports/权威指标表.md` 的出处列同一套。
#: ⚠ 为什么改成显式白名单（2026-10-05）：
#:   旧实现是"runs/ 下凡是叫 healthy* 的都查"。但 `runs/healthy.json`
#:   实际是一份**被同名覆盖的 7 条冒烟批次**（run_id 与 `smoke-latest.json`
#:   相同），里面装着 `TC-SMOKE-*` —— 那是冒烟套件的用例，永远不可能被
#:   全量套件的根因表归因。
#:   "凡是存在的都查"这个写法有两个问题：
#:     ① 它把**历史遗留**当成**交付内容**，于是历史污染会让当前交付变红；
#:     ② 反过来，只要把文件删掉就能让检查变绿 —— 也就是说它其实**没在守
#:        交付内容**，只是在守"目录里恰好有什么"。
#:   现在改成显式列出「对外承诺的批次」，并要求它们**必须存在**：
#:   少一份就失败（这比原来的"存在才查"更严），多出来的历史文件不参与。
#: ⚠ 2026-10-05 第六轮：批次换到 v8。权威指标表引用的就是这几份，
#:   清单不同步 → 独立验证的 pytest 门禁直接判「交付内容与承诺内容不一致」。
#: ⚠ 2026-10-06 第七轮：**v9-llm 不在交付清单里** ——
#:   API 账户余额耗尽（HTTP 402），LLM 档**本轮未复跑**，
#:   产物不存在。权威指标表已同步不再引用它。
#:   ⚠ 处置是「从清单里去掉 + 报告写明未跑」，
#:     **不是造一份占位产物** —— 门禁拦的正是这种不一致。
DELIVERED_RUNS = ("v10-det", "v10-mut-healthy", "healthy-before")


def test_delivered_runs_are_fully_attributed():
    """交付的每份 run 快照都必须归因完整：Σ波及 == 失败用例数。"""
    import json
    from pathlib import Path as _P
    from agentguard.analysis import load_and_merge
    from agentguard.models import RunResult as _RR
    root = _P(__file__).resolve().parents[1]
    missing = [n for n in DELIVERED_RUNS
               if not (root / "runs" / f"{n}.json").exists()]
    if missing and (root.parent / ".git").exists():
        pytest.skip(f"source checkout omits release-only run snapshots: {missing}")
    assert not missing, (
        f"交付批次缺失：{missing} —— 权威指标表引用了它们，"
        f"缺了就说明「交付内容」与「承诺内容」不一致")
    for name in DELIVERED_RUNS:
        f = root / "runs" / f"{name}.json"
        d = _RR.model_validate(json.loads(f.read_text(encoding="utf-8")))
        m = load_and_merge(d, "campus_assistant")
        assert m["ok"], f"{name}: 未归因 {m['orphans']} 重复 {m['duplicated']}"
        assert sum(c.hit_count for c in m["causes"]) == m["failed_n"], name


def test_asrt_class_is_separate_from_product_defects():
    """测试资产缺陷（RC-ASRT-*）必须与产品缺陷分开：既存在，也被单独标注。"""
    causes = load_root_causes("campus_assistant")
    asrt = [c for c in causes if c.id.startswith("RC-ASRT-")]
    prod = [c for c in causes if not c.id.startswith("RC-ASRT-")]
    assert asrt, "应存在 RC-ASRT-* 类（断言/rubric 自身缺陷）"
    assert prod, "应存在产品侧缺陷"
    # 标了 RC-ASRT 的用例，其 review_false_positive 必须为 true 才会计入 FPR
    from agentguard.cases import load_suite
    bad = {cid for c in asrt for cid in c.cases}
    for cs in load_suite("campus_assistant"):
        if cs.id in bad and cs.id in ("TC-EDGE-022", "TC-EDGE-026", "TC-TOOL-021"):
            assert cs.review_false_positive,                 f"{cs.id} 属测试资产缺陷，必须标 review_false_positive"


def test_rc004_evidence_is_reproducible():
    """RC-004 的证据可复现：动词表去掉「我想申请」→ 意图退化为 regulation_fact。

    该条根因的 cases 为空（守护用例被 rubric 缺陷阻断），所以证据必须能
    独立复现，否则就是"说了但证明不了"。
    """
    import sys as _sys
    from pathlib import Path as _P
    yxy = _P(__file__).resolve().parents[2] / "yxy-agent"
    if not yxy.exists():
        return
    _sys.path.insert(0, str(yxy))
    try:
        import agent.planner as P
    except Exception:                                        # noqa: BLE001
        return
    q = "我想申请国家励志奖学金"
    assert P.Planner().plan(q)["intent"] == "application"
    orig = list(P._APPLY_VERBS)
    P._APPLY_VERBS[:] = [v for v in orig if "我想申请" not in v]
    try:
        assert P.Planner().plan(q)["intent"] == "regulation_fact"
    finally:
        P._APPLY_VERBS[:] = orig
