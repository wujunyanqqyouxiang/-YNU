#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extensions/yunnan_travel.py · 云小助「云南周末学生党穷游攻略站」引擎

结合学生低预算、半日至两日周末时空条件与云大双校区出发交通，联动 120 家「云大美食雷达」推荐附近吃喝，
并提示各地州景区学生证优惠与避坑实操。
"""
from __future__ import annotations

import re
from typing import Any


TRAVEL_ROUTES: list[dict[str, Any]] = [
    {
        "id": "trv-haigeng-gulls",
        "title": "滇池海埂大坝 × 观红嘴鸥浪漫日落半日线",
        "region": "昆明周边半日/一日",
        "duration": "半日（4–5小时）",
        "budget_pp": 65,
        "student_discount": "大坝全程免费开放（11月–次年3月海鸥季拍照极佳）",
        "transit": "呈贡乘地铁 1 号线转 5 号线「迎海路/渔户村站」约 55 分钟；东陆可公交 171/44 路或骑车直达。",
        "golden_hour": "下午 15:30–18:00 光线斜照西山睡美人与海面波光极温柔，顺光不背影。",
        "highlights": ["近距离投喂盘旋红嘴鸥（建议 5–10 元买合规鸥粮勿用变质零食）", "海埂公园步道吹滇池微风", "远眺西山日落晚霞"],
        "pitfalls": ["周末午后海埂大坝风大且紫外线强，务必随身备墨镜、防风薄外套及防晒霜；切忌在坝上高价黑照摊位被动拍照。"],
        "food_query": "米线 咖啡",
        "food_campus": "东陆校区",
    },
    {
        "id": "trv-laoyuhe",
        "title": "呈贡捞鱼河湿地公园 × 水杉红林看夕阳",
        "region": "昆明周边半日/一日",
        "duration": "半日（3–4小时）",
        "budget_pp": 55,
        "student_discount": "湿地公园大部免费开放，部分花展按季节学生半价约 10–15 元",
        "transit": "就在呈贡区环湖南路！云大呈贡坐地铁 4 号线到「古城站」下车打车/公交 15 分钟即到。",
        "golden_hour": "16:30–18:20 水杉倒影橙红落日全呈贡出片率第一！",
        "highlights": ["水下森林水杉栈道", "环滇池岸边鹅卵石滩踩风", "傍晚顺路去斗南花市买花回寝室"],
        "pitfalls": ["捞鱼河返程高发堵车且地铁不在门口，看完日落前十分钟提前在平台叫网约车回呈贡或斗南。"],
        "food_query": "斗南 仕林街",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-dounan-night",
        "title": "斗南花市夜间花海狂欢 × 仕林街宵夜局",
        "region": "昆明周边半日/一日",
        "duration": "半日/夜游（3小时）",
        "budget_pp": 70,
        "student_discount": "免费入场！10–25 元抱走一大束玫瑰/绣球/满天星",
        "transit": "呈贡大学城站乘地铁 1/4 号线仅 3 站（10 分钟）到「斗南站」或「金桂街站」B口步行即达。",
        "golden_hour": "20:30 主场馆花拍夜市开市最震撼，鲜花品种比白天多且便宜一半。",
        "highlights": ["十块钱实现宿舍桌花自由", "多肉与干花伴手礼选购", "对面「臻味斗南」与斗南美食街现榨玫瑰汁"],
        "pitfalls": ["别急着刚进门第一摊就买！先往里走三圈比价格看花瓣硬挺度，多对比不易买到残花。"],
        "food_query": "斗南",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-citywalk-oldstreet",
        "title": "篆新扫吃 × 翠湖文林街先生坡 Citywalk 一日",
        "region": "昆明周边半日/一日",
        "duration": "一日（7小时）",
        "budget_pp": 95,
        "student_discount": "翠湖、云大东陆银杏道、昆明老街全部免费游览",
        "transit": "呈贡乘 1 号线→潘家湾站（直达篆新），然后步行串联翠湖→先生坡→文林街→文化巷→园西路。",
        "golden_hour": "上午 09:30 先趁新鲜逛篆新，14:00 逛文林街独立咖啡书店，18:00 园西路吃晚餐收尾。",
        "highlights": ["辣辣小吃豆花米线 + 陈绍松冰奶白酒", "纸布石黑胶客厅/卷耳咖啡/卡夫卡", "文林街红豆园/小吉坡8号"],
        "pitfalls": ["篆新切记每样分食小份，否则半小时吃饱后面文林街和园西路全吃不下！"],
        "food_query": "篆新 文林街",
        "food_campus": "东陆校区",
    },
    {
        "id": "trv-xishan-dragon",
        "title": "西山龙门登高俯瞰五百里滇池一日",
        "region": "昆明周边半日/一日",
        "duration": "一日（5小时）",
        "budget_pp": 98,
        "student_discount": "龙门景区凭有效学生证享门票半价（约 ¥15）",
        "transit": "地铁 3 号线直接坐到终点站「西山公园站」，B口出来买往返大巴/缆车或徒步上行。",
        "golden_hour": "09:30–12:00 山顶空气清透俯瞰昆明市区与滇池全景极震撼，下午去南强/老街补能量。",
        "highlights": ["“一登龙门，身价百倍”石窟栈道打卡（尤其适合考研/大创许愿）", "跨滇池索道视野全景"],
        "pitfalls": ["穿防滑好走路的运动鞋；山上风大，想省体力可大巴上山+步行逛龙门石窟再乘缆车下。"],
        "food_query": "南强 过桥米线",
        "food_campus": "东陆校区",
    },
    {
        "id": "trv-ynmuseum-guandu",
        "title": "云南省博物馆（免费预约）× 官渡古镇小吃线",
        "region": "昆明周边半日/一日",
        "duration": "半日（4–5小时）",
        "budget_pp": 60,
        "student_discount": "省博常设展全免费；官方讲解或古镇小吃平价实惠",
        "transit": "呈贡乘 1 号线转 5 号线或打车 20–25 分钟即达（省博就在官渡古镇斜对面）。",
        "golden_hour": "上午看镇馆青铜器牛虎铜案与南诏大理文物，下午过马路吃刚出锅胡麻官渡粑粑。",
        "highlights": ["沉浸看懂古滇国牛虎铜案", "官渡古镇非遗官渡粑粑与饵块小锅", "少有的呈贡超近人文好线"],
        "pitfalls": ["云南省博物馆周一例行闭馆，务必提前在「云南省博物馆」小程序免费实名约票再出发！"],
        "food_query": "小锅米线 汽锅鸡",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-fuxian-lake",
        "title": "澄江抚仙湖 S 湾 × 红沙滩环湖周末微度假",
        "region": "动车2小时周末圈",
        "duration": "两日/一日（1–2天）",
        "budget_pp": 220,
        "student_discount": "禄充景区等凭学生证享半价优惠；S湾/红沙滩免费打卡",
        "transit": "呈贡大学城旁！从呈贡/昆明南站乘动车 20 分钟抵澄江，或学生拼车 1 小时直抵澄江抚仙湖环湖公路。",
        "golden_hour": "16:30–18:30 S 湾木栈道与帆船点点如玻璃海，晴天湖水湛蓝度胜过不少海滨。",
        "highlights": ["太阳山小镇咖啡看“玻璃海”", "正宗铜锅鱼+洋芋饭（呈贡过去巨近！）", "夜晚抬头可见星河"],
        "pitfalls": ["抚仙湖铜锅鱼按条计价，先问清鱼种类与每公斤明码实价再让师傅下锅，小心口头宰客。"],
        "food_query": "铜锅 洋芋",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-jianshui",
        "title": "建水古城百年米轨小火车 × 西门大板井烧豆腐两日",
        "region": "动车2小时周末圈",
        "duration": "周末两日（2天1夜）",
        "budget_pp": 360,
        "student_discount": "朱家花园、建水文庙、朝阳楼凭全日制本科/研究生学生证享半价门票！",
        "transit": "昆明站/昆明南站乘复兴号动车 1 小时 45 分直达建水站（二等座约 ¥58），出站公交进古城。",
        "golden_hour": "傍晚六点紫陶街夜市灯光与西门大板井老摊炭火现烤豆腐，人间烟火感直接满级。",
        "highlights": ["坐复古米轨小火车穿双龙十七孔桥", "正宗建水草芽米线 + 西门大板井老水点豆腐", "买个手工建水紫陶小茶杯当纪念"],
        "pitfalls": ["米轨小火车网红硬座早晚抢手，建议提前 5–7 天在官方购票通道选上午班次。"],
        "food_query": "建水包浆豆腐 米线",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-mile",
        "title": "弥勒东风韵艺术小镇 × 卤鸡米线温泉 1 日/2 日躺平",
        "region": "动车2小时周末圈",
        "duration": "一日/两日（极适合呈贡出发！）",
        "budget_pp": 240,
        "student_discount": "东风韵景区门票凭有效学生证半价（省 ¥30）；云南红酒庄免费品醇",
        "transit": "云大呈贡同学最幸福福利！从昆明南站坐高铁仅 **34 分钟**（票价约 ¥34）就到弥勒站！",
        "golden_hour": "下午 16:00 万花筒红砖艺术群与薰衣草花海夕阳拍剪影极其出片。",
        "highlights": ["红砖万花筒异域城堡感摄影", "正宗弥勒传统秘制卤鸡米线（连吃三碗不过分）", "可泡湖泉生态温泉去班味"],
        "pitfalls": ["东风韵距离高铁站约 20 分钟车程，回程算好动车时间提前叫车。"],
        "food_query": "米线 烧烤",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-dali",
        "title": "大理苍山洱海生态廊道骑行周末两日（青春版）",
        "region": "动车2小时周末圈",
        "duration": "周末两日（周五晚–周日晚）",
        "budget_pp": 480,
        "student_discount": "崇圣寺三塔、苍山洗马潭索道及古城内多个收费小院均对在校学生证半价！",
        "transit": "昆明/昆明南站乘动车 2 小时直达大理站（学生提前抢动车，周五傍晚走周日晚回刚好）。",
        "golden_hour": "周六早起 08:30 在洱海生态廊道龙龛码头看日出与红杉，风吹麦浪不花一分钱！",
        "highlights": ["洱海廊道双人/单人脚踏车自由环湖", "喜洲古镇现烤破酥鲜肉/甜玫瑰喜洲粑粑", "古城人民路夜间民谣漫步"],
        "pitfalls": ["洱海生态廊道外电动车进不去，不要租“黑车绕道”，直接扫廊道内合法共享车最省力安全；注意紫外线防晒！"],
        "food_query": "烤乳扇 卷粉 咖啡",
        "food_campus": "东陆校区",
    },
    {
        "id": "trv-shilin",
        "title": "石林喀斯特世界地质奇观一日快闪（高铁 18 分钟！）",
        "region": "动车2小时周末圈",
        "duration": "一日（6小时）",
        "budget_pp": 175,
        "student_discount": "石林风景区门票学生证半价仅约 ¥65（立省一半门票钱！）",
        "transit": "从呈贡昆明南站坐动车 **18 分钟**（票价约 ¥18）到石林西站，转景区 99 路直通大巴。",
        "golden_hour": "10:30–14:30 大石林「阿诗玛」与剑峰池光线穿过石缝最有纵深感。",
        "highlights": ["世界自然遗产密集灰岩剑峰奇观", "地道撒尼人宜良烤鸭配荞麦粑粑", "上午去下午就能准时回呈贡晚饭"],
        "pitfalls": ["景区内面积庞大步行足够逛核心大小石林，不必被外围带路野导拉去买高价玉石药材。"],
        "food_query": "滇菜 小吃",
        "food_campus": "呈贡校区",
    },
    {
        "id": "trv-chengjiang-fossil",
        "title": "澄江化石地世界自然遗产博物馆 × 抚仙湖科普 1 日",
        "region": "动车2小时周末圈",
        "duration": "一日（5–6小时）",
        "budget_pp": 130,
        "student_discount": "澄江化石地博物馆基础预约全免费！（强烈建议生命科学/地质/全专业云大学子去一次！）",
        "transit": "距云大呈贡校区仅约 35 公里！跟同学合租/顺风/城际大巴 45 分钟即达寒武纪生命大爆发圣地。",
        "golden_hour": "上午沉浸逛馆看 5.18 亿年前澄江生物群真化石，下午去下面抚仙湖畔喝一杯湖景咖啡。",
        "highlights": ["云南大学侯先光教授团队发现推动的世界唯一化石类自然遗产！", "极具云大自豪感的科普地标", "顺路在抚仙湖看日落"],
        "pitfalls": ["博物馆周一闭馆，提前在官方公众号免费预约实名入馆凭证；馆内禁止使用闪光灯拍古生物标本。"],
        "food_query": "咖啡 滇菜",
        "food_campus": "呈贡校区",
    },
]


def _attach_food_and_commute(route: dict[str, Any], campus: str) -> dict[str, Any]:
    from extensions.campus_food import recommend_food  # noqa: PLC0415

    fc = route.get("food_campus") or (campus if campus in ("呈贡校区", "东陆校区") else "全部")
    foods = recommend_food(campus=fc, query=route.get("food_query", ""), limit=3)["items"]
    linked_foods = [
        {
            "id": f["id"],
            "name": f["name"],
            "campus": f["campus"],
            "area": f["area"],
            "avg_price": f["avg_price"],
            "source_platform": f["source_platform"],
            "local_source_url": f["local_source_url"],
            "signature_dishes": f["signature_dishes"][:2],
        }
        for f in foods
    ]
    return {
        **route,
        "linked_food": linked_foods,
        "depart_from": campus,
    }


def get_travel_meta() -> dict[str, Any]:
    """返回云南周末穷游攻略站初始化元数据。"""
    regions = ["全部", "昆明周边半日/一日", "动车2小时周末圈"]
    durations = ["全部", "半日（4–5小时）", "一日", "两日"]
    return {
        "total": len(TRAVEL_ROUTES),
        "regions": regions,
        "durations": durations,
        "campuses": ["呈贡校区", "东陆校区"],
        "budget_tiers": ["不限预算", "100元内微旅行", "250元内高性价比", "500元内跨城周末"],
    }


def recommend_travel(
    region: str = "全部",
    max_budget: int | None = None,
    duration: str = "全部",
    campus: str = "呈贡校区",
    query: str = "",
) -> dict[str, Any]:
    """筛选云南学生党穷游路线，并自动挂接附近 120 家云大美食雷达店铺（附社媒原文跳链）。"""
    reg = (region or "全部").strip()
    dur = (duration or "全部").strip()
    q = (query or "").strip().lower()
    q_terms = [t for t in re.split(r"[\s,，、/或和与]+", q) if t] if q else []
    camp = campus if campus in ("呈贡校区", "东陆校区") else "呈贡校区"

    scored_hits: list[tuple[int, int, dict[str, Any]]] = []
    for idx, r in enumerate(TRAVEL_ROUTES):
        if reg not in ("", "全部") and r["region"] != reg:
            continue
        if max_budget is not None and int(r["budget_pp"]) > int(max_budget):
            continue
        if dur not in ("", "全部"):
            if dur == "半日" and "半日" not in r["duration"] and "夜游" not in r["duration"]:
                continue
            if dur == "一日" and "一日" not in r["duration"]:
                continue
            if dur == "两日" and "两日" not in r["duration"]:
                continue
        match_score = 1
        if q_terms:
            hay = f"{r['title']} {r['region']} {r['transit']} {' '.join(r['highlights'])} {r['student_discount']}".lower()
            match_score = sum(1 for t in q_terms if t in hay)
            if match_score == 0:
                continue
        scored_hits.append((match_score, -idx, _attach_food_and_commute(r, camp)))

    scored_hits.sort(key=lambda x: (x[0], x[1]), reverse=True)
    hits: list[dict[str, Any]] = [item[2] for item in scored_hits]

    if not hits and q:
        pool = [r for r in TRAVEL_ROUTES if reg in ("", "全部") or r["region"] == reg] or TRAVEL_ROUTES
        hits = [_attach_food_and_commute(r, camp) for r in pool[:4]]

    return {
        "total": len(TRAVEL_ROUTES),
        "matched": len(hits),
        "campus": camp,
        "routes": hits,
    }


def build_travel_plan(
    route_id: str,
    campus: str = "呈贡校区",
    people: int = 2,
) -> dict[str, Any] | None:
    """为单条路线生成详细的预算拆解、携带清单位、学生证优惠贴士与美食原文推荐。"""
    rid = (route_id or "").strip()
    found = next((r for r in TRAVEL_ROUTES if r["id"] == rid), None)
    if found is None:
        return None
    enriched = _attach_food_and_commute(found, campus)
    n_ppl = max(1, min(int(people or 2), 20))
    pp = int(found["budget_pp"])
    total_budget = pp * n_ppl
    return {
        **enriched,
        "people": n_ppl,
        "total_group_budget": total_budget,
        "packing_checklist": [
            "带齐本人实体「身份证 + 学生证（加盖学期注册章）」—— 云南大多数景区凭学生证门票直接立减半价！",
            "高海拔/昼夜温差防风薄外套 + 晴雨折伞 + 高倍防晒霜 + 充电宝（满电）",
            "去石林/建水/弥勒/大理等动车路线提前买往返高铁票并看清昆明站 vs 昆明南站（呈贡优先昆明南）！",
        ],
    }
