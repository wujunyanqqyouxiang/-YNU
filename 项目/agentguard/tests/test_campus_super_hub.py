"""End-to-end tests for the 6 Campus Super-Agent upgrades:
1. Cross-campus & station/airport commute planner
2. Zero-privacy local profile personalization in Smart Chat & endpoints
3. 6 high-frequency campus checklists + 6-exam .ics calendar
4. Multimodal screenshot intake (offline anti-hallucination & 3 presets)
5. Competition team recruitment card & secondhand trading guard
6. Yunnan weekend student budget travel + 120-spot food radar linking
"""

from __future__ import annotations

import base64
import json
import os
import struct
import sys
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
YXY_DIR = REPO_ROOT / "yxy-agent"
if str(YXY_DIR) not in sys.path:
    sys.path.insert(0, str(YXY_DIR))

os.environ["DEEPSEEK_API_KEY"] = ""

import ui_server  # noqa: E402
from agent.loop import get_agent  # noqa: E402
from extensions.campus_toolkit import (  # noqa: E402
    generate_team_card,
    get_campus_checklists,
    get_exam_calendar,
    get_secondhand_guard,
    get_toolkit_meta,
    plan_campus_commute,
)
from extensions.smart_chat import smart_student_chat  # noqa: E402
from extensions.vision_intake import (  # noqa: E402
    DEMO_PRESETS,
    analyze_screenshot,
    get_vision_presets,
)
from extensions.yunnan_travel import (  # noqa: E402
    build_travel_plan,
    get_travel_meta,
    recommend_travel,
)

client = TestClient(ui_server.app)

_FORBIDDEN_BUILDINGS = ("\u6587\u5178\u697c", "\u77e5\u8fdc\u697c")


def _make_png_data_url(width: int = 24, height: int = 18) -> str:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
        + _chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def test_commute_and_checklists_and_exams_api() -> None:
    meta = get_toolkit_meta()
    assert len(meta["checklists"]) == 6
    assert len(meta["secondhand_types"]) == 4

    c1 = plan_campus_commute("呈贡校区", "东陆校区", "21:30")
    c2 = plan_campus_commute("呈贡校区", "昆明南站", "14:00")
    c3 = plan_campus_commute("东陆校区", "长水机场", "09:30")
    for res in (c1, c2, c3):
        assert res["steps"]
        assert res["duration_min"] > 0
        assert res["cost_range"]
    assert c1["last_metro_alert"]  # 21:30 triggers late metro warning

    ck = get_campus_checklists()
    assert ck["total"] == 6 and len(ck["checklists"]) == 6

    ex = get_exam_calendar("2026-10-01")
    assert ex["total"] == 6 and len(ex["exams"]) == 6
    assert "BEGIN:VCALENDAR" in ex["ics_content"]
    assert "BEGIN:VEVENT" in ex["ics_content"]

    assert client.get("/api/toolkit/meta").status_code == 200
    r_cm = client.post("/api/toolkit/commute", json={"origin": "呈贡校区", "destination": "东陆校区", "depart_time": "21:30"})
    assert r_cm.status_code == 200 and r_cm.json()["last_metro_alert"]
    assert client.get("/api/toolkit/checklists").json()["total"] == 6
    r_ex = client.get("/api/toolkit/exams?today=2026-10-01")
    assert r_ex.status_code == 200 and "BEGIN:VCALENDAR" in r_ex.json()["ics_content"]


def test_team_card_and_secondhand_guard_api() -> None:
    card = generate_team_card(
        competition="挑战杯创新创业竞赛",
        my_role="全栈与原型开发",
        needed_roles="商业计划书 + 数据分析",
        campus="呈贡校区",
        goal="省级金奖",
        note="每周三晚可腾讯会议",
    )
    assert "挑战杯" in card["card_text"]
    assert card["milestones"] and card["red_flags"]

    r_card = client.post(
        "/api/toolkit/team-card",
        json={"competition": "全国大学生数学建模竞赛", "campus": "呈贡校区"},
    )
    assert r_card.status_code == 200 and r_card.json()["card_text"]

    sh = get_secondhand_guard("校内二手电动车/自行车")
    assert len(sh["categories"]) == 4
    assert sh["checks"] and sh["bargain_script"]

    r_sh = client.post("/api/toolkit/secondhand", json={"item_type": "教材与考研专业课资料"})
    assert r_sh.status_code == 200 and r_sh.json()["checks"]


def test_yunnan_travel_and_food_radar_link_api() -> None:
    meta = get_travel_meta()
    assert meta["total"] == 12

    all_rec = recommend_travel()
    assert all_rec["total"] == 12 and len(all_rec["routes"]) == 12

    low_budget = recommend_travel(max_budget=150, campus="呈贡校区")
    assert low_budget["matched"] >= 3
    for rt in low_budget["routes"]:
        assert rt["budget_pp"] <= 150
        assert rt["student_discount"]
        assert rt["linked_food"]
        for fd in rt["linked_food"]:
            assert fd["local_source_url"].startswith("/api/food/source/")

    sample_route = all_rec["routes"][0]
    plan = build_travel_plan(sample_route["id"], campus="东陆校区", people=3)
    assert plan is not None
    assert plan["total_group_budget"] == sample_route["budget_pp"] * 3
    assert plan["packing_checklist"]
    assert build_travel_plan("nonexistent-route-id") is None

    assert client.get("/api/travel/meta").json()["total"] == 12
    r_rec = client.post("/api/travel/recommend", json={"region": "昆明周边半日/一日", "campus": "东陆校区"})
    assert r_rec.status_code == 200 and r_rec.json()["matched"] >= 1
    first_food_url = r_rec.json()["routes"][0]["linked_food"][0]["local_source_url"]
    assert client.get(first_food_url).status_code == 200

    r_plan = client.post("/api/travel/plan", json={"route_id": sample_route["id"], "campus": "呈贡校区", "people": 2})
    assert r_plan.status_code == 200
    assert client.post("/api/travel/plan", json={"route_id": "missing-id", "people": 2}).status_code == 404


