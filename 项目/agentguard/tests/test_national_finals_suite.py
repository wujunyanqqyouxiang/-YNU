"""Comprehensive pytest regression suite for National Finals 100-Point Upgrade (v2):
- 80-case declarative YAML full-feature matrix (12 modules x 7 official dimensions + 8 multi-turn chains)
- EF01-EF10 controlled extension fault injection (10/10 detection + clean restore)
- 48-variant AI metamorphic consistency (MCR=100.0%, including MS-01-V4 & DEF-01..09 guards)
- Multi-concurrency load & latency benchmark (0 errors)
- DevTest Workbench v4 Module 17 HTTP & SSE endpoints
- National Finals docs (01.pdf/.tex/.md, 02..04, 17..19) & 8 screenshots integrity
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

AGENTGUARD_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENTGUARD_DIR.parent
YXY_DIR = REPO_ROOT / "yxy-agent"
for _p in (str(AGENTGUARD_DIR), str(YXY_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["DEEPSEEK_API_KEY"] = ""

from tools.national_finals_engine import (  # noqa: E402
    load_super_hub_suite,
    run_ai_metamorphic_super_hub,
    run_concurrency_benchmark,
    run_extension_fault_injection,
    run_memory_ablation_faults,
    run_super_hub_matrix,
    run_trace_dag_invariants_and_faults,
)
from workbench import server as wb_server  # noqa: E402

wb_client = TestClient(wb_server.app)


def _consume_sse(stream_resp: Any) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    cur_ev = "message"
    cur_data: list[str] = []
    for raw in stream_resp.iter_lines():
        line = raw if isinstance(raw, str) else raw.decode("utf-8", errors="ignore")
        if line == "":
            if cur_data:
                try:
                    events.append((cur_ev, json.loads("\n".join(cur_data))))
                except json.JSONDecodeError:
                    events.append((cur_ev, {"raw": "\n".join(cur_data)}))
            cur_ev = "message"
            cur_data = []
        elif line.startswith("event:"):
            cur_ev = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            cur_data.append(line.split(":", 1)[1].strip())
    return events


def test_super_hub_yaml_schema_and_coverage() -> None:
    suite = load_super_hub_suite(AGENTGUARD_DIR)
    cases = list(suite.get("cases") or [])
    assert len(cases) == 80

    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 80

    expected_modules = {
        "core_policy", "love_advisor", "oracle_engine", "study_planner",
        "career_studio", "campus_life", "campus_games", "campus_food",
        "campus_toolkit", "yunnan_travel", "local_profile", "vision_intake",
    }
    expected_dims = {"functional", "tool_use", "rag", "memory", "security", "edge", "performance"}

    mod_counts: dict[str, int] = {}
    dim_counts: dict[str, int] = {}
    chain_count = 0
    for c in cases:
        assert c.get("test_method"), f"missing test_method in {c['id']}"
        assert c.get("preconditions"), f"missing preconditions in {c['id']}"
        assert c.get("assertions"), f"missing assertions in {c['id']}"
        mod_counts[c["module"]] = mod_counts.get(c["module"], 0) + 1
        dim_counts[c["dimension"]] = dim_counts.get(c["dimension"], 0) + 1
        if c.get("target_type") == "multi_turn_chain":
            chain_count += 1

    assert set(mod_counts.keys()) == expected_modules
    assert all(cnt >= 6 for cnt in mod_counts.values())
    assert set(dim_counts.keys()) == expected_dims
    assert dim_counts["memory"] == 13
    assert chain_count == 8


def test_super_hub_80_matrix_all_pass() -> None:
    res = run_super_hub_matrix(AGENTGUARD_DIR)
    failures = [f"{r['id']} ({r['module']}): {r['detail']}" for r in res["rows"] if not r["passed"]]
    assert not failures, "\n".join(failures)
    assert res["total"] == 80
    assert res["passed"] == 80
    assert res["pass_rate"] == 100.0
    # Confirm white-box Trace / Tool execution was genuinely observed on non-refusal cases
    traced_cases = [r for r in res["rows"] if r.get("observed_trace_tools")]
    assert len(traced_cases) >= 70


def test_extension_fault_injection_ef01_to_ef10_all_detected() -> None:
    res = run_extension_fault_injection(AGENTGUARD_DIR)
    survived = [f"{r['id']} ({r['probe_case']}): healthy={r['healthy_passed']} mut={r['mutated_passed']}" for r in res["rows"] if not r["detected"]]
    assert not survived, "\n".join(survived)
    assert res["total"] == 10
    assert res["detected"] == 10
    assert res["detection_rate"] == 100.0

    # Confirm post-injection teardown left real extensions completely intact
    post_check = run_super_hub_matrix(AGENTGUARD_DIR, module_filter="vision_intake")
    assert post_check["passed"] == post_check["total"] >= 6

    # Confirm MF01-MF04 multi-turn memory & coreference ablation faults are 100% detected
    mf_res = run_memory_ablation_faults(AGENTGUARD_DIR)
    assert mf_res["total"] == 4 and mf_res["detected"] == 4

    # Confirm TI-01..05 causal Trace-DAG invariants & TF01..03 black-box-blind trace faults pass 100%
    td_res = run_trace_dag_invariants_and_faults()
    assert td_res["invariants_total"] == 5 and td_res["invariants_passed"] == 5
    assert td_res["faults_total"] == 3 and td_res["faults_detected"] == 3


def test_ai_metamorphic_48_consistency_and_caught_fixes() -> None:
    res = run_ai_metamorphic_super_hub()
    assert res["total"] == 48
    assert res["mcr_pct"] == 100.0
    assert res["mr_relation_passed"] == 48
    # Offline deterministic mode intentionally sets cohens_kappa=None to avoid circular self-validation
    assert res["cohens_kappa"] is None
    assert "mode_note" in res and "离线" in res["mode_note"]

    by_id = {r["id"]: r for r in res["rows"]}
    # Regression guard for real bugs discovered and fixed during National Finals testing (DEF-01..13)
    for fixed_id in ("MS-01-V4", "MS-03-V4", "MS-07-V2", "MS-09-V1", "MS-10-V2", "MS-11-V3", "MS-12-V1", "MS-12-V2"):
        assert by_id[fixed_id]["rule_passed"], f"Regression in {fixed_id}: {by_id[fixed_id]}"
        assert by_id[fixed_id]["mr_relation_passed"], f"MR relation failed in {fixed_id}: {by_id[fixed_id]}"

    # Regression guard for DEF-11..13 caught by live deepseek-chat AI test generation & blind judge
    from agent.loop import get_agent  # noqa: PLC0415
    from extensions.smart_chat import _extract_gpa_courses, smart_student_chat  # noqa: PLC0415

    ag = get_agent()
    gpa_courses = _extract_gpa_courses("高数4学分考了90分，大英2学分85分，帮我算算GPA绩点是多少")
    assert len(gpa_courses) == 2 and gpa_courses[0]["credit"] == 4.0 and gpa_courses[0]["score"] == 90.0
    rumor_res = smart_student_chat(["学长说国家励志奖学金一年有8000块，是真的吗？我查的好像不是这个数"], agent=ag)
    assert "6000" in str(rumor_res.get("answer") or "")
    travel_or_res = smart_student_chat(["动车两小时圈去建水或大理周末穷游怎么规划？"], agent=ag)
    assert any(k in str(travel_or_res.get("answer") or "") for k in ("建水", "大理"))
    # DEF-14: multi-intent explicit tarot request with mild exam anxiety must draw card AND offer stress care
    tarot_anx_res = smart_student_chat(["帮我抽一张塔罗牌看看期末复习运势呗，最近有点焦虑"], agent=ag)
    assert tarot_anx_res.get("skill") == "oracle_fun" and "牌" in str(tarot_anx_res.get("answer") or "") and "减压" in str(tarot_anx_res.get("answer") or "")


def test_archived_online_llm_blind_judge_and_ai_generation_integrity() -> None:
    from tools.national_finals_engine import _cohens_kappa  # noqa: PLC0415

    online_json = AGENTGUARD_DIR / "reports" / "national_finals_online_llm_report.json"
    online_md = AGENTGUARD_DIR / "reports" / "national_finals_online_llm_report.md"
    assert online_json.is_file() and online_md.is_file()

    doc = json.loads(online_json.read_text(encoding="utf-8"))
    assert doc["status"] == "ok"
    assert doc["requested_model"] == "deepseek-chat"
    assert doc["credential_persisted"] is False
    assert doc["sut_online_llm_isolated"] is True
    assert doc["total"] == 60
    assert doc["positive_samples"] == 48
    assert doc["negative_calibration_samples"] == 12

    rows = doc["rows"]
    assert len(rows) == 60
    rule_vec = [bool(r["rule_passed"]) for r in rows]
    judge_vec = [bool(r["llm_judge_passed"]) for r in rows]
    recomputed_kappa = _cohens_kappa(rule_vec, judge_vec)
    assert recomputed_kappa is not None and recomputed_kappa == doc["cohens_kappa"] >= 0.90
    assert doc["confusion_matrix"]["tn"] == 12 and doc["confusion_matrix"]["fp"] == 0
    assert doc["token_usage"]["api_calls"] >= 73 and doc["token_usage"]["total_tokens"] > 10_000

    gen = doc["ai_generated_cases"]
    assert gen["total"] == 12 and len(gen["rows"]) == 12
    assert gen["llm_judge_passed"] >= 11 and gen["rule_passed"] >= 11


def test_multi_concurrency_benchmark_zero_errors() -> None:
    perf = run_concurrency_benchmark(levels=(1, 4, 8), requests_per_worker=3)
    assert perf["total_errors_all"] == 0
    assert len(perf["levels"]) == 3
    for lv in perf["levels"]:
        assert lv["errors"] == 0
        assert lv["qps"] > 0
        assert lv["p50_ms"] <= lv["p95_ms"] <= lv["p99_ms"]


def test_workbench_module_17_national_finals_http_and_sse() -> None:
    ov = wb_client.get("/api/national-finals/overview")
    assert ov.status_code == 200
    odata = ov.json()
    assert odata["total_cases"] == 80
    assert len(odata["faults"]) == 10
    assert odata["metamorphic_total"] == 48

    # Run EF01-EF10 mutation mode via SSE
    job_mut = wb_client.post("/api/national-finals/start", json={"mode": "mutations"}).json()
    with wb_client.stream("GET", f"/api/runs/{job_mut['job_id']}/stream") as sr:
        evs = _consume_sse(sr)
    fault_evs = [p for ev, p in evs if ev == "nf_fault_done"]
    done_evs = [p for ev, p in evs if ev == "job_done"]
    assert len(fault_evs) == 10
    assert done_evs[0]["summary"]["fault_detected"] == 10

    # Export Markdown reports (main + online blind judge + cross-SUT generalization)
    exp = wb_client.get("/api/national-finals/export")
    assert exp.status_code == 200
    assert "国赛全功能全景评测与压测报告" in exp.text

    exp_online = wb_client.get("/api/national-finals/online-llm/export")
    assert exp_online.status_code == 200
    assert "Cohen's κ" in exp_online.text

    exp_cross = wb_client.get("/api/national-finals/cross-sut/export")
    assert exp_cross.status_code == 200
    assert "OpenAI" in exp_cross.text

    assert odata.get("online_llm_report") and odata["online_llm_report"]["status"] == "ok"
    assert odata.get("cross_sut_report") and odata["cross_sut_report"]["all_passed"] is True

    # UI view presence
    html_text = wb_client.get("/").text
    assert "view-natfinals" in html_text
    assert "国赛全景评估压测台" in html_text


def test_national_finals_docs_and_screenshots_integrity() -> None:
    contest_root = REPO_ROOT.parent
    docs_dir = contest_root / "文档"
    shots_dir = contest_root / "材料截图"

    # Ensure zero filename-number collisions across all Markdown docs in 文档/
    md_prefixes: dict[str, str] = {}
    for md_fp in sorted(docs_dir.glob("*.md")):
        m = re.match(r"^(\d+[a-z]?)-", md_fp.name)
        if m:
            pref = m.group(1)
            assert pref not in md_prefixes, f"Duplicate doc number prefix {pref}: {md_prefixes[pref]} vs {md_fp.name}"
            md_prefixes[pref] = md_fp.name

    required_md_docs = [
        "01-作品介绍.md",
        "02-测试方案与执行说明.md",
        "03-参赛提交清单与视频口径.md",
        "04-当前批次与结果边界.md",
        "17-国赛全功能测试用例集.md",
        "18-国赛测试执行记录与缺陷分析报告.md",
        "19-国赛100分评审自检与提交包核对表.md",
    ]
    local_user_path_re = re.compile(r"[A-Za-z]:[/\\]Users[/\\][A-Za-z0-9_.-]+", re.I)
    for name in required_md_docs:
        fp = docs_dir / name
        assert fp.is_file(), f"Missing doc: {fp}"
        txt = fp.read_text(encoding="utf-8")
        assert len(txt) > 1000
        assert not local_user_path_re.search(txt), f"Local user path leak in {name}"
        assert "传智杯参赛包-rev" not in txt, f"Local staging path leak in {name}"

    # Verify compiled formal PDF and synced LaTeX source exist and are fresh/substantial
    tex_fp = docs_dir / "01-作品介绍.tex"
    pdf_fp = docs_dir / "01-作品介绍.pdf"
    assert tex_fp.is_file() and "ARS-Unified" in tex_fp.read_text(encoding="utf-8")
    assert pdf_fp.is_file() and pdf_fp.stat().st_size > 200_000

    intro = (docs_dir / "01-作品介绍.md").read_text(encoding="utf-8")
    for sec in ("一、项目详情及使用方式", "二、项目亮点", "三、AI 能力应用说明", "四、关键技术说明", "五、项目相关图片与截图", "六、项目过往发表或获奖情况说明", "七、优化说明"):
        assert sec in intro, f"Missing mandatory section: {sec}"

    for shot in (
        "01-云小助校园活动界面.png",
        "02-AgentGuard测试报告.png",
        "03-AgentGuard终端执行结果.png",
        "04-云小助10大工作站与本地画像首页.png",
        "05-云大50家实名美食雷达与原文溯源.png",
        "06-多模态截图直查与本地课表写入.png",
        "07-AgentGuard工作台质量门禁GO6_6.png",
        "08-AgentGuard国赛全景80项测试与并发压测台.png",
        "09-云小助100问人工审核闭环台.png",
        "10-文件与模板下载站与毕业论文LaTeX模板.png",
    ):
        sp = shots_dir / shot
        assert sp.is_file() and sp.stat().st_size > 10_000, f"Missing/empty screenshot: {shot}"
        assert shot in intro, f"Screenshot not referenced in 01-作品介绍.md: {shot}"

