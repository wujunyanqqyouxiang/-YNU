#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extensions/campus_food.py · 云大美食雷达（小红书 / 大众点评 / 美团 / 抖音 · 社媒溯源引擎）

汇总云南大学呈贡与东陆双校区周边及校内食堂口碑探店清单，每道推荐均可直达站内出处摘录页
(`/api/food/source/{food_id}`) 以及对应社媒原平台检索原帖入口，拒绝杜撰虚假帖子编号，并与恋爱约会、
生活决策轮盘及智能主对话深度打通。
"""
from __future__ import annotations

import html
import json
import random
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote


_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "campus_food_guide.json"

PLATFORM_META: dict[str, dict[str, str]] = {
    "小红书": {"badge": "小红书种草", "color": "#ff2442", "template": "https://www.xiaohongshu.com/search_result?keyword={kw}"},
    "大众点评": {"badge": "大众点评口碑", "color": "#ff6633", "template": "https://www.dianping.com/search/keyword/267/0_{kw}"},
    "美团": {"badge": "美团热销", "color": "#f59e0b", "template": "https://www.meituan.com/s/{kw}"},
    "抖音": {"badge": "抖音探店", "color": "#1e293b", "template": "https://www.douyin.com/search/{kw}"},
}


@lru_cache(maxsize=1)
def _load_raw_catalog() -> dict[str, Any]:
    raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    return dict(raw or {})


def _build_source_links(item: dict[str, Any]) -> list[dict[str, str]]:
    kw_raw = str(item.get("search_keyword") or f"{item.get('name', '')} {item.get('area', '')}").strip()
    kw_enc = quote(kw_raw, safe="")
    links: list[dict[str, str]] = []
    for plat in item.get("platforms") or []:
        meta = PLATFORM_META.get(plat)
        if not meta:
            continue
        links.append({
            "platform": plat,
            "label": f"在{plat}实时搜店/评价 ↗",
            "url": meta["template"].format(kw=kw_enc),
            "color": meta["color"],
        })
    amap_kw = quote(f"昆明 {item.get('name', '').split('（')[0].strip()} {item.get('address_hint', '')[:24]}", safe="")
    links.append({
        "platform": "高德地图",
        "label": "高德实时查位置/营业 ↗",
        "url": f"https://ditu.amap.com/search?query={amap_kw}",
        "color": "#0284c7",
    })
    official_url = str(item.get("extra_official_url") or "").strip()
    if official_url.startswith("https://"):
        links.append({
            "platform": "官方公开",
            "label": "云大官网/公开参考 ↗",
            "url": official_url,
            "color": "#278e83",
        })
    return links


def _enrich_item(raw: dict[str, Any]) -> dict[str, Any]:
    item = dict(raw)
    fid = str(item["id"])
    item["local_source_url"] = f"/api/food/source/{fid}"
    item["source_links"] = _build_source_links(item)
    return item


@lru_cache(maxsize=1)
def _all_items() -> list[dict[str, Any]]:
    data = _load_raw_catalog()
    return [_enrich_item(it) for it in (data.get("items") or [])]


def get_food_by_id(food_id: str) -> dict[str, Any] | None:
    """按唯一 ID 获取美食条目。"""
    fid = (food_id or "").strip()
    for it in _all_items():
        if it["id"] == fid:
            return dict(it)
    return None


def get_food_meta() -> dict[str, Any]:
    """返回云大美食雷达前端初始化元数据（含呈贡/东陆 8 大商圈分布与排序维度）。"""
    items = _all_items()
    campuses = ["全部", "呈贡校区", "东陆校区"]
    campus_counts = {
        "全部": len(items),
        "呈贡校区": sum(1 for it in items if it["campus"] == "呈贡校区"),
        "东陆校区": sum(1 for it in items if it["campus"] == "东陆校区"),
    }
    area_order: list[str] = []
    area_counts: dict[str, int] = {}
    areas_by_campus: dict[str, list[str]] = {"全部": ["全部"], "呈贡校区": ["全部"], "东陆校区": ["全部"]}
    for it in items:
        ar = str(it["area"])
        cp = str(it["campus"])
        area_counts[ar] = area_counts.get(ar, 0) + 1
        if ar not in area_order:
            area_order.append(ar)
        if ar not in areas_by_campus["全部"]:
            areas_by_campus["全部"].append(ar)
        if cp in areas_by_campus and ar not in areas_by_campus[cp]:
            areas_by_campus[cp].append(ar)

    categories = ["全部"] + sorted({str(it["category"]) for it in items})
    scenes = ["全部", "一人食", "情侣约会", "室友聚餐", "夜宵解馋"]
    platforms = ["全部", "小红书", "大众点评", "美团", "抖音"]
    price_bands = ["不限预算", "20元以内", "30元以内", "50元以内", "80元以内"]
    platform_counts: dict[str, int] = {p: 0 for p in ("小红书", "大众点评", "美团", "抖音")}
    for it in items:
        for p in it.get("platforms") or []:
            if p in platform_counts:
                platform_counts[p] += 1

    return {
        "total": len(items),
        "campuses": campuses,
        "campus_counts": campus_counts,
        "areas": ["全部"] + area_order,
        "areas_by_campus": areas_by_campus,
        "area_counts": area_counts,
        "categories": categories,
        "scenes": scenes,
        "platforms": platforms,
        "price_bands": price_bands,
        "platform_counts": platform_counts,
        "sort_options": [
            {"id": "recommend", "label": "综合口碑推荐"},
            {"id": "rating", "label": "评分最高优先 ★"},
            {"id": "price_asc", "label": "人均由低到高 ¥↑"},
            {"id": "price_desc", "label": "人均由高到低 ¥↓"},
        ],
        "curated_note": _load_raw_catalog().get("curated_note", ""),
        "featured_items": items[:6],
    }


def _match_score(item: dict[str, Any], query: str) -> int:
    q = (query or "").strip().lower()
    if not q:
        return 1
    score = 0
    tokens = [t for t in q.replace("，", " ").replace("、", " ").split() if t]
    hay = " ".join([
        item["name"],
        item["campus"],
        item["area"],
        item["category"],
        item["vibe"],
        item["address_hint"],
        item["student_tip"],
        item["source_platform"],
        item["source_title"],
        item["source_excerpt"],
        " ".join(item.get("signature_dishes") or []),
        " ".join(item.get("scenes") or []),
        " ".join(item.get("platforms") or []),
    ]).lower()

    if q in item["name"].lower():
        score += 18
    elif q in hay:
        score += 10
    for tok in tokens:
        if tok in hay:
            score += 4
    # 同义扩展加分，便于自然语言直接命中菜系/商圈/品牌
    syn_groups = [
        ("火锅", "冒菜", "串串", "烫", "瓦香鸡", "鸡公煲", "焖锅", "牛杂"),
        ("米线", "粉", "饵块", "豆花", "过桥", "小锅", "卷粉", "老仓醋", "建新园", "桥香园", "德胜桥", "铁朋", "半坡", "刀敬"),
        ("小吃", "洋芋", "土豆", "乳扇", "鸡脚", "豆腐", "猪蹄", "鲜花饼", "泡鲁达", "豌豆粉", "粑粑", "糯米饭"),
        ("约会", "氛围", "咖啡", "甜品", "小馆", "滇菜", "红豆园", "小吉坡", "卡夫卡", "卷耳", "纸布石", "泰度"),
        ("夜宵", "宵夜", "烧烤", "深夜", "同心烧烤", "火塘", "园西烤肉"),
        ("食堂", "楠苑", "梓苑", "楸苑", "校内"),
        ("野生菌", "菌子", "牛肝菌", "菌彩", "上山菌", "荷鲜居"),
        ("茶饮", "奶茶", "霸王茶姬", "麒麟大口茶", "甜白酒", "古茗", "1点点", "烘焙", "面包", "嘉华"),
        ("篆新", "南强", "老街", "斗南", "七彩", "万达", "吾悦", "第七街区", "新天地", "先生坡", "钱局街", "翠湖"),
    ]
    for grp in syn_groups:
        if any(w in q for w in grp) and any(w in hay for w in grp):
            score += 5
    return score


def recommend_food(
    campus: str = "全部",
    scene: str = "全部",
    category: str = "全部",
    platform: str = "全部",
    max_price: int | None = None,
    query: str = "",
    limit: int = 12,
    area: str = "全部",
    sort_by: str = "recommend",
    offset: int = 0,
) -> dict[str, Any]:
    """按校区/商圈/场景/品类/社媒平台/预算与排序筛选美食推荐并支持分页。"""
    items = _all_items()
    camp = (campus or "全部").strip()
    ar = (area or "全部").strip()
    scn = (scene or "全部").strip()
    cat = (category or "全部").strip()
    plat = (platform or "全部").strip()
    q = (query or "").strip()
    sort_mode = (sort_by or "recommend").strip()

    scored: list[tuple[int, float, dict[str, Any]]] = []
    for it in items:
        if camp not in ("", "全部", "双校区", "双校区联动") and it["campus"] != camp:
            continue
        if ar not in ("", "全部") and it["area"] != ar:
            continue
        if scn not in ("", "全部") and scn not in (it.get("scenes") or []):
            continue
        if cat not in ("", "全部") and it["category"] != cat:
            continue
        if plat not in ("", "全部") and plat not in (it.get("platforms") or []):
            continue
        if max_price is not None and int(it["avg_price"]) > int(max_price):
            continue

        ms = _match_score(it, q)
        if q and ms <= 0:
            continue
        scored.append((ms, float(it.get("rating", 4.6)), it))

    # 若自然语言带超细条件导致 0 条命中，温和回退到同校区精选，避免空白报错
    fallback_used = False
    if not scored and q:
        fallback_used = True
        for it in items:
            if camp not in ("", "全部", "双校区", "双校区联动") and it["campus"] != camp:
                continue
            if ar not in ("", "全部") and it["area"] != ar:
                continue
            if max_price is not None and int(it["avg_price"]) > int(max_price):
                continue
            scored.append((1, float(it.get("rating", 4.6)), it))

    if sort_mode == "price_asc":
        scored.sort(key=lambda tup: (int(tup[2]["avg_price"]), -tup[0], -tup[1]))
    elif sort_mode == "price_desc":
        scored.sort(key=lambda tup: (-int(tup[2]["avg_price"]), -tup[0], -tup[1]))
    elif sort_mode == "rating":
        scored.sort(key=lambda tup: (-tup[1], -tup[0], int(tup[2]["avg_price"])))
    else:
        scored.sort(key=lambda tup: (-tup[0], -tup[1], int(tup[2]["avg_price"])))

    off = max(0, int(offset or 0))
    lim = max(1, min(int(limit or 12), 150))
    out_items = [tup[2] for tup in scored[off : off + lim]]

    return {
        "total": len(items),
        "matched": len(scored),
        "offset": off,
        "limit": lim,
        "has_more": (off + len(out_items)) < len(scored),
        "fallback_used": fallback_used,
        "filters": {
            "campus": camp,
            "area": ar,
            "scene": scn,
            "category": cat,
            "platform": plat,
            "max_price": max_price,
            "query": q,
            "sort_by": sort_mode,
        },
        "items": out_items,
    }


def spin_food_slot(
    campus: str = "全部",
    scene: str = "全部",
    max_price: int | None = None,
    seed: int | None = None,
    area: str = "全部",
    category: str = "全部",
    platform: str = "全部",
) -> dict[str, Any]:
    """美食随机老虎机盲盒（支持确定性 seed 与全部筛选维度联动）。"""
    res = recommend_food(
        campus=campus,
        area=area,
        scene=scene,
        category=category,
        platform=platform,
        max_price=max_price,
        limit=150,
    )
    pool = res["items"] or list(_all_items())
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    picked = rng.choice(pool)
    return {
        "campus": campus or "全部",
        "area": area or "全部",
        "scene": scene or "全部",
        "pool_size": len(pool),
        "picked": picked,
        "candidates": [it["name"] for it in pool],
        "nudge": f"今天告别选择困难！在「{picked['area']}」试试【{picked['name']}】—— 推荐点单：{picked['signature_dishes'][0]}（人均 ¥{picked['avg_price']}）。",
    }


def get_date_food_pairings(
    campus: str = "呈贡校区",
    budget: str = "50-150元日常约会",
    limit: int = 3,
) -> list[dict[str, Any]]:
    """供恋爱专区约会策划调用：按校区与预算筛选高分约会餐饮搭配并保留社媒原文溯源。"""
    if "50元内" in budget:
        max_p = 35
    elif "150-300" in budget:
        max_p = 120
    else:
        max_p = 80

    target_campus = "全部" if "双校区" in campus else campus
    res = recommend_food(campus=target_campus, scene="情侣约会", max_price=max_p, limit=10)
    items = res["items"]
    if len(items) < limit:
        extra = recommend_food(campus=target_campus, max_price=max_p, limit=10)["items"]
        seen = {x["id"] for x in items}
        for x in extra:
            if x["id"] not in seen:
                items.append(x)
                seen.add(x["id"])

    out: list[dict[str, Any]] = []
    for it in items[:limit]:
        out.append({
            "id": it["id"],
            "name": it["name"],
            "campus": it["campus"],
            "area": it["area"],
            "avg_price": it["avg_price"],
            "vibe": it["vibe"],
            "signature_dishes": it["signature_dishes"][:2],
            "platforms": it["platforms"],
            "source_platform": it["source_platform"],
            "source_title": it["source_title"],
            "local_source_url": it["local_source_url"],
            "source_links": it["source_links"],
            "date_reason": f"{it['vibe']} · {it['student_tip']}",
        })
    return out


def get_food_source_html(food_id: str) -> str | None:
    """生成可直接浏览并跳回社媒原平台的『云大美食雷达 · 社媒原文与出处溯源页』HTML。"""
    it = get_food_by_id(food_id)
    if it is None:
        return None

    e = html.escape
    plat_badges = " ".join(
        f'<span class="plat" style="background:{e(PLATFORM_META.get(p, {}).get("color", "#475569"))}">{e(p)}</span>'
        for p in it["platforms"]
    )
    dishes_html = "".join(f"<li>{e(d)}</li>" for d in it["signature_dishes"])
    scenes_html = " · ".join(e(s) for s in it["scenes"])
    jump_buttons = "".join(
        f'<a class="ext-btn" style="background:{e(lk["color"])}" href="{e(lk["url"])}" '
        f'target="_blank" rel="noopener noreferrer">{e(lk["label"])}</a>'
        for lk in it["source_links"]
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{e(it['name'])} · 云大美食雷达原文与社媒出处</title>
<style>
  body{{margin:0;padding:24px 16px;background:#f7f6f2;color:#1b3034;font-family:"Microsoft YaHei UI","PingFang SC",sans-serif;line-height:1.75}}
  .wrap{{max-width:780px;margin:0 auto;background:#fff;border:1px solid #dfe8e2;border-radius:20px;padding:26px 28px;box-shadow:0 14px 36px rgb(26 58 48 / .09)}}
  .top{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;border-bottom:1px solid #e7eee9;padding-bottom:14px;margin-bottom:18px}}
  .back{{color:#24584f;text-decoration:none;font-size:13px;font-weight:700;padding:6px 12px;background:#e8f1ec;border-radius:9px}}
  .plat{{display:inline-block;color:#fff;font-size:11.5px;font-weight:700;padding:3px 9px;border-radius:999px;margin-right:4px}}
  h1{{margin:0 0 8px;font-size:24px;color:#182c2f}}
  .meta{{color:#5a6e72;font-size:13.5px;margin-bottom:16px}}
  .box{{background:#f8faf8;border:1px solid #dce7e1;border-left:4px solid #d95d2b;border-radius:12px;padding:15px 17px;margin:14px 0}}
  .box h3{{margin:0 0 6px;font-size:15px;color:#b84516}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin:14px 0}}
  .card{{border:1px solid #e2ebe5;border-radius:12px;padding:13px 15px;background:#fff}}
  .card h4{{margin:0 0 8px;font-size:13.5px;color:#24584f}}
  ul{{margin:0;padding-left:18px;font-size:13.5px}}
  .links{{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}}
  .ext-btn{{color:#fff;text-decoration:none;font-size:13px;font-weight:700;padding:9px 15px;border-radius:10px;display:inline-flex;align-items:center;gap:6px}}
  .ext-btn:hover{{filter:brightness(1.06)}}
  .notice{{margin-top:18px;font-size:12px;color:#687c80;border-top:1px dashed #dfe8e2;padding-top:12px}}
</style>
</head>
<body>
  <article class="wrap">
    <div class="top">
      <a class="back" href="/">← 返回云小助首页</a>
      <div>{plat_badges}</div>
    </div>
    <h1>🍜 {e(it['name'])}</h1>
    <div class="meta">
      <b>{e(it['campus'])}</b> · {e(it['area'])} · 品类：{e(it['category'])} · 人均 <b>¥{it['avg_price']}</b> · 口碑评分 ★ {it['rating']} · 适配：{scenes_html}
    </div>

    <div class="box">
      <h3>📋 门店口碑档案与核验摘要（主参考：{e(it['source_platform'])}）</h3>
      <p style="margin:0 0 8px;font-weight:700">{e(it['source_title'])}</p>
      <p style="margin:0;font-size:14px">{e(it['source_excerpt'])}</p>
    </div>

    <div class="grid">
      <div class="card">
        <h4>🥢 同学高赞招牌点单</h4>
        <ul>{dishes_html}</ul>
      </div>
      <div class="card">
        <h4>📍 位置与学生避坑贴士</h4>
        <p style="margin:0 0 6px;font-size:13.5px"><b>位置</b>：{e(it['address_hint'])}</p>
        <p style="margin:0 0 6px;font-size:13.5px"><b>营业时段</b>：{e(it['open_hours'])}</p>
        <p style="margin:0;font-size:13.5px"><b>经验提醒</b>：{e(it['student_tip'])}</p>
      </div>
    </div>

    <h4 style="margin:18px 0 8px;font-size:14px;color:#1b3034">🔗 回到社媒原平台实时搜店 &amp; 高德核验实时营业状态：</h4>
    <div class="links">{jump_buttons}</div>

    <p class="notice">
      透明度说明：因小红书、大众点评、美团、抖音等平台存在登录墙与动态防爬 Token，本页外链均采用<strong>对应平台实时关键词搜店入口</strong>与<strong>高德地图实时定位核验</strong>（编号 <code>{e(it['id'])}</code>），绝不杜撰虚假帖子链接；门店最新营业状态、搬迁或菜价变动请以高德与各平台实时搜索页为准。
    </p>
  </article>
</body>
</html>
"""
