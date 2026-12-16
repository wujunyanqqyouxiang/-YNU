#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""campus_life.py · 云小助「宿舍人际·情绪减压与校园生活百宝箱」引擎

覆盖大学生日常高频“小却最耗心神”的生活切面：
  1. 宿舍沟通三阶阶梯话术 + 可复制《寝室友好公约》
  2. 月度生活费结构健康体检 + 拿铁因子节省测算
  3. CBT 认知失真识别与情绪降温落地（含 4-7-8/方框呼吸引导参数）
  4. 云大“今天吃什么 / 去哪散步”决策轮盘（严格使用核验校园真实地标）
"""
from __future__ import annotations

import math
import random
import re
from typing import Any


DORM_SCENARIOS: dict[str, dict[str, Any]] = {
    "深夜作息灯光/外放打扰": {
        "polite": "室友晚安～我明天早上有早八/考试这会想眯一会儿，能不能拜托你先戴一下耳机、屏幕亮度微调低一点点呀？超级感谢！",
        "group": "大家最近作息可能不太对齐，提个温和建议：晚上 23:30 之后寝室大灯关掉各自开台灯，连麦开黑或看视频尽量换耳机，大家互保睡眠咋样～",
        "escalate": "我已经诚恳提醒过好几次深夜外放和亮灯问题了，连续失眠实在扛不住了。从今天起每晚 23:30 后请按寝室基本作息降噪；若继续影响休息，我将先同步给楼栋宿管老师或辅导员协调。",
        "pact_clause": "熄灯与静音约定：工作日 23:30 后关闭主顶灯、语音/游戏切耳机低声交谈。",
    },
    "公共区卫生/垃圾清理分歧": {
        "polite": "这周门口垃圾袋有点满了哈哈，顺手先系上啦～咱寝这周末轮值大扫除时顺便把这角也带一下呗？",
        "group": "最近天气容易有小飞虫/异味，为了大家进门都舒服，我们把垃圾清倒和地面简扫排个 4 宿轮流小日历好不好，一人一周其实就两次顺手～",
        "escalate": "公共卫生区域长时间堆放已经产生卫生和异味问题，我个人不接受长期单方面替大家清理。建议本周末立刻按照学号/床位固定轮值表推进，仍无法履约则请宿管查寝时共同对齐。",
        "pact_clause": "垃圾与公区约法：个人桌面当日清，公共垃圾袋满过八成即由当值人或出门者顺手带下楼。",
    },
    "未经允许用个人物品/带访客留宿": {
        "polite": "哎呀这瓶/这件东西我平常用习惯了有点强迫症认物品，下次要应急借用的话先发消息提前问我一声哈～",
        "group": "立个小规矩保护下大家的私密空间：未经物主同意先不擅动桌上私人物品；带校外或非本寝室朋友进屋留宿前，一定先在群里征求全部室友点头哦！",
        "escalate": "私人物品取用和寝室带人留宿直接涉及个人安全感和校纪规定。如果再发生未告知擅用或私留外人的情况，我必须按楼宇管理规定报告宿管阿姨/辅导员。",
        "pact_clause": "边界与安全守则：不擅动他人贴身及贵重用品；外客进寝提前全员报备、原则上不留宿。",
    },
    "空调温度与电费公摊分歧": {
        "polite": "我觉得空调定在 26 度刚好最舒服也不容易吹感冒，今天先调回 26 度试试看？",
        "group": "天气一变空调分歧很正常哈哈，提议空调统一设为折中的 25–26°C 睡眠微风；如果有人经常白天不在寝室或单独常开高耗电设备，大家摊电费时透明商量就好～",
        "escalate": "极端冷热设定造成持续感冒或高额电费已影响健康，希望大家都能按多数人健康适温原则协调，不能凭个人单方面锁死超低温/无视电费明细。",
        "pact_clause": "能耗分摊透明规则：公用电费线上透明截图均摊；空调默认居中适温（夏26°C/冬适暖）。",
    },
}

BREATHING_PATTERNS: list[dict[str, Any]] = [
    {"id": "478", "name": "4-7-8 睡前焦虑降温法", "inhale": 4, "hold": 7, "exhale": 8, "desc": "伴星心理建议同源呼吸节律：吸气4秒 → 屏息7秒 → 慢呼8秒，快速启动副交感神经减压。"},
    {"id": "box", "name": "4-4-4-4 方框专注稳态呼吸", "inhale": 4, "hold": 4, "exhale": 4, "desc": "考前发抖/答辩候场前做 4 轮：吸4秒 → 停4秒 → 呼4秒 → 停4秒，瞬间稳住手心与语速。"},
    {"id": "55", "name": "5-5 平稳心率日常节拍", "inhale": 5, "hold": 1, "exhale": 5, "desc": "节奏柔和零憋气压力，适合午间或晚自习间隙闭眼恢复精力。"},
]

_CAMPAIGN_SPOTS: dict[tuple[str, str], list[dict[str, str]]] = {
    ("呈贡校区", "吃什么"): [
        {"title": "楠苑食堂二楼特色窗口（热辣炒饭/米线）", "tag": "校内实惠 · 12–18元", "note": "不用出校门，出餐快、适合课间冲刺回血！"},
        {"title": "楸苑食堂风味窗口 / 小碗自选菜", "tag": "均衡荤素 · 14–20元", "note": "挑两样青菜配一份荤菜，比单点外卖健康得多。"},
        {"title": "梓苑食堂热汤砂锅 / 现煮面食", "tag": "暖胃回魂 · 13–18元", "note": "晚上微风发凉时一碗热砂锅瞬间治愈。"},
        {"title": "仕林街小吃拼盘（烤饵块 + 鲜榨果汁/豆花米线）", "tag": "校外解馋 · 20–35元", "note": "下课后约上搭子溜出校门逛一圈换换空气！"},
        {"title": "轻食减脂草本沙拉 + 冰豆浆自组", "tag": "清爽控卡 · 15–22元", "note": "连吃三天重油外卖后给自己肠道放天假。"},
    ],
    ("呈贡校区", "去哪放空散步"): [
        {"title": "泽湖环湖步道追一场 18:00 日落", "tag": "零消费高治愈 · 25分钟", "note": "呈贡最顶配的免费露天电影院，看水鸟划开湖面瞬间忘掉 deadline。"},
        {"title": "银杏大道树荫慢走（不看手机15分钟）", "tag": "视觉洗眼 · 15分钟", "note": "放空大脑最佳天然长廊，比原地干刷短视频解压 10 倍。"},
        {"title": "格物楼外广场吹风 + 看晚霞天际线", "tag": "宽阔视野 · 20分钟", "note": "离教学片区近，课余走两圈立刻把紧绷肩膀松下来。"},
        {"title": "天文台外围晴夜绿道抬头数星星", "tag": "夜风独处 · 30分钟", "note": "记住带上外套，在深蓝星空下你会觉得今天的小破事其实超渺小。"},
    ],
    ("呈贡校区", "安静自习去哪"): [
        {"title": "呈贡图书馆二/三楼静音阅览区", "tag": "沉浸安静 · 空调WiFi满格", "note": "带好水杯和耳机，周围全是埋头苦学的同学，专注氛围直接拉满。"},
        {"title": "格物楼空闲教室（避开高峰大课）", "tag": "宽敞桌面 · 白天通透", "note": "适合摊开草稿纸演算高数/算法题或写整段课程报告。"},
        {"title": "力行楼静音研讨与走廊自习角", "tag": "工科专注 · 电源充足", "note": "电脑赶代码、做科研实验前最顺手的高效停靠点。"},
        {"title": "泽湖清晨环湖长椅（背单词/读文献）", "tag": "清风醒脑 · 不犯困", "note": "早八前背英语或过 PPT 大纲，比窝在床上清醒五倍。"},
    ],
    ("东陆校区", "吃什么"): [
        {"title": "东陆校内食堂热气饭菜", "tag": "踏实饱腹 · 12–17元", "note": "百年老校区的实在烟火气，性价比拉满。"},
        {"title": "园西路地道老昆明小吃街（小锅米线/炸洋芋）", "tag": "市井经典 · 15–28元", "note": "步行几分钟直达，快乐碳水永不过时。"},
        {"title": "文林街暖灯小馆简餐 / 咖啡简食", "tag": "文艺慢吃 · 28–45元", "note": "适合想安静一个人看本书或找好朋友细聊的时候。"},
    ],
    ("东陆校区", "去哪放空散步"): [
        {"title": "会泽院石阶坐 10 分钟感受百年树影", "tag": "沉静氛围 · 15分钟", "note": "坐在老建筑前发会呆，浮躁感立马会被历史厚重感接住。"},
        {"title": "东陆银杏道 × 至公堂慢行一圈", "tag": "老校园漫游 · 20分钟", "note": "步子放慢一半，每踩一片落叶算今天一个小小打卡。"},
        {"title": "翠湖公园九曲桥散步晒太阳", "tag": "城市绿肺 · 30分钟", "note": "出校南门即到，看湖面与微风比任何鸡汤管用。"},
        {"title": "文化巷独立书店翻两章闲书", "tag": "避世充电 · 40分钟", "note": "不带专业教材、纯粹挑一本自己喜欢的小说放空。"},
    ],
    ("东陆校区", "安静自习去哪"): [
        {"title": "东陆校区图书馆安静阅览室", "tag": "古朴沉静 · 零手机干扰", "note": "老校区典雅厚重的书香环境，论文阅读和背诵专业课极佳。"},
        {"title": "映秋院附近树荫长椅", "tag": "清幽微风 · 适合构思", "note": "写开题思路或梳理综述逻辑时换个自然视线更出灵感。"},
        {"title": "文林街安静书咖/靠窗单人自习桌", "tag": "轻背景音 · 2小时冲刺", "note": "适合对纯死寂环境轻微压抑时，配一杯美式推完作业收尾。"},
    ],
}


def get_life_meta() -> dict[str, Any]:
    return {
        "dorm_scenarios": list(DORM_SCENARIOS.keys()),
        "severities": ["初次轻度（刚发生1次）", "中度反复（提醒过又犯）", "长期严峻（已影响健康安全）"],
        "stressors": ["学业考试/ddl", "同辈比较内耗", "亲密与人际矛盾", "未来出路迷茫", "深夜莫名情绪低落"],
        "breathing_patterns": BREATHING_PATTERNS,
        "campuses": ["呈贡校区", "东陆校区"],
        "wheel_modes": ["吃什么", "去哪放空散步", "安静自习去哪"],
    }


def generate_dorm_solution(
    scenario: str = "深夜作息灯光/外放打扰",
    severity: str = "中度反复（提醒过又犯）",
    roommate_style: str = "平时关系还算正常",
) -> dict[str, Any]:
    """生成寝室边界沟通三阶脚本与完整宿舍友好公约模板。"""
    s = DORM_SCENARIOS.get(scenario) or DORM_SCENARIOS["深夜作息灯光/外放打扰"]
    rec_tier = 1 if "初次" in severity else (2 if "中度" in severity else 3)
    all_clauses = [v["pact_clause"] for v in DORM_SCENARIOS.values()]
    pact_text = "【我们的寝室友好小公约（互不打扰、住得舒心版）】\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(all_clauses, 1))

    return {
        "scenario": scenario,
        "severity": severity,
        "recommended_tier": rec_tier,
        "scripts": [
            {"tier": 1, "title": "私下友好拍一拍（保全面子、软提醒）", "text": s["polite"]},
            {"tier": 2, "title": "寝室群“对事不对人”群体立规", "text": s["group"]},
            {"tier": 3, "title": "明确立场 + 宿管/辅导员升级底线方案", "text": s["escalate"]},
        ],
        "dorm_pact_template": pact_text,
        "golden_rule": f"鉴于对方性格「{roommate_style}」：切忌半夜情绪炸裂直接摔东西互呛，也不要憋到期末彻底冷战；白天心情平缓时发第 {rec_tier} 档最有效。",
    }


def analyze_campus_budget(
    monthly_total: float = 1500.0,
    food: float = 650.0,
    drinks_snacks: float = 280.0,
    social: float = 220.0,
    study: float = 120.0,
    daily: float = 150.0,
    savings: float = 80.0,
) -> dict[str, Any]:
    """诊断月度大学生生活费结构，测算拿铁因子节省与健康度评分。"""
    raw_vals = [float(monthly_total), float(food), float(drinks_snacks), float(social), float(study), float(daily), float(savings)]
    if not all(math.isfinite(x) for x in raw_vals):
        raise ValueError("月度总预算与各项支出必须为有限有效数值（拒绝 NaN/Infinity）")
    budget = max(100.0, float(monthly_total))
    c_food = max(0.0, float(food))
    c_drinks = max(0.0, float(drinks_snacks))
    c_social = max(0.0, float(social))
    c_study = max(0.0, float(study))
    c_daily = max(0.0, float(daily))
    c_savings = max(0.0, float(savings))
    cats = [
        ("一日正餐", c_food),
        ("奶茶零食夜宵", c_drinks),
        ("社交约会娱乐", c_social),
        ("学习打印考证", c_study),
        ("日用通讯网费", c_daily),
        ("强制应急储蓄", c_savings),
    ]
    spent_total = sum(v for _, v in cats)
    gap = round(budget - spent_total, 1)
    breakdown = [{"name": n, "amount": round(v, 1), "pct": round((v / budget) * 100, 1)} for n, v in cats]

    latte_trim_month = round(c_drinks * 0.3, 1)
    latte_semester = round(latte_trim_month * 4.5, 1)

    flags: list[str] = []
    score = 86
    if gap < 0:
        score -= 25
        flags.append(f"⚠️ 计划支出已透支预算 {abs(gap):.0f} 元/月，月底有极大概率陷入花呗或向家里临时要钱窘境。")
    if c_drinks / budget > 0.18:
        score -= 14
        flags.append(f"🧋 「奶茶/夜宵外卖」占到生活费 {(c_drinks/budget)*100:.0f}%，每少点 3 成就能多攒出一学期 {latte_semester:.0f} 元旅游/电子设备基金！")
    if c_food / budget < 0.30 and c_food > 0:
        score -= 8
        flags.append("🍚 正餐预算偏低，小心因为总拿零食凑合导致掉秤乏力或胃部不适。")
    if c_savings / budget < 0.05:
        score -= 8
        flags.append("🛟 月末几乎没有预留突发应急缓冲金（如临时买药、聚餐、资料费）。")
    if not flags:
        flags.append("✅ 本月收支分配处于很稳健的校园 50/30/20 健康区间，应急储蓄也有所兼顾！")

    score = max(15, min(98, score))
    return {
        "monthly_total": round(budget, 1),
        "allocated_total": round(spent_total, 1),
        "remaining_gap": gap,
        "health_score": score,
        "breakdown": breakdown,
        "latte_factor_trim_monthly": latte_trim_month,
        "latte_factor_semester_save": latte_semester,
        "flags": flags,
        "campus_saving_tips": [
            "利用呈贡/东陆校内食堂热菜拼餐替代每晚 25+ 元高配送费外卖，一月直省 200+ 元。",
            "学校提供正版校园软件（MATLAB/Office等）与免费图书馆海量文献，不必在淘宝冤枉买付费文库账号。",
        ],
    }


def reframe_cbt_thought(
    negative_thought: str,
    stressor: str = "学业考试/ddl",
) -> dict[str, Any]:
    """CBT 认知失真识别 + 苏格拉底反证重构 + 5-4-3-2-1 接地降噪微行动。"""
    text = (negative_thought or "").strip()
    if not text:
        raise ValueError("请写下此刻脑海里正在折磨你的念头")

    distress = bool(re.search(r"(?:活不下去|想死|自残|自杀|彻底没救|不想活)", text))
    distortions: list[dict[str, str]] = []
    if re.search(r"全完了|彻底毁|完蛋|绝对不可能|永远没戏|废了", text):
        distortions.append({"name": "灾难化推演（Catastrophizing）", "cue": "把当前一次挫折直接外推成整个人生的彻底崩盘。"})
    if re.search(r"都是我|全怪|没用|真笨|一无是处|太差劲", text):
        distortions.append({"name": "贴标签与过度自责", "cue": "把一次发挥不佳当成自己“整个人能力不行”。"})
    if re.search(r"肯定在讨厌|一定觉得我|大家都在笑|别人都比我", text):
        distortions.append({"name": "读心术与盲目比较（Mind Reading）", "cue": "在没有任何证据时擅自猜测别人的负面想法，放大了社交耻感。"})
    if re.search(r"必须|一定要|不能允许|要是当时没有", text):
        distortions.append({"name": "僵化“应该”句式（Should Statements）", "cue": "给自己上了一条不许犯错、不许休息的铁链。"})

    if not distortions:
        distortions.append({"name": "高压反刍（Stress Rumination）", "cue": "反复嚼着同一个坏结局，耗干当下能用来休息或微调行动的电量。"})

    balanced = (
        f"虽然现在「{stressor}」确实让人喘不过气，但“此刻做得还不够好 / 暂时搞砸了”是一个具体的客观局面，不等于“我这个人废掉了”。"
        "把眼光缩回未来 24 小时里我还能稳稳抓在手里的一件小事（哪怕只是睡个整觉、或先看懂 3 页基础概念），就已经在重夺掌控权。"
    )

    crisis_note = (
        "🚨 【重要关怀】如果情绪痛苦已经严重压得喘不过气或浮现自伤念头，请立刻联系云南大学呈贡/东陆校区心理健康教育与咨询中心、"
        "辅导员、值得信任的家人朋友，或拨打专业心理援助热线（如昆明市/全国24小时心理援助热线），你绝不是一个人在扛！"
        if distress else ""
    )

    return {
        "stressor": stressor,
        "distress_alert": distress,
        "crisis_note": crisis_note,
        "distortions": distortions,
        "balanced_reframe": balanced,
        "grounding_54321": [
            "👀 环顾四周说出 5 个你此刻看见的寻常物件颜色",
            "✋ 摸摸眼前 4 种不同材质的物体质感（桌面、纸页、衣袖、水杯）",
            "👂 安静听清周围 3 种细微声音（风声、翻书声、键盘声）",
            "🌬️ 深嗅并慢慢呼出 2 口长长的热气，感受双脚稳稳踩在地面的踏实感",
        ],
    }


def spin_campus_decision(
    campus: str = "呈贡校区",
    mode: str = "吃什么",
    custom_options: list[str] | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    """为选择困难症大学生在核验真实地标/社媒美食里公平摇出一个当下好去处。"""
    if mode == "吃什么":
        from extensions.campus_food import recommend_food  # noqa: PLC0415

        food_res = recommend_food(campus=campus, limit=60)
        pool: list[dict[str, Any]] = [
            {
                "title": f"{it['name']}（{it['area']}）",
                "tag": f"{it['source_platform']}热推 · 人均¥{it['avg_price']} · {it['category']}",
                "note": f"必点：{' / '.join(it['signature_dishes'][:2])}。{it['student_tip']}",
                "food_id": it["id"],
                "avg_price": it["avg_price"],
                "platforms": it["platforms"],
                "source_platform": it["source_platform"],
                "source_title": it["source_title"],
                "local_source_url": it["local_source_url"],
                "source_links": it["source_links"],
            }
            for it in food_res["items"]
        ]
        if not pool:
            pool = list(_CAMPAIGN_SPOTS.get((campus, mode)) or _CAMPAIGN_SPOTS[("呈贡校区", "吃什么")])
    else:
        pool = list(_CAMPAIGN_SPOTS.get((campus, mode)) or _CAMPAIGN_SPOTS[("呈贡校区", "吃什么")])

    for c in (custom_options or []):
        raw = str(c).strip()
        txt = re.sub(r"<[^>]*>", "", raw)
        txt = re.sub(r"(?i)(?:on\w+\s*=|javascript:)", "", txt)
        txt = re.sub(r"[<>\"']", "", txt).strip()[:60]
        if txt:
            pool.append({"title": txt, "tag": "自定义候选", "note": "顺从你的心意加上来的私藏选项！"})

    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    picked = rng.choice(pool)
    return {
        "campus": campus,
        "mode": mode,
        "picked": picked,
        "pool_size": len(pool),
        "candidates": [p["title"] for p in pool],
        "nudge": f"不用继续左右纠结浪费 15 分钟啦，今天就决定是「{picked['title']}」—— 出发吧！",
    }
