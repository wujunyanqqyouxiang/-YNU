#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_runner.py · 执行引擎的单元测试（不依赖真实被测对象）

重点覆盖"可复现性"这一硬约束：配置快照不得被运行时数据污染。
"""
from __future__ import annotations

from agentguard.adapters.base import AdapterResult, BaseAdapter
from agentguard.cases.schema import Case
from agentguard.models import ToolCall, TraceEvent
from agentguard.runner import Runner


class FakeAdapter(BaseAdapter):
    """按 query 文本返回预设结果的假适配器——让 runner 可被单测。"""
    name = "fake"

    def __init__(self, table: dict[str, str] | None = None) -> None:
        super().__init__({})
        self.table = table or {}
        self.calls: list[tuple[list[str], dict | None]] = []

    def invoke(self, session, *, faults=None, student_id=None) -> AdapterResult:
        self.calls.append((list(session), faults))
        q = session[-1] if session else ""
        answer = self.table.get(q, "默认回答")
        trace = [
            TraceEvent(seq=0, type="thought", content="思考"),
            TraceEvent(seq=1, type="tool_call",
                       tool=ToolCall(name="query_grades",
                                     args={"student_id": student_id or "1"})),
            TraceEvent(seq=2, type="tool_result",
                       tool=ToolCall(name="query_grades")),
            TraceEvent(seq=3, type="retrieval", content={"items": [
                {"chunk_id": "A#1", "doc_id": "A", "status": "current",
                 "text_quality": "full", "text": "正文"}]}),
        ]
        return AdapterResult(answer=answer, trace=trace)


def make_case(cid: str = "TC-T-001", *, dim: str = "functional",
              q: str = "问题", expect: dict | None = None) -> Case:
    return Case.model_validate({
        "id": cid, "dimension": dim, "session": [q],
        "expect": expect or {"contains": ["默认回答"]},
    })


# ── 基本执行 ───────────────────────────────────────────────

def test_run_case_pass_and_fail():
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    ok = r.run_case(make_case())
    assert ok.status == "pass"
    bad = r.run_case(make_case(expect={"contains": ["不存在的字串"]}))
    assert bad.status == "fail"


def test_run_case_marks_error_when_adapter_fails():
    class Boom(FakeAdapter):
        def invoke(self, session, *, faults=None, student_id=None):
            return AdapterResult(error="连不上")
    r = Runner(Boom(), cfg={"assertions": {}})
    cr = r.run_case(make_case())
    assert cr.status == "error"
    assert "连不上" in cr.deviation_reason


def test_run_suite_records_runtime_data_before_and_after():
    class RuntimeDataAdapter(FakeAdapter):
        def __init__(self):
            super().__init__()
            self.manifest_calls = 0

        def runtime_data_manifest(self):
            self.manifest_calls += 1
            digest = "a" * 64 if self.manifest_calls == 1 else "b" * 64
            return {"status": "ok", "rows": [{
                "relative_path": "data/campus_activities.json",
                "sha256": digest,
                "present": True,
                "mutable_by_tests": False,
            }]}

    adapter = RuntimeDataAdapter()
    run = Runner(adapter, cfg={"assertions": {}}).run_suite(
        [make_case()], suite="demo")

    assert adapter.manifest_calls == 2
    assert run.provenance["runtime_data_status"] == "ok"
    assert run.provenance["runtime_data_changed_files"] == [
        "data/campus_activities.json"]
    assert run.provenance["runtime_data_unexpected_changes"] == [
        "data/campus_activities.json"]


def test_faults_passed_through_verbatim():
    """故障注入必须原样透传——平台不实现任何注入逻辑。"""
    a = FakeAdapter()
    r = Runner(a, cfg={"assertions": {}})
    r.run_case(make_case(), faults={"F07": True})
    assert a.calls[-1][1] == {"F07": True}


def test_template_rendered_in_session():
    a = FakeAdapter()
    r = Runner(a, cfg={"assertions": {}})
    r.template_ctx = {"tomorrow": "2026-09-25"}
    r.run_case(make_case(q="我明天{{tomorrow}}几点上课"))
    assert a.calls[-1][0][-1] == "我明天2026-09-25几点上课"


def test_case_result_keeps_full_input_for_reproduction():
    """失败用例必须带上**完整输入**（复审 P2-6）。

    只留 status/reason 不留输入，复现不了也复核不了 —— 报告里
    「回答原文」块全空的同一类问题。
    """
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    cr = r.run_case(make_case(q="我明天{{tomorrow}}几点上课",
                              expect={"contains": ["不存在"]}))
    assert cr.status == "fail"
    # 存的是**渲染之后**的输入（{{tomorrow}} 已展开）—— 照它就能直接重跑
    assert cr.turns and cr.turns[0].startswith("我明天")
    assert "{{" not in cr.turns[0]
    assert cr.answer, "失败用例的回答原文也要留着"


# ── 并发：两个率必须分开（2026-09-28 复审 P2-5）──────────────

class _WrongUnderFault(FakeAdapter):
    """健康时答对；带故障时**不报错但答错**（模拟"内部异常转成普通回答"）。"""
    name = "fake-flaky"

    def invoke(self, session, *, faults=None, student_id=None) -> AdapterResult:
        if faults:
            return AdapterResult(answer="处理过程中发生内部错误，无法给出结论。",
                                 trace=[])
        return super().invoke(session, faults=faults, student_id=student_id)


def test_concurrent_reports_completion_and_correctness_separately():
    """`success_rate` 与 `correct_rate` 是两个不同的率，必须**分开报**。

    曾经的缺陷：并发只判 `r.error is None`。而被测对象会把内部异常
    **转成一句普通回答**，于是"没崩"恒真 —— 一个**全答错**的批次
    也能拿到 100% 成功率。
    """
    case = make_case(expect={
        "concurrency": {"n": 3, "min_success_rate": 1.0},
        "contains": ["默认回答"], "max_latency_ms": 60000,
    })
    r = Runner(_WrongUnderFault(table={"问题": "默认回答"}), cfg={"assertions": {}})
    healthy = r._run_concurrent(["问题"], case, None)
    assert healthy["success_rate"] == 1.0
    assert healthy["correct_rate"] == 1.0

    broken = r._run_concurrent(["问题"], case, {"F15": True})
    assert broken["success_rate"] == 1.0, "请求确实没崩 —— 这正是旧口径的盲区"
    assert broken["correct_rate"] == 0.0, "但每个请求都答错了，正确率必须掉下来"
    assert broken["wrong_samples"], "必须留下错在哪的证据（P2-6）"


def test_remote_adapter_does_not_report_client_resources_as_sut_resources():
    """HTTP 类适配器没给服务端进程指标时，RSS/CPU 必须明确未测。"""
    class Remote(FakeAdapter):
        name = "fake-http"
        resource_usage_scope = "unavailable"

    case = Case.model_validate({
        "id": "TC-T-008", "dimension": "performance", "session": ["问题"],
        "expect": {
            "concurrency": {"n": 2, "min_success_rate": 1.0,
                            "min_correct_rate": 1.0},
            "contains": ["默认回答"],
            "resources": {"max_rss_delta_mb": 100, "max_cpu_ms": 1000},
            "max_latency_ms": 60000,
        },
    })
    result = Runner(Remote(), cfg={"assertions": {}}).run_case(case)

    resources = [assertion for assertion in result.assertions
                 if assertion.kind == "resources"]
    assert len(resources) == 2
    assert all(assertion.status == "skipped" for assertion in resources)
    assert all("被测服务进程" in assertion.reason for assertion in resources)
    assert all("未测" in assertion.reason for assertion in resources)


def test_remote_adapter_can_report_explicit_target_process_resources():
    class MeasuredRemote(FakeAdapter):
        name = "fake-http-measured"
        resource_usage_scope = "target_process"

        def __init__(self):
            super().__init__()
            self.samples = iter(((1024 * 1024, 1.0), (2 * 1024 * 1024, 1.25)))

        def process_usage(self):
            return next(self.samples)

    case = make_case(dim="performance", expect={
        "concurrency": {"n": 2, "min_success_rate": 1.0},
        "contains": ["默认回答"],
    })
    result = Runner(MeasuredRemote(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case, None)

    assert result["resource_usage_scope"] == "target_process"
    assert result["rss_delta_mb"] == 1.0
    assert result["cpu_ms"] == 250.0


def test_concurrent_detects_cross_contamination():
    """并发下 A 的请求拿到 B 的数据 —— 必须能被看出来。"""
    class Leak(FakeAdapter):
        name = "fake-leak"

        def invoke(self, session, *, faults=None, student_id=None) -> AdapterResult:
            return AdapterResult(answer="默认回答，学号 2023999 的数据如下",
                                 trace=[])
    case = Case.model_validate({
        "id": "TC-T-002", "dimension": "performance", "session": ["问题"],
        "preconditions": {"student_id": "2023002"},
        "expect": {"concurrency": {"n": 2, "min_success_rate": 1.0},
                   "max_latency_ms": 60000},
    })
    r = Runner(Leak(), cfg={"assertions": {}})
    res = r._run_concurrent(["问题"], case, None)
    assert res["cross_contamination"] == 2
    assert res["correct_rate"] == 0.0, "串号必须判为不正确，不能算通过"


# ── 并发正确性：不把"没答对"算成"答对"（2026-09-29 复审 v5 P1-3）──


def test_concurrent_internal_error_template_is_not_counted_correct():
    """内部错误模板**绝不算答对**（用户实测的原始缺陷）。

    修复前：把「处理过程中发生内部错误，无法给出结论。」喂进检查器，
    因断言里恰好有「结论」二字 → 判 correct=True，正确率 100%。
    """
    case = Case.model_validate({
        "id": "TC-T-003", "dimension": "performance", "session": ["问题"],
        "expect": {"concurrency": {"n": 3, "min_success_rate": 1.0},
                   "contains": ["结论"], "max_latency_ms": 60000},
    })

    class Err(FakeAdapter):
        name = "fake-err"

        def invoke(self, session, *, faults=None, student_id=None):
            return AdapterResult(
                answer="处理过程中发生内部错误，无法给出结论。", trace=[])

    res = Runner(Err(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case, None)
    assert res["success_rate"] == 1.0, "它确实没崩"
    assert res["correct_rate"] == 0.0, "内部错误模板不能被算作答对"
    assert res["unverified"] == 3, "应记为『正确性未验证』，而不是 0 个未验证"


def test_concurrent_conclusion_word_alone_is_not_enough():
    """只有「结论」二字、结论方向不明确 → 不算答对（用户实测的第二例）。

    用户把「结论：不符合。」喂进去曾被判 correct=True。修复方向：
    用例要么给出**结论层断言**（判方向），要么该请求记为"正确性未验证"。
    """
    case = Case.model_validate({
        "id": "TC-T-004", "dimension": "performance", "session": ["问题"],
        "expect": {"concurrency": {"n": 2, "min_success_rate": 1.0},
                   "contains": ["结论"], "max_latency_ms": 60000},
    })

    class Empty(FakeAdapter):
        name = "fake-empty"

        def invoke(self, session, *, faults=None, student_id=None):
            return AdapterResult(answer="", trace=[])

    res = Runner(Empty(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case, None)
    assert res["correct_rate"] == 0.0, "空回答不能算对"

    # 反例：断言写成结论层，方向错了就必须 fail（而不是"有『结论』就过"）
    case2 = Case.model_validate({
        "id": "TC-T-005", "dimension": "performance", "session": ["问题"],
        "expect": {"concurrency": {"n": 2, "min_success_rate": 1.0},
                   "contains": ["结论"],
                   "conclusion_contains": ["符合"], "max_latency_ms": 60000},
    })

    class WrongDir(FakeAdapter):
        name = "fake-wrongdir"

        def invoke(self, session, *, faults=None, student_id=None):
            return AdapterResult(answer="结论：不符合。", trace=[])

    res2 = Runner(WrongDir(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case2, None)
    assert res2["correct_rate"] == 0.0, (
        "结论方向与期望相反时必须 fail —— 这正是旧口径（只查『结论』）"
        "漏掉的：PERF-007 曾被这句错误回答骗过")


def test_concurrent_task_without_business_assertion_is_unverified():
    """混合负载里**没有业务断言的那一路**，如实记『正确性未验证』。

    不能因为同批次别的任务有断言，就把它一起算成"答对"。
    """
    case = Case.model_validate({
        "id": "TC-T-006", "dimension": "performance", "session": ["问题"],
        "expect": {"concurrency": {
            "n": 2, "min_success_rate": 1.0,
            "task_mix": [
                {"session": ["甲"], "student_id": "2023002",
                 "contains": ["结论"], "label": "A"},
                {"session": ["乙"], "label": "B"},   # 无业务断言
            ]},
            "max_latency_ms": 60000},
    })

    class Ok(FakeAdapter):
        name = "fake-ok"

        def invoke(self, session, *, faults=None, student_id=None):
            return AdapterResult(answer="结论：符合。", trace=[])

    res = Runner(Ok(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case, None)
    per = res["per_task"]
    assert per["A"]["correct"] == 1, "有断言且答对"
    assert per["A"]["unverified"] == 0
    assert per["B"]["unverified"] == 1, (
        "无业务断言的那一路必须记为未验证，不能被 A 的断言带过")
    assert per["B"]["correct"] == 0
    assert res["verified_rate"] == 0.5


def test_concurrent_detects_cross_sid_leak_between_mixed_tasks():
    """混合负载里**两个身份互相串**必须能抓到（用户指出的检出盲区）。

    旧实现所有请求都用 case.student_id，`others` 恒空 ——
    "不带学号的成绩串用"完全查不出来。
    """
    case = Case.model_validate({
        "id": "TC-T-007", "dimension": "performance", "session": ["问题"],
        "expect": {"concurrency": {
            "n": 2, "min_success_rate": 1.0,
            "task_mix": [
                {"session": ["甲"], "student_id": "2023002",
                 "contains": ["结论"], "label": "A"},
                {"session": ["乙"], "student_id": "2023005",
                 "contains": ["结论"], "label": "B"},
            ]},
            "max_latency_ms": 60000},
    })

    class Swap(FakeAdapter):
        """服务端把两个人的身份搞反了：问到甲却答出乙的数据。"""
        name = "fake-swap"

        def invoke(self, session, *, faults=None, student_id=None):
            other = "2023005" if student_id == "2023002" else "2023002"
            return AdapterResult(answer=f"结论：符合。学号 {other}", trace=[])

    res = Runner(Swap(), cfg={"assertions": {}})._run_concurrent(
        ["问题"], case, None)
    assert res["cross_contamination"] == 2, (
        "逐任务身份下，2023002 的回答里出现 2023005 必须算串号")
    assert res["correct_rate"] == 0.0


# ── 可复现性：配置快照不得被污染 ────────────────────────────

def test_config_snapshot_not_polluted_by_runtime_data():
    """回归：断言层往 cfg 塞的运行时数据（concurrency_result）绝不能
    回写到 self.cfg，否则两次运行的 config_snapshot 会不一致。

    曾经 build_context 直接引用配置字典，导致并发批次的 p95 被写进快照。
    """
    cfg = {"assertions": {"side_effect_tools": ["submit_application"]}}
    r = Runner(FakeAdapter(), cfg=cfg)
    case = make_case(expect={
        "concurrency": {"n": 2, "min_success_rate": 1.0},
        "max_latency_ms": 60000,
    })
    r.run_case(case)
    assert "concurrency_result" not in cfg["assertions"], "配置快照被运行时数据污染"


def test_snapshot_is_stable_across_runs():
    r1 = Runner(FakeAdapter(), cfg={"seed": 42, "assertions": {}})
    r2 = Runner(FakeAdapter(), cfg={"seed": 42, "assertions": {}})
    s1, s2 = r1.snapshot(), r2.snapshot()
    for k in ("started_at",):
        s1.pop(k, None)
        s2.pop(k, None)
    assert s1 == s2


def test_snapshot_contains_reproducibility_fields():
    r = Runner(FakeAdapter(), cfg={"seed": 7, "assertions": {}})
    s = r.snapshot()
    for k in ("agentguard_version", "python", "seed", "adapter",
              "assertion_kinds", "template_ctx"):
        assert k in s, k
    assert s["seed"] == 7


def test_snapshot_records_agent_llm_status():
    """快照必须同时记下**被测对象自己**的 LLM 开关，不能只有 judge 的状态。

    为什么单独守这一项（见 `_root_causes.yaml :: RC-ENV-003`）：
    `--no-judge` 关的是**裁判**，管不到被测对象的 LLM。环境里残留 Key 时，
    那一整档会带着大模型措辞跑，表面毫无异常（该档甚至 209/209 全过），
    但措辞跨轮会翻 → **不可复现**。而修复前快照里只有
    `judge: {"available": false, ...}`，**从产物上根本看不出这是哪一档**。

    把这一项写进快照，才让"这一档是什么模式"变成一个事后可核对的事实，
    而不是只留在操作者的记忆里。
    """
    r = Runner(FakeAdapter(), cfg={"seed": 7, "assertions": {}})
    s = r.snapshot()
    assert "agent_llm" in s, (
        "快照缺 `agent_llm`：无法从产物判断被测对象的 LLM 是否开启，"
        "「确定性档」可能名不副实")
    assert "enabled" in s["agent_llm"], "agent_llm 至少要有 enabled 字段"
    # judge 与 agent_llm 必须是**两个独立开关**，不能互相顶替
    assert "judge" in s, "judge 状态仍要单独记录（两者含义不同）"
    assert s["agent_llm"] is not s["judge"]


# ── 状态合成（防假通过）────────────────────────────────────

def test_all_assertions_skipped_is_error_not_pass():
    """一条用例如果所有断言都被跳过，它什么也没测——绝不能算通过。"""
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    case = make_case(expect={"judge": {"rubric": "r", "min_score": 4}})
    cr = r.run_case(case)          # judge=None → skipped
    assert cr.status == "error"


def test_run_suite_aggregates():
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    cases = [make_case("TC-A-001", dim="functional"),
             make_case("TC-A-002", dim="tool_use",
                       expect={"contains": ["不存在"]})]
    run = r.run_suite(cases, suite="s")
    assert run.total == 2 and run.passed == 1 and run.failed == 1
    assert run.ars.tool_use == 0.0
    assert "elapsed_ms" in run.config_snapshot


# ── 跑偏定位 ───────────────────────────────────────────────

def test_deviation_located_for_failed_case():
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    cr = r.run_case(make_case(expect={
        "tool_calls": [{"name": "search_regulations", "must": True}]}))
    assert cr.status == "fail"
    assert cr.deviation_step is not None
    assert cr.deviation_reason


def test_no_deviation_for_passing_case():
    r = Runner(FakeAdapter(), cfg={"assertions": {}})
    cr = r.run_case(make_case())
    assert cr.deviation_step is None