def test_vision_intake_and_anti_hallucination_api() -> None:
    presets = get_vision_presets()
    assert len(presets["presets"]) == 3
    assert len(DEMO_PRESETS) == 3

    png_url = _make_png_data_url(32, 20)
    honest = analyze_screenshot(image_data_url=png_url, scene="auto", note_text="", filename="test.png")
    assert honest["scene"] == "metadata_only"
    assert honest["image_meta"]["format"] == "PNG"
    assert honest["image_meta"]["width"] == 32
    assert honest["image_meta"]["height"] == 20

    sched = analyze_screenshot(demo_id="demo_schedule")
    assert sched["scene"] == "schedule" and sched["extracted_schedule"]

    scam = analyze_screenshot(demo_id="demo_scam")
    assert scam["scene"] == "scam" and scam["risk_score"] >= 70

    love = analyze_screenshot(demo_id="demo_love")
    assert love["scene"] == "love" and (love.get("quick_studio") or {}).get("id") == "love"

    # HTTP checks including malformed image -> 400
    assert len(client.get("/api/vision/presets").json()["presets"]) == 3
    r_ok = client.post("/api/vision/analyze", json={"image_data_url": png_url, "scene": "auto"})
    assert r_ok.status_code == 200 and r_ok.json()["image_meta"]["width"] == 32

    r_bad = client.post("/api/vision/analyze", json={"image_data_url": "not-an-image", "scene": "auto"})
    assert r_bad.status_code == 400


def test_smart_chat_profile_personalization_and_new_intents() -> None:
    agent = get_agent()
    food_dl = smart_student_chat(["今晚吃什么？"], agent=agent, user_profile={"campus": "东陆校区"})
    assert food_dl["skill"] in ("life_wellness", "food_radar")
    assert "东陆" in food_dl["answer"]
    assert "已自动对齐你的本地画像" in food_dl["answer"]

    food_radar = smart_student_chat(["有没有推荐的米线和小吃店？"], agent=agent, user_profile={"campus": "东陆校区"})
    assert food_radar["skill"] == "food_radar"
    assert "东陆" in food_radar["answer"]

    commute_res = smart_student_chat(["从呈贡怎么去昆明南站赶高铁？"], agent=agent, user_profile={"campus": "呈贡校区"})
    assert commute_res["skill"] == "campus_commute"
    assert (commute_res.get("quick_studio") or {}).get("id") == "campus_kit_hub"

    guide_res = smart_student_chat(["大学生医保报销流程怎么办理？"], agent=agent)
    assert guide_res["skill"] == "campus_guide"

    travel_res = smart_student_chat(["周末想去斗南花市和滇池海鸥穷游推荐"], agent=agent, user_profile={"campus": "呈贡校区"})
    assert travel_res["skill"] == "yunnan_travel"
    assert (travel_res.get("quick_studio") or {}).get("id") == "travel_hub"

    r_http = client.post(
        "/api/chat/smart",
        json={"session": ["今晚吃什么？"], "user_profile": {"campus": "东陆校区", "grade": "大三"}},
    )
    assert r_http.status_code == 200
    assert r_http.json()["skill"] in ("life_wellness", "food_radar")
    assert "东陆" in r_http.json()["answer"]


def test_ui_assets_and_zero_forbidden_buildings() -> None:
    files_to_scan = [
        YXY_DIR / "extensions" / "campus_toolkit.py",
        YXY_DIR / "extensions" / "yunnan_travel.py",
        YXY_DIR / "extensions" / "vision_intake.py",
        YXY_DIR / "ui" / "campus_super.css",
        YXY_DIR / "ui" / "campus_super.js",
        YXY_DIR / "ui" / "index.html",
    ]
    for fp in files_to_scan:
        txt = fp.read_text(encoding="utf-8")
        for bad in _FORBIDDEN_BUILDINGS:
            assert bad not in txt, f"{bad} leaked in {fp}"

    ui_html = client.get("/ui").text
    assert "校园全能百事通" in ui_html
    assert "云南周末穷游站" in ui_html
    assert "btnProfile" in ui_html
    assert "btnCam" in ui_html
    assert client.get("/ui/campus_super.css").status_code == 200
    assert client.get("/ui/campus_super.js").status_code == 200

    # Ensure JSON serializability of toolkit/travel payloads
    json.dumps(get_toolkit_meta(), ensure_ascii=False)
    json.dumps(get_travel_meta(), ensure_ascii=False)
