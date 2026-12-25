"""End-to-end tests for Campus Food Radar (multi-platform sourcing, /api/food/*, cross-module hooks, and UI polish assets)."""

from __future__ import annotations

import html
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
YXY_DIR = REPO_ROOT / "yxy-agent"
if str(YXY_DIR) not in sys.path:
    sys.path.insert(0, str(YXY_DIR))

os.environ["DEEPSEEK_API_KEY"] = ""

import ui_server  # noqa: E402
from agent.loop import get_agent  # noqa: E402
from extensions.campus_food import (  # noqa: E402
    get_date_food_pairings,
    get_food_by_id,
    get_food_meta,
    get_food_source_html,
    recommend_food,
    spin_food_slot,
)
from extensions.campus_life import spin_campus_decision  # noqa: E402
from extensions.love_advisor import generate_campus_date_plan  # noqa: E402
from extensions.smart_chat import smart_student_chat  # noqa: E402

client = TestClient(ui_server.app)


def test_food_dataset_and_filters() -> None:
    meta = get_food_meta()
    assert meta["total"] == 50
    assert meta["campus_counts"]["呈贡校区"] == 25
    assert meta["campus_counts"]["东陆校区"] == 25
    assert {"呈贡校区", "东陆校区"}.issubset(set(meta["campuses"]))
    assert {"小红书", "大众点评", "美团", "抖音"}.issubset(set(meta["platform_counts"].keys()))
    assert len(meta["areas"]) >= 7  # "全部" + 6 大实名核验商圈片区

    cg_xhs = recommend_food(campus="呈贡校区", platform="小红书", max_price=30, sort_by="price_asc", limit=15)
    assert cg_xhs["items"]
    prices = [x["avg_price"] for x in cg_xhs["items"]]
    assert prices == sorted(prices)
    for it in cg_xhs["items"]:
        assert it["campus"] == "呈贡校区"
        assert "小红书" in it["platforms"]
        assert it["avg_price"] <= 30
        assert it["local_source_url"] == f"/api/food/source/{it['id']}"
        assert any(lk["url"].startswith("https://") for lk in it["source_links"])

    # 商圈筛选与分页测试
    p1 = recommend_food(campus="东陆校区", area="文林街/文化巷/东陆周边", offset=0, limit=5)
    p2 = recommend_food(campus="东陆校区", area="文林街/文化巷/东陆周边", offset=5, limit=5)
    assert p1["matched"] == 10 and p1["has_more"] is True
    assert len(p1["items"]) == 5 and len(p2["items"]) == 5
    assert {x["id"] for x in p1["items"]}.isdisjoint({x["id"] for x in p2["items"]})

    dl_date = recommend_food(campus="东陆校区", scene="情侣约会", sort_by="rating", limit=6)
    assert dl_date["items"]
    assert all(it["campus"] == "东陆校区" for it in dl_date["items"])


def test_food_slot_and_source_html() -> None:
    s1 = spin_food_slot(campus="呈贡校区", seed=42)
    s2 = spin_food_slot(campus="呈贡校区", seed=42)
    assert s1["picked"]["id"] == s2["picked"]["id"]
    fid = s1["picked"]["id"]
    assert get_food_by_id(fid) is not None

    page = get_food_source_html(fid) or ""
    assert html.escape(s1["picked"]["name"]) in page
    assert "回到社媒原平台" in page
    assert "https://" in page
    assert get_food_source_html("nonexistent-food-id") is None


def test_food_http_endpoints_and_ui_polish_assets() -> None:
    assert client.get("/ui/campus_food.css").status_code == 200
    assert client.get("/ui/campus_food.js").status_code == 200
    assert client.get("/ui/ui_polish.css").status_code == 200
    assert client.get("/ui/ui_polish.js").status_code == 200

    meta_resp = client.get("/api/food/meta")
    assert meta_resp.status_code == 200 and meta_resp.json()["total"] >= 18

    rec_resp = client.post(
        "/api/food/recommend",
        json={"campus": "东陆校区", "platform": "大众点评", "query": "豆花", "limit": 5},
    )
    assert rec_resp.status_code == 200
    items = rec_resp.json()["items"]
    assert items and any("豆花" in x["name"] for x in items)

    spin_resp = client.post("/api/food/spin", json={"campus": "呈贡校区", "seed": 5})
    assert spin_resp.status_code == 200
    picked_id = spin_resp.json()["picked"]["id"]

    src_ok = client.get(f"/api/food/source/{picked_id}")
    assert src_ok.status_code == 200
    assert "text/html" in src_ok.headers.get("content-type", "")
    assert html.escape(spin_resp.json()["picked"]["name"]) in src_ok.text

    src_404 = client.get("/api/food/source/does-not-exist")
    assert src_404.status_code == 404


def test_cross_module_integrations_and_smart_chat() -> None:
    dp = generate_campus_date_plan(campus="呈贡校区", budget="50-150元日常约会", vibe="文艺漫步")
    assert dp["recommended_food"]
    assert all(f["local_source_url"].startswith("/api/food/source/") for f in dp["recommended_food"])

    wh = spin_campus_decision("呈贡校区", "吃什么", seed=3)
    assert wh["picked"].get("local_source_url", "").startswith("/api/food/source/")
    assert wh["picked"].get("platforms")

    agent = get_agent()
    res = smart_student_chat(["呈贡仕林街有什么小红书推荐的美食？"], agent=agent)
    assert res["skill"] == "food_radar"
    assert "/api/food/source/" in res["answer"]
    assert "search_campus_food" in res["tools_called"]
    assert (res.get("quick_studio") or {}).get("id") == "food_hub"

    # Follow-up Campus Switch preserves food context cleanly
    res2 = smart_student_chat(["呈贡仕林街有什么小红书推荐的美食？", "那东陆呢？"], agent=agent)
    assert "东陆校区" in res2["answer"]
    assert "/api/food/source/" in res2["answer"]

    # Multi-area smart chat coverage across 120 spots
    res_zx = smart_student_chat(["篆新农贸市场和南强街巷有什么必吃美食？"], agent=agent)
    assert res_zx["skill"] == "food_radar"
    assert "东陆校区" in res_zx["answer"] and "/api/food/source/" in res_zx["answer"]

    res_qc = smart_student_chat(["呈贡万达和七彩云南第壹城推荐吃什么？"], agent=agent)
    assert res_qc["skill"] == "food_radar"
    assert "呈贡校区" in res_qc["answer"] and "/api/food/source/" in res_qc["answer"]

    # Love Date chat includes顺路餐厅 + 原文溯源
    res_love = smart_student_chat(["周末带喜欢的人在呈贡校区附近约会去哪玩合适？"], agent=agent)
    assert res_love["skill"] == "love_coach"
    assert "/api/food/source/" in res_love["answer"]

    pairings = get_date_food_pairings("东陆校区", "50元内轻预算", limit=2)
    assert pairings and all(p["campus"] == "东陆校区" for p in pairings)


def test_food_data_and_assets_no_forbidden_buildings() -> None:
    forbidden = ("\u6587\u5178\u697c", "\u77e5\u8fdc\u697c")
    targets = [
        YXY_DIR / "data" / "campus_food_guide.json",
        YXY_DIR / "extensions" / "campus_food.py",
        YXY_DIR / "ui" / "campus_food.js",
        YXY_DIR / "ui" / "campus_food.css",
        YXY_DIR / "ui" / "ui_polish.css",
        YXY_DIR / "ui" / "ui_polish.js",
    ]
    for p in targets:
        txt = p.read_text(encoding="utf-8")
        for fw in forbidden:
            assert fw not in txt, f"Forbidden token in {p}"
