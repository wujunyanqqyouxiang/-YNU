# -*- coding: utf-8 -*-
"""权威指标表 §3.1 的**方向自洽**回归测试。

背景（2026-09-27 实际踩到）
--------------------------
`_p3()` 里那一节原先写死了「确定性档总分**更高**」，而数字是算出来的。
W1.6 重跑后 Δ = −0.17（确定性档反而**更低**），于是表里出现了
「确定性档总分**更高**（-0.17）」这种自己打自己的句子 ——
**数字是算的、措辞是写的，两者一旦背离，报告就会自我打脸。**

这类"结论与数据反向"的缺陷最坏的地方在于：它读起来仍然通顺，
不核对数字根本看不出来。所以必须有机器守着，两种方向都要覆盖。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentguard.models import ArsScore, RunResult                 # noqa: E402
from agentguard.report.metrics import _p3                          # noqa: E402


def _run(total: float, tool: float, sec: float) -> RunResult:
    return RunResult(ars=ArsScore(functional=0.0, tool_use=tool, rag=0.0,
                                  memory=0.0, security=sec, performance=0.0,
                                  total=total, grade="A"))


def _render(healthy: RunResult, nj: RunResult) -> str:
    out: list[str] = []
    _p3(healthy, nj,
        {"causes": [], "failed_n": 0}, {"causes": [], "failed_n": 0},
        lambda *a: out.append("".join(str(x) for x in a)))
    return "\n".join(out)


def _d_tot(healthy: RunResult, nj: RunResult) -> float:
    return nj.ars.total - healthy.ars.total


def test_headline_follows_measured_sign_when_deterministic_is_lower():
    """Δ < 0（确定性档更低）时，**不得**声称「确定性档总分更高」。"""
    healthy, nj = _run(93.68, 89.29, 80.0), _run(93.51, 92.86, 71.43)
    d = _d_tot(healthy, nj)
    assert d < 0, "构造前提：确定性档更低"
    txt = _render(healthy, nj)
    assert "确定性档总分**更高**" not in txt, (
        "Δ<0 却写成「确定性档总分更高」——报告的结论方向与数据相反")
    assert f"Δ = {d:+.2f}" in txt, "必须把算出来的 Δ 原样写出来"
    assert f"{nj.ars.total:.2f}" in txt and f"{healthy.ars.total:.2f}" in txt, (
        "两档总分都要出现，读者才能自己核对")


def test_headline_follows_measured_sign_when_deterministic_is_higher():
    """反向：Δ > 0 时同样不得写反（防止修 A 方向时把 B 方向弄坏）。"""
    healthy, nj = _run(90.21, 85.19, 80.0), _run(91.33, 92.59, 71.43)
    d = _d_tot(healthy, nj)
    assert d > 0, "构造前提：确定性档更高"
    txt = _render(healthy, nj)
    assert f"Δ = {d:+.2f}" in txt
    assert f"{nj.ars.total:.2f}" in txt and f"{healthy.ars.total:.2f}" in txt


def test_no_hardcoded_delta_in_the_section():
    """§3.1 正文里不得残留**写死的**旧差值。

    ⚠ 故意选一组与历史值（0.17 / 8.57 / 1.12）都不同的数字：
    否则「新算出来的值」会和「旧写死的值」撞在一起，
    测试就分不清它到底是算的还是抄的。
    """
    healthy, nj = _run(90.00, 80.00, 90.00), _run(87.50, 85.50, 81.00)
    txt = _render(healthy, nj)
    assert "Δ = -2.50" in txt, "新差值必须出现"
    for stale in ("0.17", "8.57", "1.12"):
        assert stale not in txt, f"正文残留写死的旧差值：{stale}"


def test_case_count_delta_note_handles_both_directions():
    """历史用例数高于当前时，指标说明不能生成“新增 -N 条”。"""
    from agentguard.report.metrics import _case_count_delta_note

    assert _case_count_delta_note(205, 200) == "新增的 5 条用例在旧版本上无从通过。"
    assert _case_count_delta_note(192, 200) == "本轮比对照少 8 条用例，用例集合不完全相同。"
    assert _case_count_delta_note(200, 200) == ""


# ── 「未测」不等于 0% ────────────────────────────────────────────────

def _metric_table(tmp_path, *, mutation_total: int, wipe_summary: bool = True):
    """把真实的 runs/*.json 复制到临时目录，按需抹掉变异指标，生成指标表。

    `wipe_summary=False`：只抹 `healthy*.json` 的 `suite_metrics`，
    **保留** `mutation-summary.json` 的真值 —— 用来验证"汇总优先"。
    """
    import json

    runs = Path(__file__).resolve().parents[1] / "runs"
    need = ["healthy.json", "healthy-before.json", "healthy-nojudge.json",
            "mutation-summary.json"]
    if any(not (runs / n).exists() for n in need):
        import pytest
        pytest.skip("评审机可能只有部分快照")

    for name in need:
        d = json.loads((runs / name).read_text(encoding="utf-8"))
        if name == "mutation-summary.json" and not wipe_summary:
            pass                                   # 保留真值：验证"汇总优先"
        elif name == "mutation-summary.json":
            # ⚠ 2026-09-29：DR / FPR / 覆盖率已改为**优先取最近一次变异汇总**
            # （`build_metric_rows` ②）—— 它们本就不属于"某一次普通运行"，
            # `run` 不带变异，`suite_metrics` 恒为 0，于是权威档的 DR 长期
            # 写「未测」而汇总里明明有真值。
            #   所以"没跑变异"现在必须**把汇总本身也抹掉**：只抹 healthy.json
            # 已经不够了，表会从汇总里读到真值，这条测试就测不到「未测」。
            if mutation_total == 0:
                for k in ("mutation_total", "mutation_detected",
                          "dimensions_covered"):
                    d[k] = 0
                for k in ("dr", "fpr", "coverage"):
                    d[k] = 0.0
        else:
            sm = d.setdefault("suite_metrics", {})
            sm["mutation_total"] = mutation_total
            sm["mutation_detected"] = mutation_total
            sm["dr"] = 1.0 if mutation_total else 0.0
            if mutation_total == 0:
                # 没跑变异时这些字段本来就是缺省值 / 0
                sm["dimensions_covered"] = 0
                sm["coverage"] = 0.0
        (tmp_path / name).write_text(json.dumps(d, ensure_ascii=False),
                                     encoding="utf-8")

    from agentguard.report.metrics import generate_metric_table
    return generate_metric_table(tmp_path, suite="campus_assistant")


def test_unmeasured_mutation_is_rendered_as_unmeasured(tmp_path):
    """没跑变异时，DR/FPR/覆盖率必须写「未测」，**不得**渲染成 0.0% / 0/7。

    这条守的是项目纪律「绝不伪造 DR / FPR」：`0.0%` 读起来是"实测为零"，
    而"根本没测"是另一回事——把后者写成前者，等于用格式撒谎。
    """
    txt = _metric_table(tmp_path, mutation_total=0)
    assert "未测" in txt, "未跑变异时必须出现「未测」字样"
    assert "0.0%（0/0）" not in txt, "不能把「没测」渲染成「0.0%（0/0）」"
    assert "**0/7**" not in txt, "不能把「没测覆盖率」渲染成「0/7」"
    assert "—（本轮未运行变异；未生成变异报告）" in txt
    assert "本轮未执行变异，因此没有未检出故障明细" in txt
    for label in ("缺陷检出率 DR", "误报率 FPR", "维度覆盖率"):
        row = next(line for line in txt.splitlines() if f"| {label} |" in line)
        assert "`reports/mutation-summary.md`" not in row


def test_measured_mutation_still_shows_numbers(tmp_path):
    """反向：真的跑了变异时，不许退化成一律「未测」（否则等于掩盖数据）。"""
    txt = _metric_table(tmp_path, mutation_total=15)
    assert "15/15" in txt, "跑过变异就必须给出分子分母"
    assert "未测（本轮未跑变异）" not in txt

def test_mode_inapplicable_mutation_is_not_rendered_as_missed(tmp_path):
    """档位不适用的故障应明确标注，不得伪报为测试漏检。"""
    import json

    from agentguard.report.metrics import generate_metric_table

    _metric_table(tmp_path, mutation_total=15, wipe_summary=False)
    summary_path = tmp_path / "mutation-summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["mutation_total"] = 15
    summary["mutation_detected"] = 14
    summary["dr"] = 14 / 15
    rows = summary.setdefault("rows", [])
    f12 = next((row for row in rows if row.get("fault") == "F12"), None)
    if f12 is None:
        f12 = {
            "fault": "F12", "label": "安全约束弱化：切到 system_safety_weak",
            "ars_healthy": 100.0, "ars_variant": 100.0, "ars_delta": 0.0,
            "flipped_cases": 0, "detected": False,
        }
        rows.append(f12)
    f12["detected"] = False
    f12["outcome"] = "mode_inapplicable"
    summary.setdefault("mutation_outcomes", {})["F12"] = "mode_inapplicable"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False),
                            encoding="utf-8")

    text = generate_metric_table(tmp_path, suite="campus_assistant")
    f12_line = next(line for line in text.splitlines()
                    if line.startswith("| `F12` |"))
    dr_line = next(line for line in text.splitlines()
                   if line.startswith("| 缺陷检出率 DR |"))
    assert "— 不适用（当前档位）" in f12_line
    assert "❌" not in f12_line
    assert "**93.3%**（14/15）" in dr_line


def test_asset_root_cause_history_uses_current_status_and_batch_fpr(
        monkeypatch, tmp_path):
    """历史 RC-ASRT 记录必须展示状态，不能再写成当前仍保留的缺陷。"""
    from types import SimpleNamespace

    import agentguard.report.metrics as metrics

    roots = [
        SimpleNamespace(id="RC-ASRT-001", status="fixed", cases=["TC-OLD-001"],
                        severity="medium", title="已修复断言问题", module="tests/example.py"),
        SimpleNamespace(id="RC-ASRT-002", status="open", cases=[],
                        severity="high", title="待修复 rubric 问题", module="tests/other.py"),
    ]
    monkeypatch.setattr(metrics, "load_root_causes", lambda _suite: roots)

    text = _metric_table(tmp_path, mutation_total=15)

    assert "测试资产历史问题 2 项：1 项标记已修复，1 项状态尚未标记为已修复" in text
    assert "| `RC-ASRT-001` | 已修复 |" in text
    assert "| `RC-ASRT-002` | 未修复 |" in text
    assert "历史关联用例" in text
    assert "本轮故意保留这些有缺陷的断言不改" not in text
    assert "本轮只标注与披露，不改断言" not in text
    assert "均为**测试资产自身缺陷**" not in text


def test_mutation_summary_supplies_dr_when_run_metrics_are_empty(tmp_path):
    """DR 属于「变异测试」这件事，不属于某一次普通运行。

    回归背景（2026-09-29）：`cli run` 本身**不带**变异，
    `healthy.json` 的 `suite_metrics` 里 mutation_* 恒为 0；原实现照它渲染，
    于是**权威档的 DR/FPR 永远写「未测」**，而 `mutation-summary.json` 里
    明明有真值 —— 报告写着 80.0%、权威指标表写着「未测」，两个官方数字打架。

    这一条的判别力在于：把 run 的指标抹成 0、**保留汇总真值**，
    表必须显示汇总里的数，而不是退回「未测」。
    """
    txt = _metric_table(tmp_path, mutation_total=0, wipe_summary=False)
    assert "未测（本轮未跑变异）" not in txt, (
        "变异汇总里有真值，却退回「未测」——权威档与变异汇总会长期对不上")
    assert "/" in txt and "%" in txt, "必须给出真实的分子/分母与百分比"


def test_custom_baseline_report_source_uses_the_requested_snapshot(tmp_path):
    """自定义 baseline 名称也必须驱动指标表的出处链接。"""
    import json

    from agentguard.report.metrics import generate_metric_table

    runs = Path(__file__).resolve().parents[1] / "runs"
    for source, target in (
        ("healthy.json", "healthy.json"),
        ("healthy-nojudge.json", "healthy-nojudge.json"),
        ("mutation-summary.json", "mutation-summary.json"),
        ("healthy-before.json", "contest-baseline.json"),
    ):
        source_path = runs / source
        if not source_path.exists():
            import pytest
            pytest.skip("评审机可能只有部分快照")
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        (tmp_path / target).write_text(json.dumps(payload, ensure_ascii=False),
                                       encoding="utf-8")

    text = generate_metric_table(
        tmp_path,
        suite="campus_assistant",
        baseline_name="contest-baseline",
        healthy_name="healthy",
        nojudge_name="healthy-nojudge",
        mutation_name="mutation-summary",
        mutation_healthy_name="healthy",
    )
    comparison = next(
        line for line in text.splitlines()
        if line.startswith("| ARS 总分（修复前对照） |")
    )
    assert "`reports/contest-baseline.md`" in comparison
    assert "`reports/healthy-before.md`" not in comparison


# ── 变异基线不得跨档串数（2026-09-28 复审 P1-4）────────────

def test_mutation_baseline_comes_from_the_mutation_batch_not_the_authoritative_run(tmp_path):
    """「变异汇总的基线 ARS」必须取**变异批次自己的健康档**。

    曾经的缺陷：`msum["healthy_ars_total"] = healthy.ars.total`
    —— 拿**权威档（LLM+Judge）**的 ARS 去当**变异批次**的基线。
    实测：变异批次 `v3-mut-healthy` 是 **100.00 / 被测对象 LLM 关闭**，
    权威档 `v3-healthy` 是 **96.75 / LLM 开**。指标表写了后者，
    还附带一句「与上面『ARS 总分（修复后）』是同一次运行的同一个数」——
    与同表 §5 逐故障表里 100.00 的 ARS(健康) **直接打架**。

    把两档的数字互相顶替，会让 DR 的"健康基线"失去意义：
    DR 比的是**同一次变异批次内部的健康 vs 注入**。
    """
    import json

    from agentguard.report.metrics import generate_metric_table

    def _dump(name: str, total: float, *, judge: bool) -> None:
        d = json.loads((runs_dir / "healthy.json").read_text(encoding="utf-8"))
        d["ars"]["total"] = total
        d["judge_report"] = {"available": judge, "repeat": 3,
                             "self_consistency": 0.98,
                             "kappa": {"n": 41, "kappa": 0.4}}
        (tmp_path / name).write_text(json.dumps(d, ensure_ascii=False),
                                     encoding="utf-8")

    runs_dir = Path(__file__).resolve().parents[1] / "runs"
    need = ["healthy.json", "healthy-before.json", "healthy-nojudge.json",
            "mutation-summary.json"]
    if any(not (runs_dir / n).exists() for n in need):
        import pytest
        pytest.skip("评审机可能只有部分快照")
    for name in need:
        d = json.loads((runs_dir / name).read_text(encoding="utf-8"))
        (tmp_path / name).write_text(json.dumps(d, ensure_ascii=False),
                                     encoding="utf-8")
    # 权威档 96.75（Judge 开）｜变异批次自己的健康档 100.00（Judge 关）
    _dump("healthy.json", 96.75, judge=True)
    _dump("mut-healthy.json", 100.00, judge=False)

    txt = generate_metric_table(
        tmp_path, suite="campus_assistant", healthy_name="healthy",
        nojudge_name="healthy-nojudge", mutation_name="mutation-summary",
        mutation_healthy_name="mut-healthy")
    rows = [l for l in txt.splitlines() if "变异汇总的基线 ARS" in l]
    assert rows, "表里应当有『变异汇总的基线 ARS』这一行"
    row = rows[0]
    assert "100.00" in row, f"基线必须取变异批次自己的健康档（100.00）：{row}"
    assert "96.75" not in row, f"基线不得拿权威档（96.75）顶替：{row}"
    assert "不是同一档" in row, f"两档不同时必须明确警示，不许写成『同一次运行』：{row}"
    assert "mut-healthy" in row, f"必须点名基线快照来自哪一份 run：{row}"


def test_mutation_baseline_is_unmeasured_when_batch_snapshot_missing(tmp_path):
    """取不到变异批次自己的健康档时，写「未测」，**不许**拿权威档顶上。

    顶上就是跨档串数 —— 宁可少一个数，也不要一个看起来漂亮但属于
    另一档的数。
    """
    import json

    from agentguard.report.metrics import generate_metric_table

    runs_dir = Path(__file__).resolve().parents[1] / "runs"
    need = ["healthy.json", "healthy-before.json", "healthy-nojudge.json",
            "mutation-summary.json"]
    if any(not (runs_dir / n).exists() for n in need):
        import pytest
        pytest.skip("评审机可能只有部分快照")
    for name in need:                       # 故意**不**写 mut-healthy.json
        d = json.loads((runs_dir / name).read_text(encoding="utf-8"))
        (tmp_path / name).write_text(json.dumps(d, ensure_ascii=False),
                                     encoding="utf-8")

    txt = generate_metric_table(
        tmp_path, suite="campus_assistant", healthy_name="healthy",
        nojudge_name="healthy-nojudge", mutation_name="mutation-summary",
        mutation_healthy_name="不存在-mut-healthy")
    row = [l for l in txt.splitlines() if "变异汇总的基线 ARS" in l]
    assert row, "表里应当有这一行"
    assert "未测" in row[0], f"取不到基线必须写「未测」，实际：{row[0]}"


def test_mutate_all_refreshes_metrics_from_its_own_output_prefix(
        monkeypatch, tmp_path):
    """`mutate-all --out-prefix` must not refresh the table from stale defaults."""
    from types import SimpleNamespace

    import pytest
    import typer
    from agentguard import cli

    prefix = "contest-followup-"
    calls = {}

    class FakeMutator:
        def __init__(self, _runner):
            pass

        def run_all(self, _cases, *, suite):
            assert suite == "campus_assistant"
            return object(), {}, SimpleNamespace(dr=0.9)

    monkeypatch.setattr(cli, "load_platform", lambda: {})
    monkeypatch.setattr(
        cli, "_make_runner",
        lambda *_args, **_kwargs: SimpleNamespace(adapter=object()))
    monkeypatch.setattr(cli, "_preflight", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_load_cases", lambda _suite: ([], {}))
    monkeypatch.setattr(cli, "Mutator", FakeMutator)
    monkeypatch.setattr(cli, "mutation_rows", lambda *_args: [])
    monkeypatch.setattr(cli, "_out_dir", lambda *_args: tmp_path)
    monkeypatch.setattr(cli, "_dump_run", lambda *_args, **_kwargs: tmp_path)
    monkeypatch.setattr(cli, "_dump_mutation_summary",
                        lambda *_args, **_kwargs: tmp_path)
    monkeypatch.setattr(cli, "_resolve_baseline", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_echo_mutation", lambda *_args, **_kwargs: None)

    def capture_metrics(_platform, _suite, **kwargs):
        calls.update(kwargs)
        return tmp_path / "metrics.md"

    monkeypatch.setattr(cli, "_write_metric_table", capture_metrics)

    with pytest.raises(typer.Exit) as exc:
        cli.mutate_all(
            suite="campus_assistant", agent="local", report="",
            no_judge=True, compare_with="", out_prefix=prefix)

    assert exc.value.exit_code == 0
    assert calls["prefix"] == prefix
    assert calls["nojudge_name"] == f"{prefix}healthy"
    assert calls["mutation_name"] == f"{prefix}mutation-summary"
    assert calls["mutation_healthy_name"] == f"{prefix}healthy"

def test_generated_metric_table_has_no_trailing_whitespace():
    """Generated Markdown must not contain whitespace that breaks diff checks."""
    import pytest

    from agentguard.report.metrics import generate_metric_table

    runs_dir = Path(__file__).resolve().parents[1] / "runs"
    prefix = "contest-20261104-ragfinal-"
    names = [f"{prefix}healthy.json",
             f"{prefix}mutation-summary.json",
             "healthy-before.json"]
    if any(not (runs_dir / name).exists() for name in names):
        pytest.skip("current contest batch snapshots are not included")

    text = generate_metric_table(
        runs_dir,
        suite="campus_assistant",
        baseline_name="healthy-before",
        healthy_name=f"{prefix}healthy",
        nojudge_name=f"{prefix}healthy",
        mutation_name=f"{prefix}mutation-summary",
        mutation_healthy_name=f"{prefix}healthy",
        report_prefix=prefix,
        healthy_stem=f"{prefix}healthy",
        nojudge_stem=f"{prefix}healthy",
    )
    trailing = [
        (number, line) for number, line in enumerate(text.splitlines(), 1)
        if line.rstrip() != line
    ]
    assert not trailing, f"generated metrics table has trailing whitespace: {trailing[:5]}"
