"""Comprehensive unit & FastAPI integration tests for YNU user extensions (Love + Oracle)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
YXY_DIR = REPO_ROOT / "yxy-agent"
if str(YXY_DIR) not in sys.path:
    sys.path.insert(0, str(YXY_DIR))

os.environ["DEEPSEEK_API_KEY"] = ""

from extensions.love_advisor import (  # noqa: E402
    analyze_relationship_chat,
    evaluate_love_quiz,
    generate_campus_date_plan,
    get_love_meta,
    rewrite_conflict_nvc,
)
from extensions.oracle_engine import (  # noqa: E402
    FULL_TAROT_DECK,
    HEXAGRAMS_BY_BITS,
    analyze_bazi,
    cast_iching,
    draw_answer_book,
    draw_fortune_stick,
    draw_tarot,
    get_oracle_meta,
)
from ui_server import app as yxy_ui_app  # noqa: E402


client = TestClient(yxy_ui_app)


def test_love_meta_and_normal_analysis() -> None:
    meta = get_love_meta()
    assert len(meta["stages"]) >= 8
    assert len(meta["presets"]) >= 4
    assert len(meta["quiz_questions"]) == 10

    res = analyze_relationship_chat(
        "我：泽湖晚霞很好看！\nTA：刚忙完汇报有点累哈哈，你们专业忙吗？",
        stage="日常升温",
        mood="有点忐忑",
        my_mbti="INFP",
        target_mbti="ENTJ",
    )
    assert res["redline_triggered"] is False
    assert 0 <= res["temperature_score"] <= 100
    assert len(res["replies"]) == 3
    assert [r["tier"] for r in res["replies"]] == ["A", "B", "C"]
    assert res["facts"]
    assert res["assumptions_to_check"]
    assert res["rqi"]["overall_score"] > 0


def test_love_redline_rejection_and_scam_gates() -> None:
    rej = analyze_relationship_chat(
        "TA：谢谢你的照顾，但我觉得我们不合适，还是只做普通朋友吧。",
        stage="表白推进",
        mood="焦虑内耗",
    )
    assert rej["redline_triggered"] is True
    assert rej["redline_type"] == "explicit_rejection"
    assert rej["temperature_score"] <= 25
    assert "体面" in str(rej["replies"])

    scam = analyze_relationship_chat(
        "对方：你真喜欢我就先给我转账5000发个大红包证明诚意。",
        stage="高频暧昧",
        mood="有点忐忑",
    )
    assert scam["redline_triggered"] is True
    assert scam["redline_type"] == "financial_scam"


def test_love_date_plans_have_zero_forbidden_buildings() -> None:
    for campus in ("呈贡校区", "东陆校区", "双校区联动"):
        for vibe in ("文艺漫步", "咖啡轻食聊天", "星空夜谈", "市井美食烟火"):
            plan = generate_campus_date_plan(campus=campus, vibe=vibe)
            blob = str(plan)
            assert "文典楼" not in blob
            assert "知远楼" not in blob
            assert plan["copyable_invite"]
            assert len(plan["timeline"]) == 3


def test_love_nvc_conflict_and_quiz() -> None:
    nvc = rewrite_conflict_nvc(
        "你每次都这样！从来不把我当回事，真无语，算了随便你吧！",
        trigger_topic="约会迟到或临时改期",
    )
    horsemen_names = [h["name"] for h in nvc["horsemen_detected"]]
    assert any("批评" in n for n in horsemen_names)
    assert any("轻蔑" in n for n in horsemen_names)
    assert any("冷战" in n for n in horsemen_names)
    assert nvc["nvc"]["observation"]
    assert nvc["wechat_short_version"]

    q_secure = evaluate_love_quiz([1, 1, 1, 1, 1, 5, 4, 3, 2, 4])
    assert "安全型" in q_secure["attachment_type"]
    assert q_secure["primary_love_language"] == "肯定的言辞"

    q_anxious = evaluate_love_quiz([5, 1, 5, 1, 5, 2, 5, 3, 2, 4])
    assert "焦虑" in q_anxious["attachment_type"]


def test_oracle_78_tarot_and_64_iching_integrity() -> None:
    assert len(FULL_TAROT_DECK) == 78
    ids = [c["id"] for c in FULL_TAROT_DECK]
    assert len(set(ids)) == 78

    for spread_id, expected_cnt in (("single", 1), ("three_time", 3), ("love_cross", 5), ("decision", 5), ("campus_study", 4)):
        res = draw_tarot(spread_id=spread_id, question="测试占卜", seed=2026)
        assert len(res["cards"]) == expected_cnt
        assert len({c["id"] for c in res["cards"]}) == expected_cnt
        assert sum(res["element_balance"].values()) == expected_cnt
        assert "Markdown" in res["markdown_export"] or "手账" in res["markdown_export"]

    assert len(HEXAGRAMS_BY_BITS) == 64
    nums = {h["number"] for h in HEXAGRAMS_BY_BITS.values()}
    assert nums == set(range(1, 65))

    yi = cast_iching(question="科研策略", throws=[9, 7, 8, 6, 7, 8])
    assert yi["changing_lines"] == [1, 4]
    assert yi["transformed"] is not None
    assert yi["nuclear"] is not None
    assert yi["inverted"] is not None


def test_oracle_bazi_math_and_fortunes_hygiene() -> None:
    bz_2000 = analyze_bazi("2000-01-01", 12)
    assert bz_2000["pillars"]["day"]["ganzhi"] == "戊午"

    bz_2024 = analyze_bazi("2024-01-01", 10)
    assert bz_2024["pillars"]["day"]["ganzhi"] == "甲子"
    assert sum(bz_2024["elements"].values()) == 8

    stick = draw_fortune_stick("考试顺利吗", seed=7)
    assert stick["verse"]
    assert "文典楼" not in str(stick) and "知远楼" not in str(stick)

    ans = draw_answer_book("该主动发消息吗", seed=7)
    assert ans["answer"]
    assert "文典楼" not in str(ans) and "知远楼" not in str(ans)


def test_yxy_ui_server_endpoints_and_static_studios() -> None:
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "love_oracle.js" in r_idx.text
    assert "开发测试台" in r_idx.text

    assert client.get("/ui/love_oracle.js").status_code == 200
    assert client.get("/ui/love_oracle.css").status_code == 200
    assert client.get("/api/love/meta").status_code == 200
    assert client.get("/api/oracle/meta").status_code == 200

    assert client.post("/api/love/analyze", json={"chat_text": "你好，今天天气不错"}).status_code == 200
    assert client.post("/api/love/date-plan", json={"campus": "呈贡校区"}).status_code == 200
    assert client.post("/api/love/conflict-nvc", json={"raw_complaint": "你每次都很忙"}).status_code == 200
    assert client.post("/api/love/quiz", json={"answers": [2, 2, 2, 2, 2, 5, 4, 3, 2, 1]}).status_code == 200

    assert client.post("/api/oracle/tarot/draw", json={"spread_id": "three_time", "picked_indices": [1, 5, 9]}).status_code == 200
    assert client.post("/api/oracle/iching/cast", json={"question": "测试", "seed": 3}).status_code == 200
    assert client.post("/api/oracle/bazi/analyze", json={"birth_date": "2004-05-20", "birth_hour": 12}).status_code == 200
    assert client.post("/api/oracle/fortune/draw", json={"question": "祈愿"}).status_code == 200
    assert client.post("/api/oracle/answer-book", json={"question": "选A还是B"}).status_code == 200

    # 原核心契约 /v1/healthz 依然健康可用
    hz = client.get("/v1/healthz")
    assert hz.status_code == 200
    assert hz.json()["ok"] is True
    assert get_oracle_meta()["tarot_total_cards"] == 78
