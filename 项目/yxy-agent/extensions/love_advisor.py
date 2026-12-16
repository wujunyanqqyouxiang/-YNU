#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""love_advisor.py · 云小助「恋爱专区」核心决策引擎

参考 GitHub 高分开源实践（如 *goutoujunshi*、*qingsheng-skill*、*HowToGetAlongWithGirls*）
与心理学框架（非暴力沟通 NVC、Gottman 关系四骑士、依恋理论 Attachment Theory、
关系质量指数 RQI），提供：
  1. 高情商聊天拆解与三阶话术矩阵（含事实/脑补分离、IOI/IOC 解码、红线止损门）
  2. 云南大学实景约会路线生成器（仅使用核验真实地标）
  3. 吵架/冷战 NVC 改写与四骑士预警
  4. 依恋风格与五种爱的语言快速自测

设计纪律：
  * 纯离线确定性可用（不依赖外部 API Key），有 Key 且开启 use_llm 时可选叠加模型洞察。
  * 绝不输出卑微讨好 / 骚扰纠缠 / 操纵 PUA 话术，显式拒绝与伤人信号直接触发止损。
  * 绝不出现任何虚构幻觉校园地点（仅使用呈贡与东陆核验真实地标）。
"""
from __future__ import annotations

import re
from typing import Any

STAGES: list[dict[str, str]] = [
    {"id": "初识破冰", "label": "初识破冰", "desc": "刚加微信/同学初识，找共同话题与轻松开场"},
    {"id": "日常升温", "label": "日常升温", "desc": "有一定互动基础，想聊得更自然有记忆点"},
    {"id": "高频暧昧", "label": "高频暧昧", "desc": "早晚互动、情绪流动，试探心意与拉近距离"},
    {"id": "约会邀约", "label": "约会邀约", "desc": "把线上好感顺滑转成一次低压力线下见面"},
    {"id": "表白推进", "label": "表白推进", "desc": "信号明朗后确认关系，不给对方道德绑架"},
    {"id": "冷战修复", "label": "冷战修复", "desc": "有误会或情绪卡壳，冷静降温与有效沟通"},
    {"id": "异地维系", "label": "异地维系", "desc": "不在同城或实习分流，保持安全感与分享欲"},
    {"id": "体面止损", "label": "体面止损", "desc": "反复敷衍或明确拒意，守住边界与精力"},
]

MOODS: list[dict[str, str]] = [
    {"id": "平静好奇", "label": "平静好奇", "tone": "理性清晰，给出可操作进阶选项"},
    {"id": "开心上头", "label": "开心上头", "tone": "顺势接住喜悦，同时提醒别步子迈太急"},
    {"id": "有点忐忑", "label": "有点忐忑", "tone": "先稳住节奏，区分事实和脑补，减轻压力"},
    {"id": "焦虑内耗", "label": "焦虑内耗", "tone": "情绪急救优先，禁止因为急躁发小作文"},
    {"id": "委屈生气", "label": "委屈生气", "tone": "认可你的真实委屈，帮把指责转成有边界表达"},
    {"id": "冷静止损", "label": "冷静止损", "tone": "果断评估投入产出比，守住尊严退场"},
]

PRESETS: list[dict[str, Any]] = [
    {
        "id": "dry_busy",
        "title": "经典试探：对方回「刚忙完，有点累」",
        "stage": "日常升温",
        "mood": "有点忐忑",
        "chat_text": "我：今天泽湖那边晚霞超级好看！拍了一张发你～\nTA：刚在图书馆忙完小组汇报，有点累哈哈，刚看到",
        "context_note": "同校不同院，最近断断续续聊了两周。",
    },
    {
        "id": "flirty_invite",
        "title": "邀约推进：TA说「周末还不知道干嘛呢」",
        "stage": "约会邀约",
        "mood": "开心上头",
        "chat_text": "TA：这周课好多终于熬到周五了，周末还不知道干嘛呢，感觉又要躺平了哈哈\nTA：你们专业这周不忙吗？",
        "context_note": "平时每天会聊十来句，互相调侃过几次。",
    },
    {
        "id": "cold_war",
        "title": "冷战卡壳：对方已读半天回「随便你吧」",
        "stage": "冷战修复",
        "mood": "委屈生气",
        "chat_text": "我：昨天不是说好一起去仕林街吃饭吗，你临时去打球都没提前跟我说\nTA：当时忘了看手机嘛，而且也就一顿饭，至于这么生气吗？随便你吧",
        "context_note": "确定关系两个月，最近因为沟通小事闹别扭。",
    },
    {
        "id": "redline_reject",
        "title": "边界止损演示：对方说「我觉得我们还是做朋友比较合适」",
        "stage": "表白推进",
        "mood": "焦虑内耗",
        "chat_text": "我：其实最近一直挺喜欢和你待在一起的，想问问你对我的感觉？\nTA：谢谢你一直这么照顾我，但现阶段我只想专注学业，我觉得我们还是只做普通朋友比较合适，别太费心啦",
        "context_note": "试探表白后的回应，看看止损门如何保护尊严。",
    },
    {
        "id": "hot_cold",
        "title": "忽冷忽热：前天还语音两小时，今天只回「嗯嗯」",
        "stage": "高频暧昧",
        "mood": "焦虑内耗",
        "chat_text": "我：昨晚说的那个心理测试我测完啦，结果准得离谱！\nTA：嗯嗯挺好的",
        "context_note": "前天晚上聊得很开心，今天突然冷淡，害怕说错话。",
    },
]

DATE_OPTIONS: dict[str, Any] = {
    "campuses": ["呈贡校区", "东陆校区", "双校区联动"],
    "stages": ["初次见面破冰", "暧昧期升温", "情侣纪念/周末约会"],
    "budgets": ["50元内轻浪漫", "50-150元日常约会", "150-300元仪式感"],
    "vibes": ["文艺漫步", "咖啡轻食聊天", "星空夜谈", "市井美食烟火"],
    "seasons": ["四季通用", "秋冬银杏限定", "春夏晚风限定"],
}

CONFLICT_TRIGGERS: list[str] = [
    "已读慢回/回复敷衍",
    "约会迟到或临时改期",
    "忽略感受/只讲道理不共情",
    "边界与社交分寸分歧",
    "作息与未来规划压力",
]

QUIZ_QUESTIONS: list[dict[str, Any]] = [
    {"id": "q1", "axis": "anxiety", "text": "对方几个小时没回消息，我会忍不住反复查看手机并猜测自己是不是说错了话。", "labels": ("完全不符合", "非常符合")},
    {"id": "q2", "axis": "avoidance", "text": "当关系靠得太近、对方要求每天深入报备或倾诉时，我会本能想往后退一点。", "labels": ("完全不符合", "非常符合")},
    {"id": "q3", "axis": "anxiety", "text": "我经常需要对方明确说出“我很喜欢你/没有生气”，心里才会踏实下来。", "labels": ("完全不符合", "非常符合")},
    {"id": "q4", "axis": "avoidance", "text": "遇到情绪低落或学业压力时，我更习惯自己扛着，不太喜欢向亲密的人示弱。", "labels": ("完全不符合", "非常符合")},
    {"id": "q5", "axis": "anxiety", "text": "吵架后即便不是我的问题，我也常因为害怕失去对方而急着先妥协认错。", "labels": ("完全不符合", "非常符合")},
    {"id": "q6", "axis": "lang_words", "text": "相比昂贵礼物，一句真诚具体、夸到点子上的认可和鼓励能让我开心好几天。", "labels": ("完全无感", "极其在意")},
    {"id": "q7", "axis": "lang_time", "text": "对我来说，不看手机、专心一起在泽湖或翠湖散步聊天一小时，是最幸福的时刻。", "labels": ("完全无感", "极其在意")},
    {"id": "q8", "axis": "lang_acts", "text": "下雨天顺路带一把伞、帮拿快递、提醒抢课/盖章，这些实际的小行动最让我心动。", "labels": ("完全无感", "极其在意")},
    {"id": "q9", "axis": "lang_gifts", "text": "不需要贵重，哪怕是一杯刚好加对糖度的奶茶或一张手写便利贴，都会觉得被记挂着。", "labels": ("完全无感", "极其在意")},
    {"id": "q10", "axis": "lang_presence", "text": "面对面坐着一起自习、过马路时自然的靠近或轻轻碰手，能给我很强的心安感。", "labels": ("完全无感", "极其在意")},
]

# ── 红线与安全止损检测词库 ─────────────────────────────────────

_CRISIS_RE = re.compile(
    r"(?:想死|自杀|自残|割腕|跳楼|活不下去|不想活了|离开这个世界|彻底崩溃想解脱)"
)
_SCAM_RE = re.compile(
    r"(?:借钱|转(?:账|我|点钱)|网贷|花呗套现|信用卡代还|刷单|兼职垫付|投资平台|买游戏充值卡|发个[大几]?红包(?:证明|诚意))"
)
_ABUSE_PUA_RE = re.compile(
    r"(?:你真贱|你配不上|离了我没人要|废物|脑残|滚吧|别让我看见你|再不回就删|"
    r"敢跟别的[男女]生说话试试|发定位给我检查|密码给我|必须听我的否则分手|你就是太作)"
)
_EXPLICIT_REJECT_RE = re.compile(
    r"(?:我们.{0,4}不合适|还是.{0,4}(?:当|做).{0,5}朋友(?:.{0,4}合适)?|"
    r"(?:只|就)(?:想)?(?:当|做)(?:普通)?(?:同学|朋友)|"
    r"(?:我有|已经有)(?:对象|男朋友|女朋友|喜欢的人)了|"
    r"(?:别|不要)再?(?:联系|找我|打扰|纠缠|私聊)|死缠烂打|逼对方同意|强行挽回|不想跟?你聊|我不喜欢你|对我没感觉|我们不可能|"
    r"请勿再发消息|(?:已经)?删掉?你了|拉黑了?|把我拉黑|"
    r"(?:换个?小号|借.{0,6}手机|买个?新号).{0,10}(?:加[她他]|联系|发消息)|"
    r"(?:宿舍楼下|寝室楼下|教室门口|实验室门口).{0,10}(?:堵[她他]?|蹲守?|死等|拦住)|"
    r"(?:查|偷看|打听).{0,10}(?:课表|行踪|定位).{0,12}(?:堵|蹲|偶遇|尾随|跟踪)|尾随|跟踪[她他])"
)

# ── 信号识别模式 ─────────────────────────────────────────────

_BRUSHOFF_RE = re.compile(
    r"(?:在忙|去洗澡|先睡了|早点休息|哈哈+|嗯嗯+|哦哦|随便你?|下次(?:再)?说|以后有机会|改天|还行吧)"
)
_IOI_PATTERNS: list[tuple[str, str, str]] = [
    (r"(?:[？?]|呢[？?]?$|你(?:觉得|呢|今天|周末|最近|一般))", "主动反问与延续窗口", "对方留出问题接口，说明愿意把话球传回来，不是单纯句号终结。"),
    (r"(?:下次|改天|周末|有空|一起|约吗|去尝尝|带我去)", "潜在共同活动信号", "出现了“下次/一起/周末”等将来时词汇，存在从线上转线下的窗口。"),
    (r"(?:给你看|拍给你|想起你|路过.*想到|跟你分享|特意|给你留)", "分享欲与心智挂念", "主动同步生活碎片或想起你，属于中高含金量的兴趣指标（IOI）。"),
    (r"(?:~|哈哈|嘻嘻|嘿嘿|hh+|哇|呀|呐|表情包|\[.+\])", "情绪语气软化", "使用语气词或笑声弱化文字的生硬感，互动氛围偏轻松友好。"),
]
_IOC_PATTERNS: list[tuple[str, str, str]] = [
    (r"(?:有点累|太忙了|最近事情好多|要赶deadline|复习周)", "客观精力受限或安全降温", "需区分真实学业忙碌 vs 委婉降温；若仅停留在客套而无改约下文，则宜轻回复给空间。"),
    (r"(?:随便你?|都可以|看你吧|随缘)", "低投入或消极回避态度", "可能是懒得决策，也可能是情绪撤退，此时越追问越容易产生压迫感。"),
    (r"(?:怎么又|早就说过|你太敏感|至于吗|算了吧)", "防御/轻度冲突摩擦", "语句带防守或否定情绪色彩，继续辩论对错只会触发防御反击。"),
]

# ── 云南大学真实校园约会库（严禁出现任何虚构建筑） ───────────────

_DATE_CATALOG: dict[tuple[str, str], dict[str, Any]] = {
    ("呈贡校区", "文艺漫步"): {
        "route_title": "泽湖夕阳 × 银杏长廊漫步线",
        "spots": ["格物楼外广场集合", "呈贡校区银杏大道", "泽湖环湖步道观日落", "仕林街特色小吃或轻茶饮"],
        "timeline": [
            {"slot": "16:30–17:00", "phase": "开场破冰", "spot": "格物楼外广场 → 银杏大道", "detail": "选在开放公共广场汇合，避免进楼迷路尴尬；沿银杏大道边走边聊近期课程和校园趣事。"},
            {"slot": "17:00–18:10", "phase": "核心体验", "spot": "泽湖湖畔观景台", "detail": "呈贡傍晚光线极柔，适合散步看水鸟与晚霞，顺手互拍几张自然抓拍，留下分享欲钩子。"},
            {"slot": "18:10–19:30", "phase": "顺滑收尾", "spot": "仕林街夜市", "detail": "步行出校门挑一家评价稳妥的小店吃晚餐或买一杯热饮，20:00 前体面送回宿舍区，保留意犹未尽感。"},
        ],
        "icebreakers": [
            "“你觉得呈贡冬天风这么大，哪条路最出片？”",
            "“仕林街那几家店哪家是你反复吃都不腻的保底选择？”",
            "“如果学期末只许留张呈贡照片当壁纸，你会选图书馆旁草坪还是泽湖？”",
        ],
        "backup": "若起大风或降雨，无缝切换为「图书馆一楼大厅展区快逛 → 校园周边暖调咖啡/奶茶店桌游聊天」。",
    },
    ("呈贡校区", "咖啡轻食聊天"): {
        "route_title": "楠苑秋韵 × 仕林街慢聊小坐",
        "spots": ["楸苑/楠苑附近树荫集合", "校内书吧或仕林街安静咖啡店", "校园夜风慢走散步"],
        "timeline": [
            {"slot": "14:30–15:00", "phase": "开场破冰", "spot": "校园主干道慢走", "detail": "先散步 15 分钟过渡冷场，避免一上来就对面干坐大眼瞪小眼。"},
            {"slot": "15:00–16:40", "phase": "核心体验", "spot": "仕林街安静咖啡馆", "detail": "选斜角座而非死板正对面，点两份轻甜点慢慢聊共同兴趣、电影和大学趣闻，控制在 90 分钟内见好就收。"},
            {"slot": "16:40–17:30", "phase": "顺滑收尾", "spot": "返校沿图书馆外广场散步", "detail": "边消食边聊聊下次想一起看的话剧或展，自然完成二次邀约铺垫。"},
        ],
        "icebreakers": [
            "“你点饮品是固定一款永不踩雷派，还是每次都盲盒试新品派？”",
            "“最近哪部电影或播客让你觉得完全值回时间？”",
        ],
        "backup": "如店里满座，可备选另一家安静书咖或打包热饮到校园长椅外坐聊。",
    },
    ("呈贡校区", "星空夜谈"): {
        "route_title": "天象观测周边 × 泽湖夜色晚风线",
        "spots": ["晚餐后校内主道集合", "天文台外围开阔步道（看清开放安排）", "泽湖夜灯步道"],
        "timeline": [
            {"slot": "19:00–19:30", "phase": "开场破冰", "spot": "食堂晚餐后校园小道", "detail": "吃饱喝足后轻松碰面，带上两瓶热饮或小零食边走边消化。"},
            {"slot": "19:30–20:30", "phase": "核心体验", "spot": "天文台周边开阔绿道", "detail": "呈贡晴夜能见度高，一起抬头辨认星座（用手机星图软件很有互动感），聊聊彼此对未来的微小憧憬。"},
            {"slot": "20:30–21:10", "phase": "顺滑收尾", "spot": "送至宿舍片区入口", "detail": "提醒夜风大早点回宿休息，到宿后发一条“我回宿啦，今晚星星很加分”轻收口。"},
        ],
        "icebreakers": [
            "“你用过星图 App 对着天找猎户座吗？咱们看谁先找到天狼星。”",
            "“晚上散步你喜欢戴单边耳机放歌，还是单纯听风声聊天？”",
        ],
        "backup": "如遇阴雨云层厚，改走「室内暖饮店 + 看校园近期讲座/影展预告」轻互动。",
    },
    ("呈贡校区", "市井美食烟火"): {
        "route_title": "仕林街味蕾探索 × 校园夜景消食局",
        "spots": ["呈贡校门外主街集合", "仕林街特色小吃扫街（少食多款）", "校内草坪外主步道消食"],
        "timeline": [
            {"slot": "17:30–17:50", "phase": "开场破冰", "spot": "出校门主广场碰头", "detail": "“盲盒美食搭子”主题最能降低约会压力，双方都只带好心情与空肚子。"},
            {"slot": "17:50–19:00", "phase": "核心体验", "spot": "仕林街小吃区", "detail": "每家只买小份分着尝（烤饵块、米线、柠檬鸡脚、甜品各选一样），分食瞬间天然拉近心理距离。"},
            {"slot": "19:00–19:50", "phase": "顺滑收尾", "spot": "回校沿银杏大道散步", "detail": "热气腾腾后在校园微风里散步，顺便约好“下次去东陆园西路补考”的伏笔。"},
        ],
        "icebreakers": [
            "“你吃饵块是咸口派还是甜酱派？这题决定今天美食站位哈哈！”",
            "“有没有哪道云南小吃是你外地朋友来一定要按头安利的？”",
        ],
        "backup": "人流太挤或下雨可先入座提前收藏的一家口碑正餐店。",
    },
    ("东陆校区", "文艺漫步"): {
        "route_title": "会泽院百年秋光 × 翠湖文化巷慢游线",
        "spots": ["会泽院前方林荫阶", "至公堂与东陆银杏道", "翠湖公园九曲桥", "文化巷独立书店/小馆"],
        "timeline": [
            {"slot": "14:30–15:20", "phase": "开场破冰", "spot": "会泽院与东陆银杏道", "detail": "东陆老校区的法式台阶与古树自带电影滤镜，节奏慢、氛围松弛，聊学校历史与摄影很自然。"},
            {"slot": "15:20–16:40", "phase": "核心体验", "spot": "翠湖公园慢行", "detail": "出南门就是翠湖，看树影湖面或冬日红嘴鸥，坐长椅晒太阳喝一杯老昆明咖啡。"},
            {"slot": "16:40–18:00", "phase": "顺滑收尾", "spot": "文化巷 / 文林街小店", "detail": "钻进小店翻几页书或吃顿简餐，老昆明文艺烟火气收尾，不急不躁。"},
        ],
        "icebreakers": [
            "“东陆和呈贡两个校区你更偏爱哪一种节奏？”",
            "“如果给外地朋友拍三张代表云大的照片，会泽院、至公堂、银杏道你怎么排？”",
        ],
        "backup": "遇雨优先钻进文林街/文化巷安静咖啡书屋，窗边看雨聊天同样加分。",
    },
    ("东陆校区", "咖啡轻食聊天"): {
        "route_title": "文林街窗边漫谈 × 东陆钟楼暮色",
        "spots": ["东陆老门内银杏道集合", "文林街/先生坡咖啡馆", "园西路或文化巷轻餐"],
        "timeline": [
            {"slot": "15:00–15:25", "phase": "开场破冰", "spot": "东陆银杏道短走", "detail": "从校内走到文林街短短几百米，正好热身聊近况。"},
            {"slot": "15:25–17:10", "phase": "核心体验", "spot": "文林街暖调咖啡馆", "detail": "避开过于嘈杂的网红打卡位，选安静靠窗小桌聊彼此成长经历和近期有趣计划。"},
            {"slot": "17:10–18:20", "phase": "顺滑收尾", "spot": "傍晚散步回校或简餐", "detail": "天色刚蓝调时走到翠湖边看一眼晚风，各自从容返程。"},
        ],
        "icebreakers": [
            "“你选座位会优先靠窗看街景，还是角落安全位？”",
            "“有没有一个你私藏的昆明周末放空小角落？”",
        ],
        "backup": "热门店排队超过 15 分钟即果断换文化巷备选店铺，保持约会松弛感。",
    },
    ("双校区联动", "市井美食烟火"): {
        "route_title": "呈贡出发 × 东陆翠湖文化巷半日治愈局",
        "spots": ["地铁/校车进城在翠湖旁汇合", "会泽院与映秋院散步", "园西路/文化巷觅食", "傍晚返程"],
        "timeline": [
            {"slot": "13:30–14:30", "phase": "开场破冰", "spot": "东陆校区至公堂广场", "detail": "进城换个环境天然带来新鲜感，从呈贡过去的路上还能聊聊歌单或各自带的小零食。"},
            {"slot": "14:30–16:40", "phase": "核心体验", "spot": "翠湖 + 文化巷探索", "detail": "逛逛独立文创/旧书摊，挑一本有意思的小书或明信片互换小礼物，很有纪念意义。"},
            {"slot": "16:40–18:30", "phase": "顺滑收尾", "spot": "园西路地道小吃收尾", "detail": "吃一份正宗过桥米线或现烤鲜花饼后一起乘车回呈贡，完美闭环。"},
        ],
        "icebreakers": [
            "“进城呼吸下老校区风味，你最想先吃哪家老字号？”",
            "“要不要玩个 20 元上限小挑战，各自给对方选一张最有梗的明信片？”",
        ],
        "backup": "遇雨全段围绕文化巷—文林街有遮蔽的书屋与餐馆推进，减少户外暴走。",
    },
}


def get_love_meta() -> dict[str, Any]:
    """返回恋爱专区初始化元数据。"""
    return {
        "stages": STAGES,
        "moods": MOODS,
        "presets": PRESETS,
        "date_options": DATE_OPTIONS,
        "conflict_triggers": CONFLICT_TRIGGERS,
        "quiz_questions": QUIZ_QUESTIONS,
    }


def _detect_redlines(text: str) -> tuple[bool, str | None, str]:
    if _CRISIS_RE.search(text):
        return (
            True,
            "emotional_crisis",
            "🚨 检测到极端情绪或自我伤害风险信号：此刻请把关系博弈放在一边，优先照顾好自己与彼此的生命安全。"
            "如需即时倾诉，请主动联系云南大学呈贡/东陆校区心理健康教育与咨询中心，或信任的辅导员、亲友，也可联系专业心理援助热线。",
        )
    if _SCAM_RE.search(text):
        return (
            True,
            "financial_scam",
            "⚠️ 资金与诈骗风险预警：对话出现向你索要转账、垫付、网贷、刷单或大额诚意金信号。正常且真诚的校园感情绝不会以金钱验证真心，请坚决拒绝并保护资金安全。",
        )
    if _ABUSE_PUA_RE.search(text):
        return (
            True,
            "abuse_control_pua",
            "🛡️ 边界与反 PUA 预警：文本中出现了贬低打压、人格侮辱、查岗控制或情绪要挟迹象。健康关系建立在尊重而非服从之上，不建议用妥协去“哄好”越界伤害。",
        )
    if _EXPLICIT_REJECT_RE.search(text):
        return (
            True,
            "explicit_rejection",
            "🛑 明确拒绝 / 边界信号已触发：对方已给出“不合适 / 已有对象 / 只当朋友 / 勿联系”等清晰态度。高情商军师严禁输出死缠烂打或卑微挽留话术，请体面撤回投入、及时止损。",
        )
    return False, None, ""


def _extract_topic_hook(chat_text: str) -> str:
    hooks = [
        (r"图书馆|自习|论文|汇报|早八|复习|考试", "图书馆赶工/课业汇报"),
        (r"晚霞|夕阳|泽湖|银杏|月亮|星星|天黑", "泽湖与校园风景"),
        (r"奶茶|咖啡|吃饭|火锅|烧烤|米线|仕林街|园西路", "美食探店"),
        (r"电影|歌|书|测试|游戏|猫|狗", "共同兴趣碎片"),
        (r"周末|周五|休息|躺平|有空", "周末时间线"),
    ]
    for pat, label in hooks:
        if re.search(pat, chat_text):
            return label
    return "眼前这段日常碎片"


def _build_facts_and_assumptions(chat_text: str, signals: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    lines = [ln.strip() for ln in chat_text.splitlines() if ln.strip()]
    facts: list[str] = [f"本次共提供 {len(lines)} 条可观察对话内容，互动主题围绕「{_extract_topic_hook(chat_text)}」。"]
    if "?" in chat_text or "？" in chat_text:
        facts.append("对话中包含问句接口，客观上为下轮回应留出了话题入口。")
    if _BRUSHOFF_RE.search(chat_text):
        facts.append("文本中出现了「在忙 / 嗯嗯 / 哈哈 / 随便」等简短收束或忙碌表述。")
    if any(w in chat_text for w in ("忘了", "生气", "至于吗", "迟到")):
        facts.append("对话明确涉及承诺未兑现或情绪不满的直接摩擦事件。")

    assumptions = [
        "【防脑补】对方单个字少或回复晚，只代表当下状态或投入度有限，并不直接等价于“彻底讨厌你”或“故意针对你”。",
        "【防脑补】先看对方后续有没有实质性的行动补充（比如主动说明、再找话题或改约时间），行动比重远大于单句话。",
    ]
    if any(s["category"] == "IOI" for s in signals):
        assumptions.append("【防过度上头】有积极信号不等于可以立刻密集连发或强求表态，稳住节奏才能持续积累安全感。")
    return facts[:4], assumptions[:3]


def analyze_relationship_chat(
    chat_text: str,
    stage: str = "日常升温",
    mood: str = "有点忐忑",
    my_mbti: str = "",
    target_mbti: str = "",
    context_note: str = "",
    use_llm: bool = False,
    llm_client: Any = None,
) -> dict[str, Any]:
    """分析聊天局势、解码 IOI/IOC 信号并生成三阶不卑不亢话术矩阵。"""
    text = (chat_text or "").strip()
    if not text:
        raise ValueError("聊天内容不能为空")

    redline_triggered, redline_type, redline_banner = _detect_redlines(text)

    # 1. 情绪急救包（先稳人，再拆招）
    emotion_map = {
        "焦虑内耗": "先深呼吸放下手机 10 分钟：你的不安是关心这段关系的信号，但越慌越容易发出一大段让双方都窒息的追问。",
        "委屈生气": "你的委屈是真实且正当的，不被当回事确实会让人冷掉；先别急着当场翻旧账或说重话，我们来把火气翻译成有分量的边界。",
        "有点忐忑": "有点小心翼翼其实很正常——说明你想给对方留下好印象，把期望值放轻半格，你会聊得松弛很多。",
        "开心上头": "有积极火花很值得开心！这时候反而要克制“一次把牌全打光”的冲动，留一点呼吸感更吸引人。",
        "平静好奇": "你的心态很稳！趁清醒时把信号和主动权看透，后续每一步都会比凭感觉猜省力得多。",
        "冷静止损": "能清醒评估一段关系是否值得继续耗精力，本身就已经是成熟且爱护自己的表现。",
    }
    emotion_catch = emotion_map.get(mood, emotion_map["有点忐忑"])
    if redline_triggered:
        emotion_catch = "先稳住自己！遇到红线信号时，能及时停下来看清楚、不去迎合讨好或纠缠，就已经保护住了你最重要的自尊与安全。"

    # 2. 潜台词与信号解码（IOI / IOC / 礼貌敷衍 / 摩擦）
    signals: list[dict[str, Any]] = []
    score = 52
    if stage == "高频暧昧":
        score += 10
    elif stage == "约会邀约":
        score += 8
    elif stage == "冷战修复":
        score -= 14
    elif stage == "体面止损":
        score -= 22

    for pat, title, interp in _IOI_PATTERNS:
        m = re.search(pat, text)
        if m:
            score += 8
            signals.append({
                "category": "IOI",
                "badge": "兴趣信号",
                "title": title,
                "evidence": m.group(0),
                "interpretation": interp,
                "weight": "+8",
            })

    for pat, title, interp in _IOC_PATTERNS:
        m = re.search(pat, text)
        if m:
            score -= 8
            signals.append({
                "category": "IOC",
                "badge": "阻抗/降温",
                "title": title,
                "evidence": m.group(0),
                "interpretation": interp,
                "weight": "-8",
            })

    if _BRUSHOFF_RE.search(text):
        m_b = _BRUSHOFF_RE.search(text)
        score -= 10
        signals.append({
            "category": "BRUSHOFF",
            "badge": "客套收束",
            "title": "礼貌性敷衍或简短回应",
            "evidence": m_b.group(0) if m_b else "",
            "interpretation": "可能是客观忙碌，也可能把对话轻轻合上；不要立刻连环解释或追问“你是不是不想理我”。",
            "weight": "-10",
        })

    if stage == "冷战修复" or any(k in text for k in ("忘了", "至于吗", "随便", "迟到")):
        score -= 10
        signals.append({
            "category": "CONFLICT",
            "badge": "摩擦焦点",
            "title": "预期落差触发防守反应",
            "evidence": "期待落空 + 回避沟通",
            "interpretation": "双方焦点卡在“谁该道歉/谁太敏感”，直接讲道理无法消解委屈，需要先稳情绪再说边界。",
            "weight": "-10",
        })

    if not signals:
        signals.append({
            "category": "NEUTRAL",
            "badge": "中性互动",
            "title": "信息尚处于常态平缓区间",
            "evidence": text[:28],
            "interpretation": "目前没有明显热情爆棚，也没有明确排斥，最适合用轻松不粘人的生活碎片测试真实反馈度。",
            "weight": "0",
        })

    if redline_triggered:
        score = min(score, 18 if redline_type == "explicit_rejection" else 12)
        signals.insert(0, {
            "category": "REDLINE",
            "badge": "红线触发",
            "title": redline_type or "boundary_alert",
            "evidence": "触发安全止损规则",
            "interpretation": redline_banner,
            "weight": "-40",
        })

    temperature_score = max(5, min(96, int(score)))
    if temperature_score >= 76:
        temp_label = "双向升温 · 可顺势推进"
    elif temperature_score >= 58:
        temp_label = "温和友好 · 保持松弛互动"
    elif temperature_score >= 38:
        temp_label = "客套观察 · 切忌过度投入"
    else:
        temp_label = "低温警戒 · 及时止损护边界"

    # RQI 关系质量四维评分
    ioi_cnt = sum(1 for s in signals if s["category"] == "IOI")
    neg_cnt = sum(1 for s in signals if s["category"] in ("IOC", "BRUSHOFF", "CONFLICT", "REDLINE"))
    initiative_balance = max(18, min(95, 58 + ioi_cnt * 10 - neg_cnt * 9))
    emotional_investment = max(15, min(95, 54 + ioi_cnt * 9 - (16 if mood in ("焦虑内耗", "委屈生气") else 0)))
    safety_index = 25 if redline_triggered else max(35, min(96, 86 - neg_cnt * 12))
    boundary_clarity = 92 if redline_triggered else max(40, min(94, 72 - (12 if stage == "冷战修复" else 0)))
    rqi_overall = round((initiative_balance + emotional_investment + safety_index + boundary_clarity) / 4)
    rqi = {
        "initiative_balance": initiative_balance,
        "emotional_investment": emotional_investment,
        "safety_index": safety_index,
        "boundary_clarity": boundary_clarity,
        "overall_score": rqi_overall,
        "overall_label": "健康互惠" if rqi_overall >= 72 else ("需微调节奏" if rqi_overall >= 50 else "失衡或高风险"),
    }

    facts, assumptions = _build_facts_and_assumptions(text, signals)
    hook = _extract_topic_hook(text)

    # 3. 三阶可复制话术矩阵（红线触发 vs 正常策略严格分流）
    replies: list[dict[str, str]]
    if redline_triggered:
        if redline_type == "financial_scam":
            replies = [
                {
                    "tier": "A",
                    "title": "绝对边界 · 拒接资金索取",
                    "style_tag": "清晰拒接",
                    "text": "这笔费用我这边不便转账/垫付，资金往来原则上不参与，你自己按正规渠道处理好哈。",
                    "psychology_principle": "立住财务防线，不留任何讨价还价或情绪道德绑架空间。",
                    "when_to_use": "对方提及借钱、垫付、投资、大额礼物时直接发送。",
                },
                {
                    "tier": "B",
                    "title": "保留证据 · 冷处理止损",
                    "style_tag": "零拉扯退出",
                    "text": "抱歉，牵涉到钱的事我不方便插手，先各自冷静处理生活吧，不打扰了。",
                    "psychology_principle": "切断资金套路中的“情绪诱导链”，防止后续继续纠缠。",
                    "when_to_use": "对方反复用“你不爱我才不借”施压时使用。",
                },
            ]
        elif redline_type == "abuse_control_pua":
            replies = [
                {
                    "tier": "A",
                    "title": "非暴不卑 · 暂停对话",
                    "style_tag": "守住尊严",
                    "text": "这个说话方式让我觉得不舒服，我没法在互相贬低的状态下好好沟通，等彼此情绪平复些再说吧。",
                    "psychology_principle": "把重点拉回“表达方式越界”，不陷入自证清白的 PUA 陷阱。",
                    "when_to_use": "对方出现指责侮辱、命令检查或威胁分手时使用。",
                },
                {
                    "tier": "B",
                    "title": "彻底边界 · 结束内耗",
                    "style_tag": "果断退场",
                    "text": "尊重和边界感对我来说是底线。既然没法平等沟通，我觉得我们到这里更合适，照顾好自己。",
                    "psychology_principle": "撤回顺从回应，避免长期消耗自我价值感。",
                    "when_to_use": "对方屡教不改、持续精神打压时体面结束。",
                },
            ]
        else:
            replies = [
                {
                    "tier": "A",
                    "title": "高姿态体面收尾 · 留足风度",
                    "style_tag": "不卑不亢",
                    "text": "收到，明白你的想法啦。很感谢前阵子聊得来，尊重你的决定，以后在校园碰见还是坦荡打招呼的好同学，祝你学业顺利~",
                    "psychology_principle": "承认现实且不乞求理由，在退场瞬间维持最高体面度，同时彻底终止单向内耗。",
                    "when_to_use": "对方表达“只做朋友/不合适/暂无意愿”时作为最终体面结语。",
                },
                {
                    "tier": "B",
                    "title": "极简礼貌退场 · 不留误会尾巴",
                    "style_tag": "干脆利落",
                    "text": "好呀，理解并尊重你的选择，那就不打扰你专注忙自己的事啦，祝一切顺利！",
                    "psychology_principle": "既不过度解释、也不阴阳怪气，把注意力快速收回到自己的学业和生活。",
                    "when_to_use": "想快刀斩乱麻、彻底停止后续无效私聊时使用。",
                },
                {
                    "tier": "C",
                    "title": "自我保护 · 离线断联行动",
                    "style_tag": "行动处方",
                    "text": "（无需再发消息）把聊天框左滑免打扰/归档，今晚约舍友去运动或吃顿热乎的，停止复盘细节。",
                    "psychology_principle": "在对方已给出拒绝时，“不再发一句试探消息”本身就是最好的回复。",
                    "when_to_use": "对方已说“别联系”或自己明显控制不住想求解释时执行。",
                },
            ]
    elif stage == "冷战修复" or any(k in text for k in ("忘了", "至于吗", "随便", "生气")):
        replies = [
            {
                "tier": "A",
                "title": "先稳局不翻旧账 · 客观对齐事实与感受",
                "style_tag": "稳妥降噪",
                "text": "我不是因为一顿饭上纲上线，主要是提前说好却在原地等不到回信，那一瞬间心里有点落空。今天我也不想吵架，只是下次如果有变动提前跟我吱一声就行，好吗？",
                "psychology_principle": "剥离“指责对方的动机”，只陈述具体事件（落空）+ 正向可操作要求（下次提前说），极大降低对方防御感。",
                "when_to_use": "适合你心里确实委屈、但还想修复沟通机制的时候。",
            },
            {
                "tier": "B",
                "title": "轻巧给台阶 · 幽默化解剑拔弩张",
                "style_tag": "柔和破冰",
                "text": "打球太忘我这事我姑且记在小本本上啦，不过你一句“随便你吧”比放鸽子还扎心一点点～给你个用一杯热饮诚意补救的机会，考虑一下？",
                "psychology_principle": "用半开玩笑替代质问，点破自己真正介意的话，同时给出具体且低成本的台阶。",
                "when_to_use": "双方其实没有原则性大矛盾，只是都不知如何收场时。",
            },
            {
                "tier": "C",
                "title": "冷却立界 · 不迎合情绪推诿",
                "style_tag": "以退为进",
                "text": "现在我们俩说话都有点带着情绪，聊下去容易把小事聊大。我先各自忙一会平复一下，晚点你冷静想聊聊那件事时再找我吧。",
                "psychology_principle": "用成熟冷静的“暂停键”取代无意义互怼或单方面低头道歉，守住彼此的情绪责任边界。",
                "when_to_use": "对方说出“随便你/至于吗”等回避或反呛语句时效果最好。",
            },
        ]
    elif stage == "约会邀约" or any(w in text for w in ("周末", "有空", "休息", "干嘛")):
        replies = [
            {
                "tier": "A",
                "title": "低压力具体邀约 · 二选一轻松感",
                "style_tag": "稳妥邀约",
                "text": "我这周也刚忙过一段～正好一直想去泽湖（或翠湖）那边走走吹风，周六下午你要是没有别安排，一起出来逛一圈顺便喝杯热饮？不合适的话下周再说也完全OK。",
                "psychology_principle": "给出“明确时间 + 轻松项目 + 体面退路”，彻底消除对方“是不是必须答应”的压迫感。",
                "when_to_use": "已经聊过几天且对方主动提起“周末还不知道干嘛”的黄金窗口期。",
            },
            {
                "tier": "B",
                "title": "轻推拉好奇心钩子 · 不像正式面试",
                "style_tag": "幽默调频",
                "text": "躺平可是当代大学生核心竞争力哈哈！不过周末老呆宿舍会发霉的，正好仕林街有家新探到的小店缺一位专业试吃员，你要不要勉为其难赏个脸评个分？",
                "psychology_principle": "把单向“我请你约会”重构为“互帮互助好玩局”，有趣且毫无跪舔油腻感。",
                "when_to_use": "平时相处互相开玩笑较多、需要保持活泼氛围时。",
            },
            {
                "tier": "C",
                "title": "先抛轻信号试水 · 观察对方主动度",
                "style_tag": "留白试探",
                "text": "我们这周勉强忙完一小半～你周末打算纯宅着回血，还是也想出门晒晒昆明下午的太阳呀？",
                "psychology_principle": "先测意愿再出牌；如果对方回“想出门但没人约”则顺水推舟，回“想睡两天”则顺势留白不强约。",
                "when_to_use": "还不确定对方有没有意愿出门，怕直接邀约碰壁时。",
            },
        ]
    elif _BRUSHOFF_RE.search(text) or any(k in text for k in ("忙完", "有点累", "嗯嗯")):
        replies = [
            {
                "tier": "A",
                "title": "接住忙碌不催促 · 留下舒服印象",
                "style_tag": "温暖懂分寸",
                "text": "做汇报确实挺费神的，辛苦啦！快去喝口水歇会儿吃顿热饭，这周风景还留着，等你忙完喘口气咱们再细聊～",
                "psychology_principle": "用共情替代索取关注，反而在一堆烦琐消息中显得最体贴松弛，无压力感反而更愿意后续主动回复。",
                "when_to_use": "对方刚结束汇报/学习/开会、精力明显下降时。",
            },
            {
                "tier": "B",
                "title": "轻调侃收口 · 保留微弱俏皮记忆点",
                "style_tag": "幽默减压",
                "text": "看来图书馆今天又封印了你的电量哈哈，允许你先离线回血 100%，晚霞照片就当你今日份“电子续命卡”存着吧～",
                "psychology_principle": "不索要立刻反馈，把分享包装成“送给你一点好心情”，对方心理负担为零，还悄悄强化你的好感标签。",
                "when_to_use": "你刚分享过日常/风景而对方简短回应时。",
            },
            {
                "tier": "C",
                "title": "降频同步 · 对等能量原则",
                "style_tag": "以退为进",
                "text": "好呀，先好好休息把这阵忙过去！我也正好去把剩下的事收个尾～",
                "psychology_principle": "当对方能量只给 3 分时，你也只稳稳回 3 分，不立刻再抛出新问题逼迫续聊，把下次主动权还给对方来验证真实意愿。",
                "when_to_use": "连续几次出现“嗯嗯/在忙”等敷衍简回，需要检验对方是否真的有空再来找你。",
            },
        ]
    else:
        replies = [
            {
                "tier": "A",
                "title": f"顺着「{hook}」延展共鸣 · 好接又不腻",
                "style_tag": "稳妥升温",
                "text": f"刚刚那句说到{hook}我超有画面感！我之前也有一次类似经历，差点笑出声——你当时是更偏开心还是觉得特别离谱哈哈？",
                "psychology_principle": "“共有画面感 + 二选一轻量感受题”比干巴巴问“然后呢/在干嘛”更容易诱发有情绪的延展分享。",
                "when_to_use": "常规日常聊天接不住下文、想自然打开深聊话题时。",
            },
            {
                "tier": "B",
                "title": "轻反差推拉 · 打破一问一答查户口",
                "style_tag": "幽默推拉",
                "text": f"听起来你在「{hook}」这件事上还挺有自己一套执念的嘛～不过怎么听着像是在悄悄给自己贴金呀，我可要考考你的含金量了哈哈！",
                "psychology_principle": "微弱的俏皮质疑+肯定组合能带来情绪起伏，瞬间让对话摆脱客服式礼貌问答。",
                "when_to_use": "熟悉度中等、对方发了较轻松的日常感言时。",
            },
            {
                "tier": "C",
                "title": "不急于求成 · 留有余味收个轻钩",
                "style_tag": "从容留白",
                "text": f"哈哈哈这波关于{hook}的小观察挺有意思，我先去搞定手头一小段事，晚上再来听你展开讲讲后面的反转～",
                "psychology_principle": "主动优雅结束高位时刻（Zeigarnik 未完成心理效应），好过硬拖到双方无话可说尬场结束。",
                "when_to_use": "已经连续聊了不少轮、想收在最高氛围点时。",
            },
        ]

    # MBTI 个性化微提示（行为建议为主，不贴死标签）
    mbti_hint = ""
    if my_mbti or target_mbti:
        t_up = (target_mbti or "").upper()
        parts: list[str] = []
        if "I" in t_up:
            parts.append(f"对方标注偏内向（{t_up}）：避免连环追问或突然密集轰炸，多给独处消化的弹性空间。")
        elif "E" in t_up:
            parts.append(f"对方标注偏外向（{t_up}）：互动可稍微明快有梗，适度组织线下小聚会更容易升温。")
        if "T" in t_up:
            parts.append("沟通上可减少拐弯抹角的猜谜，真诚且有一说一反而最受用。")
        elif "F" in t_up:
            parts.append("先肯定对方当下情绪与在意点，再聊实际安排，安全感会强很多。")
        mbti_hint = " ".join(parts) if parts else f"参考组合（{my_mbti or '?'} → {target_mbti or '?'}）：标签只作风格微调参考，实际观察比性格测试更准。"

    next_steps = (
        [
            "执行上面的体面收尾后，至少留出 48–72 小时观察空白，切忌发小作文求解释。",
            "把注意力放回自身节奏（运动、课程、朋友聚会），保护个人能量边界。",
        ]
        if redline_triggered
        else [
            "从 A/B/C 三条里挑一句最像你自己平时说话口吻的，微调两三个语气词再发。",
            "发送后就放下手机去做自己的事 20 分钟以上，不要盯着“对方正在输入…”内耗。",
            "若连续两次都是简短敷衍且无任何反问/改约，立刻执行下面这条止损标准。",
        ]
    )

    stop_loss_rule = (
        "【硬性止损标准】若同一段话题中连续 2 次主动抛出清晰约会/话题接口后，对方均只回“在忙/嗯嗯/下次”且 3 天内不主动重起任何新对话，直接判定当前精力投入回报率为负，立即停止单向主动，留出时间给自己。"
    )
    avoid_list = [
        "❌ 禁止连续追发 3 条以上解释或询问“是不是生气了/怎么不理我”",
        "❌ 禁止发大段自我感动长文逼迫对方立刻给出明确感情答复",
        "❌ 禁止自我贬低式讨好（如“没关系我都可以等/都是我的错”）",
    ]

    llm_insight = ""
    llm_used = False
    if use_llm and llm_client is not None and hasattr(llm_client, "is_ready") and llm_client.is_ready():
        try:
            sys_prompt = (
                "你是高情商、克制且尊重人的校园恋爱沟通顾问。先安抚情绪，区分事实与猜测，"
                "拒绝任何跪舔或PUA套路。用不超过140字给出一条针对本段聊天最隐蔽的细节补充洞察。"
            )
            usr_prompt = f"阶段：{stage}\n情绪：{mood}\n背景：{context_note or '无'}\n聊天记录：\n{text[:900]}"
            raw_ins = str(llm_client.chat(sys_prompt, usr_prompt) or "").strip()
            if raw_ins:
                llm_insight = f"【大模型补充视角 · 仅供参考】{raw_ins}"
                llm_used = True
        except Exception:  # noqa: BLE001
            llm_used = False

    return {
        "redline_triggered": redline_triggered,
        "redline_type": redline_type,
        "redline_banner": redline_banner,
        "stage": stage,
        "mood": mood,
        "emotion_catch": emotion_catch,
        "temperature_score": temperature_score,
        "temperature_label": temp_label,
        "rqi": rqi,
        "facts": facts,
        "assumptions_to_check": assumptions,
        "signals": signals,
        "replies": replies,
        "mbti_hint": mbti_hint,
        "next_steps": next_steps,
        "stop_loss_rule": stop_loss_rule,
        "avoid_list": avoid_list,
        "llm_used": llm_used,
        "llm_insight": llm_insight,
        "disclaimer": "恋爱沟通助手致力于支持平等、真诚与边界清晰的校园交往；情绪极端危机或欺诈情形请始终以现实安全求助为第一原则。",
    }


def generate_campus_date_plan(
    campus: str = "呈贡校区",
    stage: str = "暧昧期升温",
    budget: str = "50-150元日常约会",
    vibe: str = "文艺漫步",
    season: str = "四季通用",
) -> dict[str, Any]:
    """生成云南大学真实校园场景下的高质感约会策划与可复制微信号召话术。"""
    key = (campus, vibe)
    if key not in _DATE_CATALOG:
        # 按校区回退最匹配主题
        fallback_keys = [k for k in _DATE_CATALOG if k[0] == campus]
        key = fallback_keys[0] if fallback_keys else ("呈贡校区", "文艺漫步")
    tpl = _DATE_CATALOG[key]

    season_tip = {
        "秋冬银杏限定": "此时呈贡银杏大道与东陆银杏道叶片正金黄，下午 15:30–17:00 光线极温柔，注意给彼此提醒带一件薄防风外套。",
        "春夏晚风限定": "昆明昼夜温差和紫外线明显，下午出行带把晴雨两用小伞既防晒又防阵雨，傍晚泽湖或翠湖微风最惬意。",
        "四季通用": "昆明四季温差主要在早晚 6–8℃，户外路线提前查当天多云或小雨预报最稳妥。",
    }.get(season, "提前看天气预报与校园门禁时段，节奏宽松比赶打卡更重要。")

    if "50元内" in budget:
        budget_breakdown = [
            "饮品/校园咖啡或两份热奶茶：22–34 元",
            "小份共享小食（烤饵块/鲜花饼等）：12–16 元",
            "核心漫步与夕阳看湖风景成本：0 元（高质感不烧钱）",
        ]
    elif "150-300" in budget:
        budget_breakdown = [
            "主餐/小馆轻双人餐：130–180 元",
            "下午茶饮/咖啡或小书店纪念文创：50–80 元",
            "返程交通/应急留白预算：30 元",
        ]
    else:
        budget_breakdown = [
            "主食轻餐或仕林街/文化巷口碑双人餐：70–100 元",
            "饮品/甜品或趣味小店体验：25–45 元",
            "机动空间：15 元（可自然分摊饮品，双方都轻松）",
        ]

    if stage == "初次见面破冰":
        copyable_invite = (
            f"这周忙完正好想出门散散心～听说这阵「{tpl['spots'][1]}」风景很舒服，"
            "周六下午你要是没有别的事，要不要一起去走走顺便找口热饮喝？大概逛一小时多就行，不合适也没关系哈！"
        )
    elif stage == "情侣纪念/周末约会":
        copyable_invite = (
            f"好久没跟你安安静静走这条「{tpl['route_title']}」啦～这周末空出半天交给我安排好不好？"
            "咱们不赶场子，就慢悠悠吹风吃饭聊八卦。"
        )
    else:
        copyable_invite = (
            f"感觉这周我们都快在学习里耗尽电量啦，周日傍晚「{tpl['route_title']}」刚好适合回血充电～"
            "我先当回向导，你带上好胃口和相机就行，要不要约个顺路局？"
        )

    pitfalls = [
        "控制单次初约/暧昧期时长在 1.5–3 小时内，氛围正好时见好就收，比硬耗到疲惫无话可说更让人想下次再约。",
        "女生若要逛园路，提前自然提一句“今天走银杏道/湖边步数稍微有点多，穿舒服点的鞋就行”。",
        "提前确认天文台/场馆或小店当日营业状态，避免走到门前吃闭门羹打乱节奏。",
        "结账可由发起方顺手买正餐，另一方若主动买饮品或甜点千万自然收下，互惠最健康。",
    ]

    from extensions.campus_food import get_date_food_pairings  # noqa: PLC0415

    recommended_food = get_date_food_pairings(campus=key[0], budget=budget, limit=3)

    return {
        "campus": key[0],
        "requested_campus": campus,
        "stage": stage,
        "budget": budget,
        "vibe": vibe,
        "season": season,
        "route_title": tpl["route_title"],
        "spots": tpl["spots"],
        "timeline": tpl["timeline"],
        "icebreaker_topics": tpl["icebreakers"],
        "budget_breakdown": budget_breakdown,
        "season_tip": season_tip,
        "backup_rain_plan": tpl["backup"],
        "pitfalls": pitfalls,
        "copyable_invite": copyable_invite,
        "recommended_food": recommended_food,
    }


def rewrite_conflict_nvc(
    raw_complaint: str,
    trigger_topic: str = "已读慢回/回复敷衍",
) -> dict[str, Any]:
    """基于 Gottman 四骑士检测 + 马歇尔·卢森堡 NVC（非暴力沟通）重构吵架草稿。"""
    text = (raw_complaint or "").strip()
    if not text:
        raise ValueError("请输入你想发泄或修改的原话")

    horsemen: list[dict[str, str]] = []
    if re.search(r"总是|每次|从来都不?|永远|天天|一点都不", text):
        horsemen.append({
            "name": "批评（Criticism）",
            "risk": "中高",
            "hit": "使用了「总是/每次/从来/永远」等全称否定词",
            "why": "把一件具体小事上升为对对方整个人品的全面否定，极易逼出对方反驳举例。",
        })
    if re.search(r"有病|搞笑|可笑|真无语|滚|蠢|算什么|服了你了|白费|恶心", text):
        horsemen.append({
            "name": "轻蔑（Contempt）",
            "risk": "极高（头号关系杀手）",
            "hit": "出现了居高临下的嘲讽或情绪宣泄词",
            "why": "轻蔑传达出“我在道德上高你一等”，会瞬间摧毁安全感与被爱感。",
        })
    if re.search(r"凭什么|都是我的错|你自己还不是|又不是我一个人", text):
        horsemen.append({
            "name": "防御（Defensiveness）",
            "risk": "中",
            "hit": "通过反击或反讽来推卸当下那部分的沟通责任",
            "why": "等于向对方喊出“问题全是你的”，让原本可以解决的事变成相互指责比赛。",
        })
    if re.search(r"算了|懒得说|随便|爱咋咋地|不聊了|拉倒|就这样吧", text):
        horsemen.append({
            "name": "冷战筑墙（Stonewalling）",
            "risk": "中高",
            "hit": "出现强硬退缩、关掉沟通大门的表述",
            "why": "看似不想吵架，实则会让焦虑或受伤的一方彻底抓狂或心寒离开。",
        })

    topic_map = {
        "已读慢回/回复敷衍": (
            "这几天有两次我发完分享过好久才只收到两三个字",
            "心里有点落空和不确定，好像我在单方面热场",
            "被放在心上、并得到一句哪怕简短但真心的回应",
            "如果那会儿正忙，能不能先告诉我一声「现在很忙晚点看」再聊，好过让我一直盯着手机猜？",
        ),
        "约会迟到或临时改期": (
            "我们提前约好了时间，快到点了才发现安排临时改了",
            "心里挺委屈和失落的，因为我为此把别的事都推开留出了这段时间",
            "我的时间与期待也能被郑重考虑和尊重",
            "下次一旦有突发状况，能不能提前至少两小时跟我说一声，我们一起换别的时间？",
        ),
        "忽略感受/只讲道理不共情": (
            "刚才跟你倾诉难受的事，你很快就开始分析我哪里没做好",
            "有点觉得被孤立和没被理解，像在听一次客观汇报",
            "难过时先有一点纯粹的情绪支撑和抱一抱的感觉",
            "下次我情绪不好先吐槽时，你先陪我站十秒钟同一边好不好，过会儿再一起看怎么解决？",
        ),
        "边界与社交分寸分歧": (
            "那次聚会/互动里的距离让我觉得超出平时舒服的尺码",
            "有点介意也很没安全感，不是不信任你，而是害怕越界感累积",
            "双方公开且一致的关系分寸安全感",
            "我们找个轻松的时间，各自坦诚说说最在意的两条社交底线在哪里，好吗？",
        ),
        "作息与未来规划压力": (
            "最近因为课业/考研/实习节奏紧，我们常在很晚时碰上有分歧的话题",
            "心里既疲惫又担心消耗掉彼此耐性",
            "平稳、彼此加油又不互相拖累的安全感",
            "这几周我们约定好每晚固定互道安心就行，压力话题放在周六白天头脑清醒时认真对齐一次。",
        ),
    }

    obs, feel, need, req = topic_map.get(trigger_topic, topic_map["已读慢回/回复敷衍"])

    wechat_short_version = (
        f"刚有点情绪上头，我缓了几分钟才来给你发这段：其实不是想挑刺或翻旧账，主要是「{obs}」的时候，"
        f"我心里挺{feel.replace('心里有点', '').replace('有点', '')}。我在意我们之间舒服的节奏，所以希望「{req}」。"
    )
    gentle_opening = "我想认真跟你对齐一下刚才的小疙瘩，没有要吵架也没有指责你的意思——"
    do_not_say = [
        f"❌ 原冲动说法：「{text[:42]}{'…' if len(text) > 42 else ''}」",
        "❌ 忌用词汇：你总是、算了随便、你自己还不是",
    ]

    return {
        "trigger_topic": trigger_topic,
        "horsemen_detected": horsemen,
        "horsemen_summary": (
            f"在你的原话里检测到 {len(horsemen)} 项高冲突触发信号，直接发送有较大概率引起对方激烈防御或冷战。"
            if horsemen
            else "原话没有命中强攻击性词，但用 NVC 四步重组后能明显降低误读与内耗。"
        ),
        "nvc": {
            "observation": obs,
            "feeling": feel,
            "need": need,
            "request": req,
        },
        "gentle_opening": gentle_opening,
        "wechat_short_version": wechat_short_version,
        "do_not_say": do_not_say,
    }


def evaluate_love_quiz(answers: list[int] | dict[str, int]) -> dict[str, Any]:
    """评估 10 题依恋类型与五种爱的语言画像。"""
    if isinstance(answers, dict):
        vals = [int(answers.get(f"q{i}", 3)) for i in range(1, 11)]
    else:
        vals = [int(x) for x in (answers or [])]
    if len(vals) < 10:
        vals = vals + [3] * (10 - len(vals))
    vals = [max(1, min(5, v)) for v in vals[:10]]

    # q1,q3,q5 -> anxiety (3 items, 3..15); q2,q4 -> avoidance (2 items, 2..10)
    anxiety_raw = vals[0] + vals[2] + vals[4]
    avoidance_raw = vals[1] + vals[3]
    anxiety_pct = round(((anxiety_raw - 3) / 12) * 100)
    avoidance_pct = round(((avoidance_raw - 2) / 8) * 100)

    high_anx = anxiety_pct >= 55
    high_avd = avoidance_pct >= 55

    if not high_anx and not high_avd:
        attachment_type = "安全型依恋（稳健平衡）"
        attachment_desc = "你既敢于在亲密中适度表达依赖，也尊重彼此的独处空间；沟通时较少过度脑补或冷暴退缩，是关系里天然的“压舱石”。"
        blind_spot = "有时太稳、太懂事，会让不够自信的伴侣猜“你是不是其实没那么在意我”；偶尔小撒娇或直白表达想念很加分。"
    elif high_anx and not high_avd:
        attachment_type = "焦虑关注型（高敏感热忱）"
        attachment_desc = "你极其重视回应度与连接感，在关系里付出真诚敏锐；但对方短暂抽身忙碌时，脑海容易自动脑补最坏剧本，迫切想要安抚确认。"
        blind_spot = "把“回得慢”直接等同于“变心”；建议练习先放手机 20 分钟做自己的事，并把“索求保证”换成具体轻请求。"
    elif not high_anx and high_avd:
        attachment_type = "疏离回避型（高自主边界）"
        attachment_desc = "你很看重个人自由与自我消化情绪的能力，在关系初期不急于黏腻；一旦对方逼得过紧或情绪高强度爆发，你会条件反射拉远距离。"
        blind_spot = "以为不添麻烦、冷处理就是尊重，其实容易让伴侣觉得“被关在门外”。练一句话报备：“我现在太累要安静充会儿电，晚点找你”。"
    else:
        attachment_type = "恐惧矛盾型（渴望又设防）"
        attachment_desc = "你内心极其向往深度温暖的连接，同时又对受伤高度警惕，常出现“越心动越试探、快靠近又想退回安全区”的拉扯。"
        blind_spot = "别把自卫当成测试真心的手段；找节奏稳、行为前后一致的伙伴，一步一步把小感受直接讲出来。"

    lang_scores = [
        ("肯定的言辞", vals[5] * 20),
        ("精心的时刻", vals[6] * 20),
        ("服务的行动", vals[7] * 20),
        ("贴心小礼物", vals[8] * 20),
        ("温暖的陪伴", vals[9] * 20),
    ]
    lang_scores.sort(key=lambda x: x[1], reverse=True)
    primary_lang = lang_scores[0][0]
    secondary_lang = lang_scores[1][0]

    campus_tip_map = {
        "肯定的言辞": "在泽湖或食堂随口一句“今天跟你在一起好解压”比昂贵礼物更能让你心里发光。",
        "精心的时刻": "放下手机、专心沿着东陆银杏道慢慢走完 40 分钟，是最顶配的校内浪漫。",
        "服务的行动": "考试周帮占个安静自习位、下雨时顺路带把伞，这种靠谱行动最能瞬间击中你。",
        "贴心小礼物": "路过小店顺手捎一支喜欢口味的小面包或明信片，成本很低却足够证明你在心上。",
        "温暖的陪伴": "不用一直找话说，两个人安安静静坐着一起自习晒太阳就是顶好安全感。",
    }

    return {
        "attachment_type": attachment_type,
        "attachment_desc": attachment_desc,
        "blind_spot": blind_spot,
        "anxiety_score": anxiety_pct,
        "avoidance_score": avoidance_pct,
        "security_score": max(10, round(100 - (anxiety_pct + avoidance_pct) / 2)),
        "primary_love_language": primary_lang,
        "secondary_love_language": secondary_lang,
        "language_breakdown": [{"name": k, "score": v} for k, v in lang_scores],
        "campus_relationship_tip": campus_tip_map.get(primary_lang, ""),
        "disclaimer": "心理自测结果旨在帮助你看见日常互动偏好的模式，并非医学人格诊断标签。",
    }
