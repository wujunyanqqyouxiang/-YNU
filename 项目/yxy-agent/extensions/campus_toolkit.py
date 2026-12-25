#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extensions/campus_toolkit.py · 云小助「校园全能百事通」引擎（交通 · 办事/考证 · 组队/二手）

聚焦大学生高频刚需实操工具，严格使用云南大学呈贡/东陆真实可核验地标与昆明公共交通格局，
绝不引入任何虚构楼宇名称，也不读取或存储个人学籍隐私档案。
"""
from __future__ import annotations

import datetime as dt
import html
import re
from typing import Any


COMMUTE_ROUTES: list[dict[str, Any]] = [
    {
        "id": "cg-to-dl",
        "origin": "呈贡校区",
        "destination": "东陆校区",
        "duration_min": 72,
        "cost_range": "¥6–7",
        "headline": "地铁 1 号线（大学城站 → 东风广场/塘子巷换乘/步行）或 1 号线转 2 号线（穿心鼓楼站下）",
        "steps": [
            {"mode": "步行/校园巴士", "time": "10–15 min", "detail": "从呈贡生活区/楠苑/梓苑步行或乘校内接驳车至「大学城站」（或东门周边地铁口）。"},
            {"mode": "昆明地铁", "time": "约 45 min", "detail": "乘坐地铁 1 号线往环城南路/北部汽车站方向；去东陆北/西侧可在环城南路换乘 2 号线至「穿心鼓楼站」，或结合 3 号线至「潘家湾/五一路站」。"},
            {"mode": "骑行/步行进校", "time": "12–15 min", "detail": "地铁出站扫共享单车经翠湖北路/圆通街直抵云大东陆南门或西门（旁即园西路/文化巷）。"},
        ],
        "last_metro_alert": "市区返回呈贡方向地铁末班车通常在 22:20–22:45 左右从主城核心换乘站发出（周五/节假日以「昆明地铁」官方公告为准），晚间约会请预留富余时间勿卡最后一班。",
        "pitfalls": [
            "打网约车跨城全程约 45–60 分钟且晚高峰二环拥堵、车费约 65–95 元，学生出行优先地铁最稳且不堵车。",
            "如需去翠湖/文林街喝咖啡或逛篆新，可乘地铁在穿心鼓楼或潘家湾下，顺道串联东陆散步动线。",
        ],
    },
    {
        "id": "dl-to-cg",
        "origin": "东陆校区",
        "destination": "呈贡校区",
        "duration_min": 75,
        "cost_range": "¥6–7",
        "headline": "地铁穿心鼓楼/五一路/潘家湾上车 → 换乘地铁 1 号线直达「大学城站」",
        "steps": [
            {"mode": "步行/单车", "time": "12 min", "detail": "从东陆南门/翠湖北路骑车或步行前往穿心鼓楼站（2号线）或五一路/潘家湾站（3号线）。"},
            {"mode": "昆明地铁", "time": "约 48 min", "detail": "2号线在环城南路站或东风广场站换乘 1 号线往「大学城南」方向，在「大学城站」下车。"},
            {"mode": "返校进区", "time": "12 min", "detail": "出站后经共享单车或校门口公交/小白车返回梓苑、楠苑、楸苑或仕林街片区。"},
        ],
        "last_metro_alert": "东陆返呈贡务必在 22:00 前出发去地铁站，以免错过环城南路/春融街末班换乘衔接！",
        "pitfalls": [
            "1 号线分为「大学城南」与「昆明南火车站」两个支线方向，上车前在春融街站务必看清列车终点屏幕，坐错支线需在春融街同台换回。",
        ],
    },
    {
        "id": "cg-shuttle",
        "origin": "呈贡校内通行",
        "destination": "呈贡各园区与教学区",
        "duration_min": 12,
        "cost_range": "¥1–2（校内交通）",
        "headline": "呈贡校园小白车 / 校内共享单车环线（串联生活园区与主教学楼/图书馆）",
        "steps": [
            {"mode": "站点覆盖", "time": "每 5–10 min", "detail": "串联楠苑、梓苑、楸苑等宿舍园区与呈贡主图书馆、格物楼、力行楼、体育馆及校大门片区。"},
            {"mode": "高峰错峰", "time": "早八前 20 min", "detail": "早八 07:40–08:00 与午间下课为高频峰期，赶早课建议提前 15 分钟候车或直接步行/骑车。"},
        ],
        "last_metro_alert": "校内穿梭车晚间随教学与自习时段收班，21:30 后自习回宿舍多依靠步行或校内合规共享车。",
        "pitfalls": [
            "呈贡校园占地开阔且有一定坡度风大，建议在梓苑/格物楼间跨区赶课尽量预留 12–15 分钟步行+停放时间。",
        ],
    },
    {
        "id": "cg-to-kmsouth",
        "origin": "呈贡校区",
        "destination": "昆明南站（高铁站）",
        "duration_min": 28,
        "cost_range": "¥3（地铁） / ¥18–26（网约车）",
        "headline": "地铁 1 号线大学城站 → 春融街站同向转「昆明南火车站」支线（或直接拼网约车）",
        "steps": [
            {"mode": "进站安检", "time": "10 min", "detail": "从呈贡各宿舍出发抵地铁大学城站（或拼合规网约车直接走聚贤街/白龙潭立交约 15 分钟直达南站落客平台）。"},
            {"mode": "地铁直达", "time": "约 16–20 min", "detail": "1 号线坐到春融街站换乘支线终点站「昆明南火车站」，B口出站直通东/西进站安检口。"},
        ],
        "last_metro_alert": "黄金周及放假前夕昆明南站安检排队 20+ 分钟，建议火车开车前至少 55 分钟从宿舍出发！",
        "pitfalls": [
            "带大件行李箱不要在出站口轻信拉客黑车；若同宿舍几人同去南站，合拼正规平台快车门到门反而省搬箱子。",
        ],
    },
    {
        "id": "cg-to-airport",
        "origin": "呈贡校区",
        "destination": "昆明长水国际机场",
        "duration_min": 100,
        "cost_range": "¥9（地铁）/ ¥30–45（空港快线/顺风合乘）",
        "headline": "地铁 1 号线（→东风广场转 3 号线 → 东部汽车站转 6 号线直达机场中心）",
        "steps": [
            {"mode": "地铁大环线", "time": "约 95–105 min", "detail": "1号线至东风广场站换 3 号线至东部汽车站，同站换乘 6 号线终点「机场中心站」，下电梯即抵航站楼 B1 层。"},
            {"mode": "机场大巴/直通车", "time": "约 65 min", "detail": "假期学生返乡集中期留意昆明南站/呈贡大学城直达空港快线班次时刻表，直达无需换乘 3 次地铁。"},
        ],
        "last_metro_alert": "地铁 6 号线晚间约 22:30 左右收班；早班机（08:30前起飞）可优先考虑呈贡前夜机场大巴或合规网约车预约，务必在起飞前 2.5–3 小时动身。",
        "pitfalls": [
            "高铁站/机场出口任何主动搭讪喊「拼车马上走」的个人黑车均存在半路加价与安全风险，只走正规平台打车或官方大巴。",
        ],
    },
    {
        "id": "dl-to-hubs",
        "origin": "东陆校区",
        "destination": "昆明站 / 昆明南站 / 长水机场",
        "duration_min": 45,
        "cost_range": "¥2–8（地铁/公交）",
        "headline": "去昆明站公交/打车仅 20 分钟；去长水机场 3 号线潘家湾→6 号线约 60 分钟；去昆明南站 1 号线约 65 分钟",
        "steps": [
            {"mode": "去昆明站（老火车站）", "time": "20–30 min", "detail": "从东陆南门/圆通山一带公交或打车仅 5 公里左右（¥12–18），早高峰避开一二一大街/北京路拥堵预留 40 分钟。"},
            {"mode": "去长水国际机场", "time": "55–65 min", "detail": "步行/骑车到地铁 3 号线「潘家湾站」直奔「东部汽车站」换 6 号线抵机场中心，全程丝滑不易晚点。"},
            {"mode": "去昆明南站", "time": "65–75 min", "detail": "2 号线穿心鼓楼→环城南路换 1 号线（昆明南火车站方向），务必看清支线标识。"},
        ],
        "last_metro_alert": "返校赶早车或深夜落地请提前查当周官方运营时刻，尽量避免凌晨单人乘坐非正规车辆。",
        "pitfalls": [
            "老市区周末和雨天地面交通极易堵死，赶火车/飞机凡超过 4 公里一律优先轨道交通（地铁）。",
        ],
    },
]


CHECKLISTS: list[dict[str, Any]] = [
    {
        "id": "medicare",
        "title": "校医院就医与大学生医保报销 / 异地转诊",
        "category": "医疗报销",
        "office_hint": "云大呈贡/东陆校医院医保窗口 & 学校医保政策服务指南",
        "est_time": "门诊即时结算 / 住院报销 15–30 个工作日",
        "materials": ["本人身份证或社保卡（电子医保凭证码）", "校医院首诊/转诊单（如需去三甲医院）", "正规医院收费发票原件、费用明细汇总清单、出院小结"],
        "steps": [
            {"step_id": "mc-1", "text": "校内常见轻症直接前往呈贡或东陆校医院挂号刷医保卡/校园卡就诊"},
            {"step_id": "mc-2", "text": "确需赴昆医附一/附二/呈贡延安医院等上级医院，先在校医院开具规范转诊证明再就医（急诊抢救除外）"},
            {"step_id": "mc-3", "text": "寒暑假或在外地实习突发住院，第一时间通过国家医保服务平台/云南医保小程序办好「异地就医备案」"},
            {"step_id": "mc-4", "text": "保存所有盖章发票与病历原件，返校后按当学期校医院医保集中受理通知提交审核"},
        ],
        "pitfalls": [
            "切勿未办转诊或备案直接去外院门诊消费，否则部分统筹段可能无法按校内比例报销。",
            "医保断缴或入学未参保无法享受待遇，每年秋季集中参保通知务必留心确认成功。",
        ],
    },
    {
        "id": "card",
        "title": "校园一卡通挂失、解挂、补办与圈存",
        "category": "证件卡务",
        "office_hint": "校园一卡通服务中心 / 校内自助圈存机与微平台",
        "est_time": "线上挂失 1 分钟 / 窗口补卡 5–10 分钟",
        "materials": ["本人有效身份证（或电子证照校验）", "工本费（按学校公布收费标准）", "微信/云闪付或绑定银行卡"],
        "steps": [
            {"step_id": "cd-1", "text": "发现一卡通遗失立刻通过校内微平台/自助终端执行「线上挂失」锁定卡内余额"},
            {"step_id": "cd-2", "text": "先到食堂失物招领处、图书馆前台和常用教学楼失物墙寻回，24 小时内找回可直接解挂"},
            {"step_id": "cd-3", "text": "确认无法找回后携身份证至校园卡服务中心办理补卡并把原卡余额迁移至新卡"},
            {"step_id": "cd-4", "text": "新卡需同步重新刷过宿舍门禁、图书馆闸机及浴室水控一次以刷新权限"},
        ],
        "pitfalls": [
            "刚线上充值却发现食堂刷卡没到账？多半需在食堂/宿舍楼下的「线下圈存机」贴卡写卡一次才生效。",
        ],
    },
    {
        "id": "student_id",
        "title": "学生证遗失补办 & 火车票优惠磁条充磁",
        "category": "学籍证照",
        "office_hint": "各学院教务办汇总 → 本科生院教务管理渠道",
        "est_time": "按学院集中受理周期办理（充磁立等可用）",
        "materials": ["一寸免冠近照", "补办申请表（学院辅导员签章）", "火车票优惠区间乘车凭证核对（12306 学生资质核验）"],
        "steps": [
            {"step_id": "sid-1", "text": "每学年在 12306 App 进行「学生优惠资质线上核验」并核对出发/到达站与家庭地址一致"},
            {"step_id": "sid-2", "text": "若学生证优惠磁条失效或消磁，持本人学生证前往指定自助/人工点免费充磁并同步写次数"},
            {"step_id": "sid-3", "text": "学生证遗失须及时联系学院学工/教务老师按学期窗口补办，切勿在非官方平台代办假章"},
        ],
        "pitfalls": [
            "12306 学生票每学年限买 4 次单程优惠票；家庭住址变动未同步修改优惠区间会被车站闸机拦检补票。",
        ],
    },
    {
        "id": "express",
        "title": "校内快递驿站收发与大件毕业邮寄",
        "category": "生活日常",
        "office_hint": "呈贡梓苑/楠苑/楸苑邻近快递服务站 · 东陆校园快递点",
        "est_time": "日常取件 5 分钟 / 毕业季上门打包 20 分钟",
        "materials": ["取件码短信/菜鸟APP身份码", "大件寄递需本人实名身份证查验（按国家邮政法规）"],
        "steps": [
            {"step_id": "ex-1", "text": "填写收货地址时精准写明「云南大学呈贡校区（或东陆校区）+ 具体宿舍园区/门口驿站名」避免被退错站"},
            {"step_id": "ex-2", "text": "易碎实验耗材或贵重数码当场在驿站监控下开箱验货留存照片凭证"},
            {"step_id": "ex-3", "text": "大一军训季、双十一与 6 月毕业季建议多家快递对比校内直邮大学生折扣券"},
        ],
        "pitfalls": [
            "切勿把身份证或校园卡随手交给陌生代取员；寄递充电宝等锂电池物品前向站长确认航空/陆运合规包装。",
        ],
    },
    {
        "id": "leave_campus",
        "title": "寒暑假 / 节假日 / 毕业离校安全核对清单",
        "category": "安全与行政",
        "office_hint": "宿舍楼栋值班室 · 学院离校去向登记 · 本科生院毕业系统",
        "est_time": "宿舍检查 15 分钟 / 毕业全部环节 1–2 天",
        "materials": ["学院离校去向报备记录", "宿舍水电余量核对", "毕业离校电子离校单（归还图书馆图书/退宿确认等）"],
        "steps": [
            {"step_id": "lv-1", "text": "离寝最后一人确认拔掉所有插座插头（饮水机/充电器/台灯）、关闭门窗、清空垃圾防异味生虫"},
            {"step_id": "lv-2", "text": "按学院要求据实登记离校时间、返乡/实习去向与紧急联系人畅通方式"},
            {"step_id": "lv-3", "text": "毕业季提前查清图书馆借书归还、助学贷款毕业确认、党团组织关系与档案转寄地址"},
        ],
        "pitfalls": [
            "切忌将贵重电脑证件留放在未锁柜子里就整假离校，同时记得预留少量空调/冰箱备用电费防止恢复后扣停。",
        ],
    },
    {
        "id": "exam_defer",
        "title": "病假/重大事由缓考申请 & 成绩复核流程",
        "category": "教务应急",
        "office_hint": "任课教师 + 所在学院教务办 + 本科生院官网规定",
        "est_time": "考前紧急审批 1 天内 / 成绩复核开学初受理",
        "materials": ["二甲以上或校医院出具的病历诊断证明", "《课程缓考申请表》或书面请假说明", "准考证/有效证件"],
        "steps": [
            {"step_id": "ed-1", "text": "如考前突发急病/意外务必在「开考前」联系辅导员与教务老师启动缓考申报，切忌无故缺考（缺考通常计 0 分且算不及格记录）"},
            {"step_id": "ed-2", "text": "可在本工作站/求职站使用「课程请假/缓考说明」邮件模板得体提前知会任课老师"},
            {"step_id": "ed-3", "text": "成绩公布如怀疑漏登、加错小分，在学校教务公告规定时限内向开课学院提交成绩复核申请"},
        ],
        "pitfalls": [
            "考完之后再去补办「缓考」通常不被批准！紧急住院先拍照留存挂号诊断单并立刻微信电话告知辅导员。",
        ],
    },
]


def get_exam_calendar(today_str: str | None = None) -> dict[str, Any]:
    """返回大学生高频考证倒计时（CET-4/6 / 教资 / 计算机二级 / 普通话 / 驾校 / 考研）与可导出的 .ics。"""
    try:
        base_day = dt.date.fromisoformat(today_str) if today_str else dt.date.today()
    except ValueError:
        base_day = dt.date.today()

    def _next_occurrence(month: int, day: int) -> dt.date:
        cand = dt.date(base_day.year, month, day)
        if cand < base_day:
            cand = dt.date(base_day.year + 1, month, day)
        return cand

    raw_exams = [
        {
            "id": "cet",
            "name": "全国大学英语四、六级考试（CET-4 / CET-6）",
            "next_date": _next_occurrence(12, 14),
            "reg_window": "每年 3 月（上半年）/ 9 月（下半年）统一在本科教务与报名网抢位",
            "campus_tip": "呈贡考场注意提前测试红外调频耳机电池与频道清晰度，早起留足入场安检时间。",
            "prep_focus": "最后两周主攻近 5 套真题听力精听 + 作文固定功能句框架，翻译确保不留空白。",
        },
        {
            "id": "ntce",
            "name": "中小学教师资格考试（NTCE 笔试 / 面试）",
            "next_date": _next_occurrence(3, 8),
            "reg_window": "上半年通常 1 月报名 / 3 月笔试；下半年 7 月报名 / 9 月笔试",
            "campus_tip": "有志中小学从教或留退路的同学，建议大二下或大三上一次性连报三科。",
            "prep_focus": "科目一《综合素质》把握「三观」+ 教师职业道德固定大题材料踩点得分效率极高。",
        },
        {
            "id": "ncre",
            "name": "全国计算机等级考试（NCRE 二级 Office / Python / C）",
            "next_date": _next_occurrence(3, 29),
            "reg_window": "每年 12 月末–次年 1 月报 3 月场；6–7 月报 9 月场",
            "campus_tip": "非计算机专业同学选「MS Office 高级应用」或「Python」最实用，记得上机实操题库安装练熟。",
            "prep_focus": "Word 长文档样式目录、Excel VLOOKUP/透视表占大头分值，刷近两年真题模拟环境即可。",
        },
        {
            "id": "psc",
            "name": "普通话水平测试（PSC 二甲 / 一乙取证）",
            "next_date": _next_occurrence(4, 18),
            "reg_window": "校语委办与各州市政务大厅每月滚动放出少量名额",
            "campus_tip": "申领教资或播音/汉语言/公考部分岗位必备二甲及以上（>=87分）证书，建议大二提前拿证不抢末班。",
            "prep_focus": "后鼻音、平翘舌以及 60 篇短文第 400 字停连自然流畅最提分，命题说话提前备 4 个万能模板故事。",
        },
        {
            "id": "kaoyan",
            "name": "全国硕士研究生招生初试 & 推免预报名季",
            "next_date": _next_occurrence(12, 21),
            "reg_window": "9 月推免夏令营/预推免；10 月研招网统考正式报名及确认",
            "campus_tip": "备考期稳住作息与 4-7-8 睡前节奏，切忌考前一周突然换作息通宵。",
            "prep_focus": "公共课保住数学/政治底线得分点，专业课近十年真题重做一遍胜过盲目拓展偏题。",
        },
        {
            "id": "driving",
            "name": "大学期 C1/C2 驾校报名与科一至科四避坑日历",
            "next_date": _next_occurrence(6, 20),
            "reg_window": "寒暑假与学期中均可约考（建议大一/大二时间充裕时完成）",
            "campus_tip": "避坑提醒：呈贡大学城周边学车一定签正规驾校协议、明确「是否含补考/模拟/接送费」，拒绝口头低价套路！",
            "prep_focus": "科目一和科目四刷完官方 500 题高频错题稳稳 95+；科目二坡起与倒库打死记牢点位节奏。",
        },
    ]

    items: list[dict[str, Any]] = []
    ics_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//YNU-CampusHelper//ExamCalendar//ZH",
        "CALSCALE:GREGORIAN",
    ]
    for ex in raw_exams:
        d: dt.date = ex["next_date"]
        days_left = (d - base_day).days
        urg = "冲刺临近" if days_left <= 30 else ("黄金备考" if days_left <= 90 else "提前规划")
        rec = {
            "id": ex["id"],
            "name": ex["name"],
            "next_date": d.isoformat(),
            "days_left": days_left,
            "urgency": urg,
            "reg_window": ex["reg_window"],
            "campus_tip": ex["campus_tip"],
            "prep_focus": ex["prep_focus"],
        }
        items.append(rec)
        ds = d.strftime("%Y%m%d")
        ds_next = (d + dt.timedelta(days=1)).strftime("%Y%m%d")
        ics_lines.extend([
            "BEGIN:VEVENT",
            f"UID:ynu-exam-{ex['id']}-{ds}@yxy",
            f"DTSTART;VALUE=DATE:{ds}",
            f"DTEND;VALUE=DATE:{ds_next}",
            f"SUMMARY:{ex['name']}（参考重点时间）",
            f"DESCRIPTION:{ex['reg_window']}｜{ex['prep_focus']}",
            "END:VEVENT",
        ])

    items.sort(key=lambda x: x["days_left"])
    ics_lines.append("END:VCALENDAR")
    return {
        "reference_date": base_day.isoformat(),
        "total": len(items),
        "exams": items,
        "ics_content": "\r\n".join(ics_lines) + "\r\n",
    }


def _parse_hhmm(time_str: str) -> tuple[int, int] | None:
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(time_str or ""))
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh, mm
    return None


def plan_campus_commute(
    origin: str = "呈贡校区",
    destination: str = "东陆校区",
    depart_time: str = "",
) -> dict[str, Any]:
    """根据出发地与目的地规划呈贡/东陆/南站/机场交通路线，并计算预计到达与末班车预警。"""
    org = (origin or "呈贡校区").strip()
    dst = (destination or "东陆校区").strip()

    picked = COMMUTE_ROUTES[0]
    for r in COMMUTE_ROUTES:
        if r["origin"] == org and r["destination"] == dst:
            picked = r
            break
    else:
        # 模糊关键词匹配（支持传智/高铁站/机场/校内/东陆/呈贡）
        combo = f"{org}->{dst}"
        if "机场" in dst:
            picked = COMMUTE_ROUTES[5] if "东陆" in org else COMMUTE_ROUTES[4]
        elif "南站" in dst:
            picked = COMMUTE_ROUTES[5] if "东陆" in org else COMMUTE_ROUTES[3]
        elif "昆明站" in dst and "东陆" in org:
            picked = COMMUTE_ROUTES[5]
        elif "校内" in org or "园区" in dst:
            picked = COMMUTE_ROUTES[2]
        elif "呈贡" in dst or ("东陆" in org and "呈贡" in combo):
            picked = COMMUTE_ROUTES[1]
        elif "东陆" in dst:
            picked = COMMUTE_ROUTES[0]

    parsed = _parse_hhmm(depart_time)
    time_estimate = ""
    if parsed is not None:
        hh, mm = parsed
        start_dt = dt.datetime(2026, 11, 27, hh, mm)
        arr_dt = start_dt + dt.timedelta(minutes=int(picked["duration_min"]))
        warn_late = "（⚠ 接近或晚于晚间地铁末班时段，建议提前确认当班末班车或拼车）" if arr_dt.hour >= 22 or hh >= 22 else ""
        time_estimate = f"若 {hh:02d}:{mm:02d} 出发，预计 {arr_dt.strftime('%H:%M')} 前后抵达{warn_late}"

    return {
        **picked,
        "requested_origin": org,
        "requested_destination": dst,
        "depart_time": depart_time.strip(),
        "time_estimate": time_estimate,
        "suggested_food_campus": "东陆校区" if "东陆" in picked["destination"] else ("呈贡校区" if "呈贡" in picked["destination"] else ""),
    }


def get_campus_checklists() -> dict[str, Any]:
    """返回校园高频办事交互式 Checklist 列表。"""
    return {"total": len(CHECKLISTS), "checklists": CHECKLISTS}


SECONDHAND_GUIDES: dict[str, dict[str, Any]] = {
    "校内二手电动车/自行车": {
        "risk_summary": "校内车辆交易最高发坑：无校牌进不了校园、电瓶虚标老化、偷盗赃车无发票及电池充鼓。",
        "checks": [
            "必须查验「云大校内车辆通行登记信息 + 购买发票/过户证明」，无来源凭证一律不买！",
            "电池续航别只听「满电跑 40 公里」：查看电池出厂年份铭牌，超过 2 年锂电或铅酸明显衰减极多。",
            "实地试骑 3 分钟：重点试前后刹车灵敏度、车把歪斜、喇叭灯光与充电器接口是否发黑发热。",
            "尽量在校园集市确认卖家本校身份后「校园内当面验车现款交接」，绝不提前远程打定金锁车！",
        ],
        "script": "同学你好！我看中你转的车车啦～想约下午课间在校内线下当面试骑两分钟，顺便核对下充电器和购车/校内登记牌凭证，没问题咱们当场扫码交易不折腾～",
        "bargain_script": "车况挺整洁的我真挺想要！不过我看胎纹/电瓶用快两年了，我得备着换块电瓶的钱，要是 X00 元能行我今天下课就直接去取走给你省心啦～",
    },
    "二手教材与考研专业课资料": {
        "risk_summary": "最高发坑：专业代码/版次过旧（第7版变第8版）、缺关键真题答案或「付费代发百度网盘链接」跑路。",
        "checks": [
            "先核对教学大纲或学长确认所用教材「版次（ISBN）」与任课老师今年是否换用新教材。",
            "线下收书翻一下有无水渍发霉或关键公式页缺失；带认真笔记和往年真题重点的旧书最有价值。",
            "拒绝向陌生理工/考研微商私转买高价“内部押题压缩包”，官方渠道或校友真实转让优先。",
        ],
        "script": "同学好呀！请问这本《XX》是第几版的、里面还有往届期中期末真题笔记嘛？在呈贡/东陆哪个园区方便的话晚上自习顺路自取呀～",
        "bargain_script": "如果打包把这一整学期几门专业课书和笔记一起收走的话，能不能凑个整 XX 元呀？我自己走过去拎不用麻烦你跑腿！",
    },
    "寒暑假短租 / 校外实习转租房": {
        "risk_summary": "最高发坑：二房东擅自转租无原房东授权、提前收高额定金看房、水电燃气民用 vs 商用电价翻倍。",
        "checks": [
            "看房必须查看「原房东身份证/产权证明拍照件 + 同意转租授权书」，签书面补充协议后再转押金！",
            "明确问清「水电费单价（警惕商业公寓 1.2 元/度高电费）」「物业网费」「退租押金扣款标准」。",
            "入房第一件事环拍一圈视频记录已有家具划痕、墙面污渍、空调制冷与热水器，防止退租扯皮！",
        ],
        "script": "你好！看到转租信息很合适～想这周约实地看下房子，方便看房时核对一下原合同是否允许转租、以及目前水电单价和网费剩余情况吗？",
        "bargain_script": "房子采光我很喜欢，也想一次性长租省心；因为我还得自己置办点日用品，房租或物业这边您看能不能微调一点点呢？",
    },
    "二手平板 / 笔记本 / 数码配件": {
        "risk_summary": "最高发坑：换屏组装机/隐藏 ID 激活锁、扩容妖机、先确认收货才能发快递陷阱。",
        "checks": [
            "Apple/安卓平板电脑验机务必确认「已退出原账号登录、还原抹掉重激活无锁」、爱思/官网序列号一致。",
            "屏幕开纯白/纯黑/灰图查坏点漏光，插入官方电容笔和充电线现场测触控断触与电池循环效率。",
            "贵重数码若不在校内面对面交易，必须走咸鱼/官方验平台担保，任何脱离平台私发收款码一律拉黑！",
        ],
        "script": "同学你好！这款平板/笔记本平时主要是教室记笔记用的吗？有官网序列号和电池健康截图吗？我尽量约校内食堂或图书馆门口当面验机还原再转账～",
        "bargain_script": "我看成色很新，你是自用一手也放心；不过苹果官保快过保/手写笔头有磨损了，要是 XX00 能接受我现在就能校内自提现付！",
    },
}


COMPETITION_PRESETS: list[str] = [
    "中国国际大学生创新大赛（一类 · 本科生院）",
    "“挑战杯”全国大学生课外学术科技作品竞赛（一类 · 校团委）",
    "全国大学生职业规划大赛（二类 · 就业中心）",
    "全国大学生数学建模竞赛（二类 · 信息学院）",
    "全国大学生市场调查与分析大赛（二类 · 数统学院）",
    "全国大学生数学竞赛（二类 · 数统学院）",
    "全国大学生电子设计竞赛（二类 · 信息学院）",
    "ACM-ICPC 国际大学生程序设计竞赛（二类 · 软件学院）",
    "“外研社·国才杯”全国大学生外语能力大赛（二类 · 外国语学院）",
    "全国大学生生命科学竞赛（二类 · 生命科学学院）",
    "全国大学生统计建模大赛（三类 · 数统学院）",
    "全国大学生电子商务“三创赛”（三类 · 工商旅院）",
    "中国大学生计算机设计大赛 4C（三类 · 信息学院）",
    "蓝桥杯全国软件和信息技术大赛（四类 · 信息学院）",
    "全国大学生软件测试大赛（四类 · 软件学院）",
    "国家级/校级大学生创新创业训练计划（大创）",
]


def get_competitions_calendar(
    today_str: str | None = None,
    tier: str = "",
    query: str = "",
) -> dict[str, Any]:
    """加载《云南大学学校认定本科生学科竞赛目录（2026版）》111 项全目录，实时计算各赛道剩余天数并生成 .ics 日历。"""
    import json
    from pathlib import Path

    try:
        base_day = dt.date.fromisoformat(today_str) if today_str else dt.date.today()
    except ValueError:
        base_day = dt.date.today()

    data_path = Path(__file__).resolve().parents[1] / "data" / "ynu_competitions_2026.json"
    if not data_path.is_file():
        return {
            "reference_date": base_day.isoformat(),
            "total": 0,
            "detailed_count": 0,
            "tier_counts": {},
            "competitions": [],
            "ics_content": "",
        }

    raw = json.loads(data_path.read_text(encoding="utf-8"))
    tier_f = (tier or "").strip()
    q_f = (query or "").strip().lower()

    tier_counts: dict[str, int] = {"一类": 0, "二类": 0, "三类": 0, "四类": 0}
    enriched_all: list[dict[str, Any]] = []
    ics_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//YNU-CampusHelper//CompetitionCalendar2026//ZH",
        "CALSCALE:GREGORIAN",
    ]

    for comp in raw.get("competitions", []):
        t = str(comp.get("tier") or "")
        if t in tier_counts:
            tier_counts[t] += 1

        tracks_out = []
        min_days: int | None = None
        next_date_str = ""
        next_stage = ""
        for tr in comp.get("tracks", []):
            d_str = str(tr.get("date") or "")
            days_left = None
            urg = "参考排期"
            try:
                d = dt.date.fromisoformat(d_str)
                # Auto-rollover by 1 year if an annual milestone already passed
                while d < base_day:
                    try:
                        d = d.replace(year=d.year + 1)
                    except ValueError:
                        d = d + dt.timedelta(days=365)
                days_left = (d - base_day).days
                d_str = d.isoformat()
                urg = "冲刺临近" if days_left <= 30 else ("黄金备考" if days_left <= 90 else "提前规划")
                if min_days is None or days_left < min_days:
                    min_days = days_left
                    next_date_str = d_str
                    next_stage = f"{tr.get('track', '')} · {tr.get('stage', '')}"
            except ValueError:
                pass
            tracks_out.append({
                "track": tr.get("track", ""),
                "stage": tr.get("stage", ""),
                "date": d_str,
                "days_left": days_left,
                "urgency": urg,
                "window": tr.get("window", ""),
            })

        item = {
            "seq": comp.get("seq"),
            "name": comp.get("name", ""),
            "college": comp.get("college", ""),
            "tier": t,
            "has_detailed_schedule": bool(comp.get("has_detailed_schedule")),
            "official_site": comp.get("official_site", ""),
            "cycle": comp.get("cycle", ""),
            "tip": comp.get("tip", ""),
            "tracks": tracks_out,
            "next_date": next_date_str,
            "next_stage": next_stage,
            "days_left": min_days,
            "urgency": (
                "冲刺临近" if (min_days is not None and min_days <= 30)
                else ("黄金备考" if (min_days is not None and min_days <= 90) else ("提前规划" if min_days is not None else "查学院通知"))
            ),
        }

        if min_days is not None and next_date_str:
            ds = next_date_str.replace("-", "")
            d_end = (dt.date.fromisoformat(next_date_str) + dt.timedelta(days=1)).strftime("%Y%m%d")
            ics_lines.extend([
                "BEGIN:VEVENT",
                f"UID:ynu-comp-{item['seq']}-{ds}@yxy",
                f"DTSTART;VALUE=DATE:{ds}",
                f"DTEND;VALUE=DATE:{d_end}",
                f"SUMMARY:[{t}] {item['name']}（{next_stage}）",
                f"DESCRIPTION:承办：{item['college']}｜{item['tip']}",
                "END:VEVENT",
            ])

        enriched_all.append(item)

    # Filter if tier/query provided
    filtered = []
    for it in enriched_all:
        if tier_f and tier_f not in ("全部", "详细赛程"):
            if it["tier"] != tier_f:
                continue
        elif tier_f == "详细赛程" and not it["has_detailed_schedule"]:
            continue
        if q_f:
            hay = " ".join([
                it["name"], it["college"], it["tier"], it["tip"],
                " ".join(f"{x['track']} {x['stage']} {x['window']}" for x in it["tracks"]),
            ]).lower()
            if not all(tok in hay for tok in q_f.split()):
                continue
        filtered.append(it)

    # Sort: items with live countdown sorted by days_left ascending first, then by official seq
    filtered.sort(key=lambda x: (0 if x["days_left"] is not None else 1, x["days_left"] if x["days_left"] is not None else 99999, x["seq"] or 999))
    ics_lines.append("END:VCALENDAR")

    return {
        "reference_date": base_day.isoformat(),
        "source": raw.get("source", ""),
        "total": len(filtered),
        "catalog_total": len(enriched_all),
        "detailed_count": sum(1 for x in enriched_all if x["has_detailed_schedule"]),
        "tier_counts": tier_counts,
        "competitions": filtered,
        "ics_content": "\r\n".join(ics_lines) + "\r\n",
    }


def generate_team_card(
    competition: str = "全国大学生数学建模竞赛（国赛 / 美赛 MCM）",
    my_role: str = "算法/代码实现",
    needed_roles: str = "数学建模推演 + 英文论文排版各 1 名",
    campus: str = "呈贡校区",
    goal: str = "冲省级一等奖 / 国家奖",
    note: str = "",
) -> dict[str, Any]:
    """生成高清晰度竞赛/大创组队招人海报文案与分工里程碑建议。"""
    comp = (competition or "校园学科竞赛").strip()
    role = (my_role or "核心主力").strip()
    need = (needed_roles or "缺 1–2 名踏实靠谱队友").strip()
    camp = (campus or "呈贡校区").strip()
    gl = (goal or "全力冲奖并沉淀成果").strip()
    extra = (note or "").strip()

    card_text = (
        f"【求组队｜{comp}】\n"
        f"📍 校区与协作：{camp}为主（可线上+图书馆线下对齐）\n"
        f"🙋‍♂️ 我的强项：{role}（时间充裕不放鸽子，可肝代码/调研实验）\n"
        f"🔍 急寻队友：{need}\n"
        f"🎯 团队目标：{gl}\n"
        f"✅ 合作底线：拒绝失联摆烂，每周至少开一次 20 分钟短会对齐进度，署名与分工提前写进共享文档。\n"
        + (f"📌 补充说明：{extra}\n" if extra else "")
        + "💬 欢迎带「年级专业 + 擅长技能 + 过往作品链接/比赛经验」私聊聊 5 分钟匹配度！"
    )

    return {
        "competition": comp,
        "campus": camp,
        "card_text": card_text,
        "milestones": [
            "第 1 天建群破冰：明确 3 人的第一顺位职责、禁用摸鱼话术、定下 GitHub/腾讯文档协同库。",
            "第 1 周破题对齐：共同读透 2 篇近两年国一获奖作品摘要，确认技术路线与工作量分工。",
            "冲刺倒数第 5 天锁死核心实验指标，预留整整 3 天给论文配图美化和答辩 PPT 彩排！",
        ],
        "red_flags": [
            "警惕一上来就要“挂名不干活”或组队 3 天仍不回消息的新成员，早期磨合发现节奏不合尽早体面调整。",
        ],
    }


def get_secondhand_guard(item_type: str = "校内二手电动车/自行车") -> dict[str, Any]:
    """返回指定二手物品交易防坑安检清单与礼貌询价砍价话术。"""
    key = item_type if item_type in SECONDHAND_GUIDES else "校内二手电动车/自行车"
    data = SECONDHAND_GUIDES[key]
    return {
        "item_type": key,
        "categories": list(SECONDHAND_GUIDES.keys()),
        **data,
    }


def get_toolkit_meta() -> dict[str, Any]:
    """返回全能百事通初始化元数据。"""
    origins = sorted({r["origin"] for r in COMMUTE_ROUTES})
    destinations = sorted({r["destination"] for r in COMMUTE_ROUTES})
    return {
        "origins": origins,
        "destinations": destinations,
        "routes_preview": [{"id": r["id"], "origin": r["origin"], "destination": r["destination"], "duration_min": r["duration_min"]} for r in COMMUTE_ROUTES],
        "checklists": CHECKLISTS,
        "exam_calendar": get_exam_calendar(),
        "competitions_calendar": get_competitions_calendar(),
        "competition_presets": COMPETITION_PRESETS,
        "secondhand_types": list(SECONDHAND_GUIDES.keys()),
        "html_escape_ready": callable(html.escape),
    }
