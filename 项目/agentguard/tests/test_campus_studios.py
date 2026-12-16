"""Comprehensive tests for Study, Career, Campus Life studios & Oracle Encyclopedia."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
YXY_DIR = REPO_ROOT / "yxy-agent"
if str(YXY_DIR) not in sys.path:
    sys.path.insert(0, str(YXY_DIR))

os.environ["DEEPSEEK_API_KEY"] = ""

from extensions.study_planner import (  # noqa: E402
    build_exam_revision_plan,
    calculate_gpa_and_target,
    evaluate_graduate_pathway,
    generate_paper_kit,
)
from extensions.career_studio import (  # noqa: E402
    check_campus_scam,
    diagnose_resume_bullet,
    evaluate_interview_answer,
    generate_campus_email,
)
from extensions.campus_life import (  # noqa: E402
    analyze_campus_budget,
    generate_dorm_solution,
    reframe_cbt_thought,
    spin_campus_decision,
)
from extensions.campus_games import (  # noqa: E402
    CAMPUS_QUIZ_BANK,
    generate_minesweeper_board,
    get_daily_challenge,
    get_games_meta,
    get_leaderboard,
    record_game_score,
    reveal_minesweeper_cell,
    simulate_snake_episode,
    step_2048_board,
)
from extensions.oracle_engine import list_oracle_encyclopedia  # noqa: E402
from ui_server import app as yxy_ui_app  # noqa: E402


client = TestClient(yxy_ui_app)


def test_study_planner_gpa_exam_paper_pathway() -> None:
    g = calculate_gpa_and_target(
        [
            {"name": "高等数学", "credit": 5.0, "score": 90},
            {"name": "大学英语", "credit": 3.0, "score": 80},
        ],
        target_gpa=3.8,
        remaining_credits=20.0,
    )
    assert abs(g["gpa_4"] - 3.625) < 0.01
    assert g["total_credits"] == 8.0
    assert g["leverage_suggestions"]

    with pytest.raises(ValueError):
        calculate_gpa_and_target([{"name": "坏数据", "credit": 0, "score": 90}])

    ep = build_exam_revision_plan(
        [
            {"name": "高数", "exam_date": "2026-12-06", "credit": 5, "difficulty": 5, "mastery": 2},
            {"name": "英语", "exam_date": "2026-12-09", "credit": 3, "difficulty": 3, "mastery": 4},
        ],
        start_date="2026-11-27",
        daily_hours=6.0,
    )
    assert ep["total_study_days"] >= 6
    assert "BEGIN:VCALENDAR" in ep["ics_content"]
    assert "BEGIN:VEVENT" in ep["ics_content"]

    pk = generate_paper_kit("本科毕业论文", "校园多智能体评测系统")
    assert len(pk["outline"]) == 5
    assert len(pk["defense_qas"]) >= 5

    pw = evaluate_graduate_pathway("大三", 8.0, "六级 520+/雅思托福", True, "倾向科研深造")
    assert len(pw["routes"]) == 4
    assert "保研" in pw["top_recommendation"]


def test_career_studio_resume_interview_scam_email() -> None:
    dg = diagnose_resume_bullet("我在社团负责组织了很多活动，大家反响都不错")
    assert dg["score"] < 65
    assert len(dg["rewrites"]) == 3
    assert dg["vague_words_found"]

    iv = evaluate_interview_answer(
        "IV-02",
        "当时遇到查询接口延迟高达4秒，首先用日志和索引分析定位到全表扫描，重建复合索引后下降到30毫秒，最后补齐性能测试。",
    )
    assert iv["score"] >= 80

    scam_bad = check_campus_scam("无需经验刷单日赚500，先交300元押金，再签培训贷分期！")
    assert scam_bad["risk_score"] >= 55
    assert scam_bad["verdict_color"] == "danger"

    scam_ok = check_campus_scam("学校勤工助学中心发布图书馆助理，校内线下签正规合同无任何收费。")
    assert scam_ok["risk_score"] < 25
    assert scam_ok["verdict_color"] == "safe"

    em = generate_campus_email("导师套磁信", "王老师", "张同学", "自然语言处理")
    assert "自然语言处理" in em["body"]
    assert em["subject"]


def test_campus_life_dorm_budget_cbt_wheel() -> None:
    dm = generate_dorm_solution("深夜作息灯光/外放打扰")
    assert len(dm["scripts"]) == 3
    assert "寝室友好" in dm["dorm_pact_template"]

    bg = analyze_campus_budget(1500, 600, 450, 350, 100, 150, 0)
    assert bg["remaining_gap"] < 0
    assert bg["latte_factor_semester_save"] > 500

    cb = reframe_cbt_thought("这次全完了，肯定大家都在嘲笑我没用，我必须拿第一")
    assert len(cb["distortions"]) >= 3
    assert len(cb["grounding_54321"]) == 4

    cb_crisis = reframe_cbt_thought("难受得活不下去了感觉彻底没救")
    assert cb_crisis["distress_alert"] is True
    assert "心理健康教育" in cb_crisis["crisis_note"]

    for camp in ("呈贡校区", "东陆校区"):
        for mode in ("吃什么", "去哪放空散步", "安静自习去哪"):
            res = spin_campus_decision(camp, mode, seed=1)
            assert res["picked"]["title"]
            assert "文典楼" not in str(res)
            assert "知远楼" not in str(res)


def test_extensions_and_ui_global_forbidden_buildings_hygiene() -> None:
    for folder in (YXY_DIR / "extensions", YXY_DIR / "ui"):
        for p in folder.glob("*"):
            if p.suffix in (".py", ".js", ".css", ".html"):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                assert "文典楼" not in txt, f"Found 文典楼 in {p}"
                assert "知远楼" not in txt, f"Found 知远楼 in {p}"


def test_ui_server_all_new_endpoints() -> None:
    assert client.get("/ui/campus_studios.css").status_code == 200
    assert client.get("/ui/campus_studios.js").status_code == 200

    enc_t = client.get("/api/oracle/encyclopedia", params={"kind": "tarot"})
    assert enc_t.status_code == 200
    assert enc_t.json()["total"] == 78

    enc_y = client.get("/api/oracle/encyclopedia", params={"kind": "iching", "q": "谦"})
    assert enc_y.status_code == 200
    assert enc_y.json()["total"] >= 1

    assert client.get("/api/study/meta").status_code == 200
    assert client.post("/api/study/gpa", json={"courses": [{"name": "数学", "credit": 4, "score": 88}]}).status_code == 200
    assert client.post("/api/study/exam-plan", json={"exams": [{"name": "高数", "exam_date": "2026-12-08"}]}).status_code == 200
    assert client.post("/api/study/paper-kit", json={"topic": "人工智能安全"}).status_code == 200
    assert client.post("/api/study/pathway", json={"grade": "大三"}).status_code == 200

    assert client.get("/api/career/meta").status_code == 200
    assert client.post("/api/career/resume-diagnose", json={"raw_text": "负责组织很多活动"}).status_code == 200
    assert client.post("/api/career/mock-interview", json={"question_id": "IV-01", "answer_text": "背景是我做过评测项目提升30%"}).status_code == 200
    assert client.post("/api/career/scam-check", json={"text": "兼职刷单先交300元押金"}).status_code == 200
    assert client.post("/api/career/email-gen", json={"template_type": "导师套磁信"}).status_code == 200

    assert client.get("/api/life/meta").status_code == 200
    assert client.post("/api/life/dorm-coach", json={"scenario": "深夜作息灯光/外放打扰"}).status_code == 200
    assert client.post("/api/life/budget", json={"monthly_total": 1500}).status_code == 200
    assert client.post("/api/life/cbt-reframe", json={"negative_thought": "这次全完了"}).status_code == 200
    assert client.post("/api/life/decision-wheel", json={"campus": "呈贡校区"}).status_code == 200


def test_campus_games_engine_and_api() -> None:
    meta = get_games_meta()
    assert len(meta["games"]) == 3
    assert all("MIT" in g["license"] for g in meta["games"])
    assert "文典楼" not in str(meta) and "知远楼" not in str(meta)

    b1, s1, m1 = step_2048_board([[2, 2, 4, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], "left")
    assert m1 is True and b1[0] == [4, 4, 0, 0] and s1 == 4
    b2, s2, m2 = step_2048_board([[4, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]], "left")
    assert m2 is False and s2 == 0
    with pytest.raises(ValueError):
        step_2048_board([[0] * 4 for _ in range(4)], "diagonal")

    d1 = get_daily_challenge("2026-11-27")
    d2 = get_daily_challenge("2026-11-27")
    assert d1 == d2 and len(d1["challenges"]) == 3

    saved = record_game_score("snake", "<b>测</b>试游侠", 310, "<span>标准</span>连吃3金果")
    assert saved["entry"]["nickname"] == "测试游侠"
    assert "<" not in saved["entry"]["detail"]
    assert saved["rank"] == 1
    assert get_leaderboard("snake")["entries"][0]["score"] >= 310

    with pytest.raises(ValueError):
        record_game_score("nonexistent", "x", 10)
    with pytest.raises(ValueError):
        record_game_score("2048", "x", -1)

    assert client.get("/ui/campus_games.css").status_code == 200
    assert client.get("/ui/campus_games.js").status_code == 200
    assert client.get("/api/games/meta").status_code == 200
    assert client.get("/api/games/daily", params={"day": "2026-11-27"}).status_code == 200
    assert client.get("/api/games/leaderboard").status_code == 200
    post_ok = client.post("/api/games/score", json={"game_id": "2048", "nickname": "呈贡棋手", "score": 5120, "detail": "合出 会泽院"})
    assert post_ok.status_code == 200 and post_ok.json()["rank"] == 1
    assert client.post("/api/games/score", json={"game_id": "2048", "nickname": "bad", "score": -9}).status_code == 400

    # Brain / Reaction / Schulte / Campus Quiz endpoints & deterministic game helpers
    qz = client.get("/api/games/quiz", params={"count": 5, "seed": 2})
    assert qz.status_code == 200 and len(qz.json()["questions"]) == 5
    ans = {q["id"]: next(x["answer_index"] for x in CAMPUS_QUIZ_BANK if x["id"] == q["id"]) for q in qz.json()["questions"]}
    gr = client.post("/api/games/quiz/grade", json={"answers": ans})
    assert gr.status_code == 200 and gr.json()["correct"] == 5 and gr.json()["score"] == 1000

    rc_ok = client.post("/api/games/reaction/eval", json={"samples_ms": [190, 210, 200]})
    assert rc_ok.status_code == 200 and rc_ok.json()["avg_ms"] == 200.0
    assert client.post("/api/games/reaction/eval", json={"samples_ms": [10]}).status_code == 400

    sc_ok = client.post("/api/games/schulte/eval", json={"size": 4, "elapsed_ms": 12000, "mistakes": 0})
    assert sc_ok.status_code == 200 and sc_ok.json()["score"] >= 800

    snk = simulate_snake_episode(["right", "right"], food=(7, 5))
    assert snk["alive"] is True and snk["score"] == 10 and snk["length"] == 4
    bd = generate_minesweeper_board(9, 9, 10, safe_r=4, safe_c=4, seed=42)
    assert bd["safe_zone_clean"] is True
    assert reveal_minesweeper_cell(bd, 4, 4)["hit_mine"] is False
