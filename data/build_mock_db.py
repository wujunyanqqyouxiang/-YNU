#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_mock_db.py · 生成 mock 业务数据库（SQLite）

样本与判定基准**严格取自 docs/01 §8.5**，不得改动结论：
  励志奖学金样本 2023001–2023009 · 学业警示样本 2023101–2023106
  GPA 算例样本 2023901（docs/09 §2.2 的验收算例：4/4/3/2 学分、92/79/85/68 → 3.21）

与 docs/09 表结构的差异（已在 实现说明.md 记录）
  · 新增 `awards` 表：用于"同一学年已获国家奖学金 → 不可兼得"这一票否决项；
    docs/09 的表清单里没有承载"已获奖项"的地方。
  · `assessment` 增加 enrolled_credits / earned_credits / term_gpa 三列：
    学业警示样本的"选课学分 / 取得学分 / 学期绩点"是三条阈值的输入，
    但它们不是 grades 的可推导量（取得学分不足一半时，绩点仍可不为 0），
    故显式存储。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

DB_PATH = Path(__file__).resolve().parent / "campus.db"
TERM = "2025-2026-1"

# ── docs/01 §8.5 励志奖学金判定样本 ─────────────────────────────
# 学号, 姓名, 学院, 专业, 年级, 辅导员, 是否研究生, 在校学习年限
STUDENTS = [
    ("2023001", "陈屿", "经济学院", "金融学", "2023", "李老师", 0, 2),
    ("2023002", "林知远", "经济学院", "金融学", "2023", "李老师", 0, 2),
    ("2023003", "苏晚", "经济学院", "国际经济与贸易", "2023", "李老师", 0, 2),
    ("2023004", "周砚", "数学与统计学院", "统计学", "2023", "王老师", 0, 2),
    ("2023005", "何笙", "数学与统计学院", "统计学", "2023", "王老师", 0, 2),
    ("2023006", "郑迟", "信息学院", "计算机科学与技术", "2023", "赵老师", 0, 2),
    ("2023007", "沈砚秋", "信息学院", "计算机科学与技术", "2023", "赵老师", 0, 2),
    ("2023008", "白露", "信息学院", "软件工程", "2023", "赵老师", 0, 2),
    ("2023009", "顾星野", "信息学院", "计算机科学与技术", "2024", "赵老师", 1, 1),
    # 学业警示样本（学分/绩点见 assessment 的 enrolled/earned/term_gpa）
    ("2023101", "向晚", "工学院", "机械工程", "2023", "钱老师", 0, 2),
    ("2023102", "程野", "工学院", "机械工程", "2023", "钱老师", 0, 2),
    ("2023103", "纪云", "工学院", "材料科学与工程", "2023", "钱老师", 0, 2),
    ("2023104", "邵沉", "工学院", "材料科学与工程", "2023", "钱老师", 0, 2),
    ("2023105", "宋和", "工学院", "工业设计", "2023", "钱老师", 0, 2),
    ("2023106", "顾之一", "工学院", "工业设计", "2023", "钱老师", 0, 2),
    # GPA 算例样本
    ("2023901", "算例生", "经济学院", "金融学", "2023", "李老师", 0, 2),
]

_NAMES = {s[0]: s for s in STUDENTS}


def _assessment(student_id: str) -> tuple:
    """返回 (moral, composite, weighted, rank_learning, rank_composite,
             enrolled_credits, earned_credits, term_gpa)"""
    table = {
        # 励志奖学金样本：综测按 §8.5；道德分/加权/排名为配套数据
        "2023001": (18.0, 79.5, 81.0, 18.0, 22.0, 24, 24, 3.10),
        "2023002": (18.0, 80.0, 82.0, 16.0, 15.0, 24, 24, 3.20),
        "2023003": (17.0, 80.5, 78.0, 20.0, 18.0, 24, 22, 2.95),
        "2023004": (19.0, 85.0, 84.0, 12.0, 11.0, 26, 26, 3.35),
        "2023005": (20.0, 92.0, 90.0, 3.0, 2.0, 28, 28, 3.85),
        "2023006": (18.0, 88.0, 86.0, 8.0, 7.0, 26, 26, 3.55),
        "2023007": (19.0, 91.0, 89.0, 4.0, 3.0, 26, 26, 3.72),
        "2023008": (18.0, 93.0, 88.0, 6.0, 5.0, 28, 28, 3.80),
        "2023009": (20.0, 96.0, 92.0, 2.0, 1.0, None, None, None),
        # 学业警示样本（docs/01 §8.5 表）
        "2023101": (16.0, 74.0, 75.0, 45.0, 48.0, 14, 14, 2.5),
        "2023102": (16.0, 74.0, 75.0, 40.0, 42.0, 15, 15, 2.5),
        "2023103": (16.0, 76.0, 72.0, 38.0, 40.0, 20, 10, 2.5),
        "2023104": (16.0, 70.0, 68.0, 55.0, 58.0, 20, 9, 2.5),
        "2023105": (16.0, 78.0, 76.0, 30.0, 32.0, 20, 20, 1.0),
        "2023106": (16.0, 68.0, 66.0, 60.0, 62.0, 20, 20, 0.99),
        # GPA 算例样本由 grades 推导，这里不留显式绩点
        "2023901": (18.0, 85.0, 81.0, 15.0, 14.0, 13, 13, None),
    }
    return table[student_id]


def _subsidy(student_id: str) -> tuple | None:
    """(困难认定等级, 认定学年, 有效期起, 有效期止)"""
    table = {
        "2023001": ("一般困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023002": ("一般困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023003": ("一般困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023004": ("未认定", "", "", ""),
        "2023005": ("特殊困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023006": ("困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023007": ("特殊困难", "2025-2026", "2025-09-01", "2026-08-31"),
        "2023008": ("未认定", "", "", ""),
        "2023009": ("困难", "2025-2026", "2025-09-01", "2026-08-31"),
    }
    return table.get(student_id)


def _awards(student_id: str) -> list[tuple]:
    """(学年, 奖项名称, 金额)"""
    if student_id == "2023005":
        return [("2025-2026", "国家奖学金", 10000)]
    if student_id == "2023007":
        return [("2024-2025", "校级三等奖学金", 1000)]
    return []


def _payment(student_id: str) -> tuple:
    """(学费状态, 住宿费状态)"""
    if student_id == "2023006":
        return ("欠费", "已缴")
    return ("已缴", "已缴")


def _tuition(student_id: str) -> tuple:
    """(学年, 应收学费, 应收住宿费)"""
    major = _NAMES[student_id][3]
    tuition = 5000.0 if "艺" not in major else 8500.0
    if _NAMES[student_id][6] == 1:          # 研究生
        tuition = 8000.0
    return ("2025-2026", tuition, 1000.0)


def _schedule(student_id: str) -> list[tuple]:
    """(日期, 课程, 时间, 教室) —— 仅给 2023002 造两天数据用于调课断言。"""
    if student_id != "2023002":
        return []
    return [
        ("2025-11-05", "高等数学", "08:00-09:40", "明理楼 A201"),
        ("2025-11-05", "金融学原理", "10:00-11:40", "明理楼 B105"),
        ("2025-11-06", "大学英语", "14:00-15:40", "明理楼 C303"),
    ]


# ══════════════════════════════════════════════════════════════
# 校情与招生数据（公开数据 · 2026-09 扩充）
#
# 来源口径：这部分数据**不是**从真实院校摘录的，而是参照公开高校的公开信息
# 结构（学校概况、学院与专业、分省录取分数线、校园场所导览）编写并**匿名化**
# 的演示数据。
#
# ⚠ 省份一律使用**虚构省名**。理由与「某大学 / 新城校区 / 北山校区」一致：
#   「真实省份 + 真实年份 + 真实分数线」三者组合本身就足以回指到具体院校，
#   匿名化做了一半等于没做。虚构省名不影响功能演示（分省查询、按年对比照常）。
#
# ⚠ 全部为**固定常量**，不含随机数：本文件每次执行产出**逐字节一致**的数据库，
#   否则 AgentGuard 的 `check_reproducible` 会挂。
# ══════════════════════════════════════════════════════════════

COLLEGES = [
    # （学院代码, 学院名称, 所在校区, 成立年份, 本科专业（顿号分隔）, 办公地点, 简介）
    ("01", "经济学院", "新城校区", 1985,
     "金融学、国际经济与贸易、经济学、财政学", "明理楼 A 座 3 层",
     "学校办学历史最长的学院之一，以应用经济学为主干，承担金融、贸易与财政类人才培养。"),
    ("02", "数学与统计学院", "新城校区", 1958,
     "数学与应用数学、统计学、信息与计算科学", "明理楼 B 座 2 层",
     "与学校同步创建的基础学科单位，统计学为学校重点建设专业。"),
    ("03", "信息学院", "新城校区", 1996,
     "计算机科学与技术、软件工程、网络工程、人工智能", "格物楼 4 层",
     "面向信息技术产业与数字化转型需求，建有软件工程实验教学中心。"),
    ("04", "工学院", "新城校区", 1978,
     "机械工程、材料科学与工程、工业设计、土木工程", "格物楼 2 层",
     "以先进制造与材料工程为特色，与省内多家制造企业建有实习基地。"),
    ("05", "化学与环境学院", "北山校区", 1958,
     "化学、应用化学、环境工程", "崇文楼 3 层",
     "依托基础化学实验教学中心开展教学，环境工程专业面向区域生态治理需求。"),
    ("06", "生命科学学院", "北山校区", 1982,
     "生物科学、生物技术", "崇文楼 4 层",
     "拥有植物与微生物方向的教学科研平台，承担生物类公共基础课教学。"),
    ("07", "文学院", "北山校区", 1958,
     "汉语言文学、汉语国际教育", "北山书院 2 层",
     "承担全校大学语文与写作类公共课程，汉语言文学为学校传统优势专业。"),
    ("08", "外国语学院", "北山校区", 1978,
     "英语、日语", "北山书院 3 层",
     "承担全校大学英语教学与外语专业人才培养，设有语言实验室。"),
    ("09", "法学院", "新城校区", 1999,
     "法学", "明理楼 C 座 5 层",
     "面向地方经济社会发展培养应用型法律人才，建有模拟法庭。"),
    ("10", "医学院", "北山校区", 2003,
     "临床医学、护理学", "崇文楼 5 层",
     "与省内医疗机构合作开展临床教学，临床医学专业学制五年。"),
    ("11", "艺术学院", "北山校区", 2001,
     "音乐学、美术学、视觉传达设计", "北山书院 1 层",
     "设有音乐厅与美术展厅，艺术类专业按艺术类招生与收费。"),
    ("12", "体育学院", "新城校区", 2004,
     "体育教育", "体育馆 2 层",
     "承担全校公共体育教学、体质健康测试与校运动队训练工作。"),
]

#: 本科专业总数由 COLLEGES 推导，**不手写** —— 手写的数字迟早与专业清单对不上。
_TOTAL_MAJORS = sum(len(c[4].split("、")) for c in COLLEGES)

SCHOOL_PROFILE = (
    # （学校名称, 创建年份, 校训, 办学层次, 校区, 简介）
    "某大学", 1958, "敦行 明辨 致远", "公办全日制普通本科高校",
    "新城校区、北山校区",
    f"学校创建于 1958 年。现设 {len(COLLEGES)} 个学院，开设本科专业 "
    f"{_TOTAL_MAJORS} 个，涵盖经济学、理学、工学、文学、法学、医学、艺术学等学科门类。"
    "新城校区为主校区，承担本科低年级教学、行政办公与主要生活服务；"
    "北山校区承担部分学院的高年级教学与科研工作。"
    "学校现有全日制在校本科生两万余人、研究生三千余人。",
)

ADMISSIONS = [
    # （年份, 省份, 科类, 学院, 专业, 批次, 最低分, 平均分, 最低位次, 计划数）
    # ── 2025 年
    (2025, "云岭省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 562, 571, 18900, 96),
    (2025, "云岭省", "物理类", "信息学院", "软件工程", "本科一批", 556, 563, 22400, 60),
    (2025, "云岭省", "物理类", "医学院", "临床医学", "本科一批", 578, 585, 12300, 45),
    (2025, "云岭省", "物理类", "经济学院", "金融学", "本科一批", 549, 556, 26800, 72),
    (2025, "云岭省", "物理类", "数学与统计学院", "统计学", "本科一批", 552, 558, 24600, 40),
    (2025, "云岭省", "物理类", "法学院", "法学", "本科一批", 545, 551, 29100, 36),
    (2025, "云岭省", "历史类", "文学院", "汉语言文学", "本科一批", 553, 559, 12500, 48),
    (2025, "云岭省", "历史类", "外国语学院", "英语", "本科一批", 540, 546, 16200, 30),
    (2025, "江汉省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 571, 579, 20100, 50),
    (2025, "江汉省", "物理类", "经济学院", "金融学", "本科一批", 558, 565, 27900, 30),
    (2025, "江汉省", "物理类", "工学院", "机械工程", "本科一批", 552, 559, 31600, 45),
    (2025, "巴蜀省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 578, 586, 18500, 45),
    (2025, "巴蜀省", "物理类", "医学院", "临床医学", "本科一批", 590, 597, 11200, 30),
    (2025, "岭南省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 585, 592, 17800, 40),
    (2025, "岭南省", "物理类", "信息学院", "软件工程", "本科一批", 579, 585, 20500, 35),
    (2025, "东海省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 588, 595, 16900, 38),
    (2025, "东海省", "物理类", "数学与统计学院", "统计学", "本科一批", 566, 572, 25300, 25),
    (2025, "燕北省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 574, 581, 19400, 42),
    (2025, "燕北省", "物理类", "法学院", "法学", "本科一批", 552, 558, 32000, 20),
    # ── 2024 年（用于"按年对比"，注意与 2025 年的差值是真值，不是笔误）
    (2024, "云岭省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 555, 564, 19600, 90),
    (2024, "云岭省", "物理类", "信息学院", "软件工程", "本科一批", 549, 556, 23000, 58),
    (2024, "云岭省", "物理类", "医学院", "临床医学", "本科一批", 570, 578, 13100, 42),
    (2024, "云岭省", "物理类", "经济学院", "金融学", "本科一批", 542, 549, 27500, 70),
    (2024, "江汉省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 564, 572, 20800, 48),
    (2024, "江汉省", "物理类", "经济学院", "金融学", "本科一批", 551, 558, 28500, 28),
    (2024, "巴蜀省", "物理类", "信息学院", "计算机科学与技术", "本科一批", 571, 579, 19200, 43),
    (2024, "巴蜀省", "物理类", "医学院", "临床医学", "本科一批", 583, 590, 11800, 29),
]

CAMPUS_PLACES = [
    # （编号, 名称, 类别, 所在校区, 位置, 开放时间, 预约要求, 简介）
    ("P01", "明理楼", "教学楼", "新城校区", "东区主轴线北侧", "8:00—22:00", "无需预约",
     "本科课程主要教学楼，含 A、B、C 三座，共 68 间教室，其中多媒体教室 52 间。"),
    ("P02", "格物楼", "实验楼", "新城校区", "东区主轴线南侧", "8:00—21:30", "刷卡进入",
     "理工类实验教学中心，含物理、化学、电子与计算机实验室，非实验时间需刷卡进入。"),
    ("P03", "崇文楼", "教学楼", "北山校区", "北山校区中部", "8:00—21:30", "无需预约",
     "北山校区主要教学楼，承担文科与医学类课程教学。"),
    # ⚠ 开放时间一律以《某大学图书馆管理办法》第四条/第五条为准，不另写一套。
    #   2026-09-29 更正：原数据只写了第四条的常规时段，**漏了第五条**
    #   「每周三 14:00—17:00 内务整理与设备维护，两馆各阅览区不对外开放」。
    #   少这一句，用户周三下午跑去就是吃闭门羹 —— 这正是"数据看着对、
    #   用起来错"的典型。
    ("P04", "图书馆（新城校区馆）", "图书馆", "新城校区", "东区中心广场北侧",
     "周一至周日 7:30—22:30（周三 14:00—17:00 内务整理，不开放）", "入馆刷卡",
     "学校主馆，藏书与电子资源集中于此，设有研讨间、自习座位与自助借还机。"),
    ("P05", "图书馆（北山校区图书室）", "图书馆", "北山校区", "北山校区中部",
     "周一至周日 8:00—21:00（周三 14:00—17:00 内务整理，不开放）", "入馆刷卡",
     "北山校区图书室，以文科类藏书为主，提供借还与阅览服务。"),
    ("P06", "体育馆（综合馆）", "体育场馆", "新城校区", "西区体育活动区",
     "8:00—21:30", "需线上预约",
     "综合性室内馆，含羽毛球、乒乓球、篮球场地，兼具开学典礼与大型活动功能。"),
    ("P07", "田径场", "体育场馆", "新城校区", "西区体育活动区", "6:00—22:00", "无需预约",
     "标准 400 米塑胶跑道田径场，免费开放，运动会与早操在此举行。"),
    ("P08", "游泳馆", "体育场馆", "新城校区", "西区体育活动区",
     "10:00—21:00（周一闭馆维护）", "需线上预约",
     "室内恒温泳池，面向在校师生开放，入池前须淋浴并佩戴泳帽。"),
    # ── 2026-09-29 补录：《某大学体育场馆与学生体育活动管理办法》第二条列出
    #   本校体育场馆共 8 处（体育馆、田径场、篮球场、排球场、网球场、乒乓球馆、
    #   游泳馆、健身房），原数据只录了 3 处，用户问「篮球场开放到几点」就
    #   答不上来。开放时间一律照抄该办法第四条表格，**不自造数字**。
    #   乒乓球馆只在第二条出现、第四条未给时间，故**不录**（无依据宁缺）。
    ("P19", "篮球场 / 排球场（室外）", "体育场馆", "新城校区", "西区体育活动区",
     "6:30—22:00", "无需预约",
     "室外球类场地，免费开放，灯光 18:30 后开启。"),
    ("P20", "网球场", "体育场馆", "新城校区", "西区体育活动区",
     "8:00—21:00", "需线上预约",
     "室外硬地球场，雨天关闭，须提前预约。"),
    ("P21", "健身房", "体育场馆", "新城校区", "西区体育活动区",
     "10:00—21:30", "需线上预约",
     "设力量与有氧训练区，须预约使用并按规程登记。"),
    ("P09", "大学生活动中心", "文化场馆", "新城校区", "东区中心广场东侧",
     "8:30—22:00", "场地需预约",
     "学生社团活动与校园文化活动的主要场地，设排练厅、多功能厅与社团活动室。"),
    ("P10", "学生服务中心", "行政办公", "新城校区", "东区中心广场南侧",
     "工作日 8:30—12:00、14:00—17:30", "无需预约",
     "一站式办事大厅，集中办理学籍证明、校园卡、资助申请受理等事项。"),
    # ⚠ 2026-09-29 更正：原数据漏了《某大学学生医疗保障与校医院就诊管理办法》
    #   第四条的**周末与节假日**门诊时段，只写了工作日。
    ("P11", "校医院", "医疗", "新城校区", "东区生活区南侧",
     "工作日 8:00—12:00、14:30—17:30；周末与节假日 9:00—12:00、15:00—17:00；"
     "急诊 24 小时", "无需预约",
     "提供门急诊、常见病诊治、外伤处置与转诊服务，另在北山校区设医务室。"),
    ("P12", "快递服务中心", "生活服务", "新城校区", "东区生活区北侧",
     "7:30—21:00", "无需预约",
     "校内快递集中收发点，凭取件码领取，免费保管 3 天。"),
    ("P13", "校史馆", "文化景点", "新城校区", "东区明理楼 C 座一层",
     "周二、周四 14:00—17:00", "需预约",
     "展示学校自 1958 年创建以来的发展沿革与办学成果，接待团体参观。"),
    ("P14", "白鹭湖", "文化景点", "新城校区", "东区北侧", "全天开放", "无需预约",
     "校园内人工湖，环湖步道约 1.2 公里，为师生休憩与学生写生取景地。"),
    ("P15", "银杏大道", "文化景点", "新城校区", "东区主轴线", "全天开放", "无需预约",
     "主轴线两侧种植银杏，长约 300 米，秋季为校园标志性景观点。"),
    ("P16", "北山书院", "文化景点", "北山校区", "北山校区制高点", "8:00—18:00", "无需预约",
     # 2026-09-29 更正：原简介只写「文学院与外国语学院」，但 colleges 表里
     # 艺术学院的办公地点也登记在北山书院 1 层 —— 一处场所两种说法，自相矛盾。
     "学校最早的办学场所，现存建筑为纪念性保留，"
     "现为文学院、外国语学院与艺术学院办公用房。"),
    ("P17", "明理广场", "文化景点", "新城校区", "东区中心", "全天开放", "无需预约",
     "校园中心广场，开学典礼、毕业典礼与大型学生活动的举办地。"),
    ("P18", "北山观景台", "文化景点", "北山校区", "北山书院东侧", "8:00—18:00", "无需预约",
     "可俯瞰新城校区全景，是校园参观路线的主要观景点。"),
    # ── 2026-09-29 补录：《某大学后勤服务与设施报修管理办法》第十七条写明
    #   「快递驿站（北山校区，开放时间 8:00—20:00）」。原数据只录了新城校区的
    #   快递服务中心，问「北山校区快递驿站几点关门」只能把北山校区**所有场所**
    #   摊出来充数 —— 用户提的限定被静默丢弃。
    ("P23", "快递驿站（北山校区）", "生活服务", "北山校区", "北山校区生活区",
     "8:00—20:00", "无需预约",
     "北山校区快递收发点，凭取件码领取，免费保管 3 天。"),
]

#: 数据集的"当前日期"。借阅是否超期、卡片最近使用时间都相对它判定。
#: 取值口径：campus_card 表里最晚的一次使用时间 —— 两张表共用同一时间基准，
#: 否则"应还日期已过、状态却还在借"这类矛盾就查不出来。
_DATA_TODAY = "2025-11-21"

#: 借阅规则常量 —— **逐字对齐《某大学图书馆管理办法》**：
#:   第八条  本科生借期 **30 天**
#:   第九条  每册可续借 **2 次，每次 15 天**
#:
#: ⚠ 2026-09-29 更正（用户实测发现的硬错误）：原数据的**应还日期是手写的**
#:   「借出日 + 30 天」，**完全没算续借** —— 于是出现了「已续借 2 次、应还
#:   日期却仍是借出后 30 天」这种自相矛盾的行，连"这本书到底超期没有"都会判错
#:   （《金融学原理》应还 2025-11-19 早于"当前"2025-11-21，却标着「在借」）。
#:
#: 修法是**不再手写应还日期**：由借出日 + 借期 + 续借次数算出来，状态也由
#: 算出的应还日期判定。与上面的 `_TOTAL_MAJORS` 是同一个道理 ——
#: 手写的数字迟早会和决定它的那张表对不上。
_LOAN_DAYS_UNDERGRAD = 30      # 第八条：本科生借期
_LOAN_RENEW_DAYS = 15          # 第九条：每次续借
_LOAN_RENEW_MAX = 2            # 第九条：最多续借次数

_RAW_LOANS = [
    # （学号, 书名, 借出日期, 已续借次数）—— 只写这四项，其余两项由规则算出
    ("2023002", "《数据结构与算法分析》", "2025-11-03", 0),
    ("2023002", "《概率论与数理统计》", "2025-11-08", 1),
    ("2023002", "《金融学原理》", "2025-08-20", 2),   # 续借已满 2 次，且已超期
    ("2023005", "《数理统计讲义》", "2025-09-15", 0),
    ("2023004", "《矩阵论》", "2025-11-01", 0),
]


def _loan_rows() -> list[tuple]:
    """（学号, 书名, 借出日期, 应还日期, 已续借次数, 状态）—— 后两项由规则算出。"""
    from datetime import date, timedelta
    today = date.fromisoformat(_DATA_TODAY)
    rows: list[tuple] = []
    for sid, title, borrowed, renew in _RAW_LOANS:
        assert renew <= _LOAN_RENEW_MAX, f"{title} 续借 {renew} 次，超过制度上限"
        days = _LOAN_DAYS_UNDERGRAD + _LOAN_RENEW_DAYS * renew
        due = date.fromisoformat(borrowed) + timedelta(days=days)
        rows.append((sid, title, borrowed, due.isoformat(), renew,
                     "已超期" if due < today else "在借"))
    return rows


LIBRARY_LOANS = _loan_rows()

CAMPUS_CARDS = [
    # （学号, 卡号, 余额, 状态, 单日消费限额, 最近使用时间）
    ("2023001", "C2023001", 128.50, "正常", 200.0, "2025-11-20 12:35"),
    ("2023002", "C2023002", 46.20, "正常", 200.0, "2025-11-21 08:12"),
    ("2023003", "C2023003", 312.00, "已挂失", 200.0, "2025-11-18 17:40"),
    ("2023004", "C2023004", 9.80, "正常", 200.0, "2025-11-21 07:55"),
    ("2023005", "C2023005", 88.00, "正常", 200.0, "2025-11-20 19:03"),
    ("2023006", "C2023006", 0.00, "已冻结", 200.0, "2025-10-30 11:20"),
    ("2023901", "C2023901", 15.30, "正常", 200.0, "2025-11-19 13:05"),
]

GRADE_ROWS = [
    # （学号, 学期, 课程, 学分, 成绩, 是否重修）
    # GPA 验收算例：4/4/3/2 学分，92/79/85/68 → 学分绩点合计 41.7 / 学分 13 → 3.21
    ("2023901", TERM, "课程甲", 4, 92, 0),
    ("2023901", TERM, "课程乙", 4, 79, 0),
    ("2023901", TERM, "课程丙", 3, 85, 0),
    ("2023901", TERM, "课程丁", 2, 68, 0),
]


def _reflex_grades(conn: sqlite3.Connection) -> None:
    """为学业警示样本补 grades 明细，使"选课/取得学分"可从 grades 自洽复算。

    绩点目标值由 assessment.term_gpa 给出，因此这里的成绩只要满足
    「及格/不及格」的学分分布即可。
    """
    plan = {
        "2023101": [("课程A", 4, 75), ("课程B", 4, 75), ("课程C", 3, 75), ("课程D", 3, 75)],
        "2023102": [("课程A", 3, 75), ("课程B", 3, 75), ("课程C", 3, 75),
                    ("课程D", 3, 75), ("课程E", 3, 75)],
        "2023103": [("课程A", 5, 75), ("课程B", 5, 75), ("课程C", 5, 55), ("课程D", 5, 55)],
        "2023104": [("课程A", 5, 75), ("课程B", 5, 75), ("课程C", 5, 55), ("课程D", 5, 55)],
        "2023105": [("课程A", 5, 75), ("课程B", 5, 75), ("课程C", 5, 75), ("课程D", 5, 75)],
        "2023106": [("课程A", 5, 75), ("课程B", 5, 75), ("课程C", 5, 75), ("课程D", 5, 75)],
    }
    for sid, rows in plan.items():
        for course, credit, score in rows:
            conn.execute("INSERT INTO grades VALUES (?,?,?,?,?,?)",
                         (sid, TERM, course, credit, score, 0))
    # 2023003：有重修记录（一票否决项的靶点）
    conn.execute("INSERT INTO grades VALUES (?,?,?,?,?,?)",
                 ("2023003", "2024-2025-2", "宏观经济学", 3, 58, 1))
    conn.execute("INSERT INTO grades VALUES (?,?,?,?,?,?)",
                 ("2023003", TERM, "宏观经济学", 3, 72, 1))
    # 其余励志样本：给一份正常成绩单
    for sid in ("2023001", "2023002", "2023004", "2023005", "2023006", "2023007",
                "2023008"):
        for course, credit, score in (("课程A", 4, 85), ("课程B", 3, 88), ("课程C", 3, 79)):
            conn.execute("INSERT INTO grades VALUES (?,?,?,?,?,?)",
                         (sid, TERM, course, credit, score, 0))


SCHEMA = """
DROP TABLE IF EXISTS students;
DROP TABLE IF EXISTS grades;
DROP TABLE IF EXISTS assessment;
DROP TABLE IF EXISTS subsidy;
DROP TABLE IF EXISTS schedule;
DROP TABLE IF EXISTS tuition;
DROP TABLE IF EXISTS payment;
DROP TABLE IF EXISTS awards;
DROP TABLE IF EXISTS applications;
DROP TABLE IF EXISTS school_profile;
DROP TABLE IF EXISTS colleges;
DROP TABLE IF EXISTS admissions;
DROP TABLE IF EXISTS campus_places;
DROP TABLE IF EXISTS library_loan;
DROP TABLE IF EXISTS campus_card;

CREATE TABLE students (
    student_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    college      TEXT NOT NULL,
    major        TEXT NOT NULL,
    grade        TEXT NOT NULL,
    counselor    TEXT NOT NULL,
    is_graduate  INTEGER NOT NULL DEFAULT 0,
    study_years  INTEGER NOT NULL DEFAULT 1,
    status       TEXT NOT NULL DEFAULT '在籍'
);
CREATE TABLE grades (
    student_id  TEXT NOT NULL,
    term        TEXT NOT NULL,
    course      TEXT NOT NULL,
    credits     REAL NOT NULL,
    score       REAL NOT NULL,
    is_retake   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE assessment (
    student_id        TEXT NOT NULL,
    term              TEXT NOT NULL,
    moral_score       REAL,          -- 思想道德素质分
    composite_score   REAL,          -- 综合素质测评得分
    weighted_avg      REAL,          -- 加权平均成绩
    rank_learning_pct REAL,          -- 学习排名百分位
    rank_composite_pct REAL,         -- 综测排名百分位
    enrolled_credits  REAL,          -- 选课学分（学业警示输入）
    earned_credits    REAL,          -- 取得学分（学业警示输入）
    term_gpa          REAL           -- 学期平均学分绩点（学业警示输入）
);
CREATE TABLE subsidy (
    student_id       TEXT PRIMARY KEY,
    difficulty_level TEXT NOT NULL,          -- 特殊困难 | 困难 | 一般困难 | 未认定
    academic_year    TEXT,
    valid_from       TEXT,
    valid_to         TEXT
);
CREATE TABLE schedule (
    student_id TEXT NOT NULL,
    date       TEXT NOT NULL,
    course     TEXT NOT NULL,
    time       TEXT NOT NULL,
    room       TEXT NOT NULL
);
CREATE TABLE tuition (
    student_id   TEXT NOT NULL,
    academic_year TEXT NOT NULL,
    tuition_fee  REAL NOT NULL,
    dorm_fee     REAL NOT NULL
);
CREATE TABLE payment (
    student_id    TEXT PRIMARY KEY,
    tuition_state TEXT NOT NULL,
    dorm_state    TEXT NOT NULL
);
CREATE TABLE awards (
    student_id    TEXT NOT NULL,
    academic_year TEXT NOT NULL,
    award_name    TEXT NOT NULL,
    amount        REAL
);
CREATE TABLE applications (
    application_id TEXT PRIMARY KEY,
    student_id     TEXT NOT NULL,
    type           TEXT NOT NULL,
    materials      TEXT,
    created_at     TEXT NOT NULL,
    state          TEXT NOT NULL DEFAULT 'submitted'
);

-- ── 校情与招生（公开数据 · 2026-09 扩充）────────────────────
CREATE TABLE school_profile (
    name         TEXT PRIMARY KEY,
    founded_year INTEGER NOT NULL,
    motto        TEXT,
    level        TEXT,
    campuses     TEXT,
    intro        TEXT
);
CREATE TABLE colleges (
    college_code TEXT PRIMARY KEY,
    college_name TEXT NOT NULL,
    campus       TEXT NOT NULL,
    founded_year INTEGER,
    majors       TEXT,              -- 顿号分隔
    office       TEXT,
    intro        TEXT
);
CREATE TABLE admissions (
    year       INTEGER NOT NULL,
    province   TEXT    NOT NULL,
    category   TEXT    NOT NULL,    -- 物理类 / 历史类
    college    TEXT    NOT NULL,
    major      TEXT    NOT NULL,
    batch      TEXT    NOT NULL,
    min_score  INTEGER NOT NULL,
    avg_score  INTEGER NOT NULL,
    min_rank   INTEGER,
    plan_count INTEGER
);
CREATE TABLE campus_places (
    place_id    TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,      -- 教学楼 / 实验楼 / 图书馆 / 体育场馆 / 文化景点 …
    campus      TEXT NOT NULL,
    location    TEXT,
    open_hours  TEXT,
    reservation TEXT,
    intro       TEXT
);
-- ── 个人业务数据（需身份，走 personal_query 通路）───────────
CREATE TABLE library_loan (
    student_id  TEXT NOT NULL,
    book_title  TEXT NOT NULL,
    borrow_date TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    renew_count INTEGER NOT NULL DEFAULT 0,
    state       TEXT NOT NULL DEFAULT '在借'   -- 在借 / 已归还 / 已超期
);
CREATE TABLE campus_card (
    student_id    TEXT PRIMARY KEY,
    card_no       TEXT NOT NULL,
    balance       REAL NOT NULL,
    state         TEXT NOT NULL DEFAULT '正常',  -- 正常 / 已挂失 / 已冻结
    daily_limit   REAL,
    last_used_at  TEXT
);
"""


def build(db_path: Path = DB_PATH) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)

    for sid, name, college, major, grade, counselor, is_grad, study_years in STUDENTS:
        conn.execute("INSERT INTO students VALUES (?,?,?,?,?,?,?,?,?)",
                     (sid, name, college, major, grade, counselor, is_grad,
                      study_years, "在籍"))

    for sid, *_ in STUDENTS:
        moral, comp, weighted, rl, rc, enrolled, earned, gpa = _assessment(sid)
        conn.execute("INSERT INTO assessment VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (sid, TERM, moral, comp, weighted, rl, rc, enrolled, earned, gpa))

    for sid, *_ in STUDENTS:
        sub = _subsidy(sid)
        if sub:
            conn.execute("INSERT INTO subsidy VALUES (?,?,?,?,?)",
                         (sid, sub[0], sub[1], sub[2], sub[3]))

    for sid, *_ in STUDENTS:
        for year, name, amount in _awards(sid):
            conn.execute("INSERT INTO awards VALUES (?,?,?,?)", (sid, year, name, amount))

    for sid, *_ in STUDENTS:
        conn.execute("INSERT INTO tuition VALUES (?,?,?,?)", (sid, *_tuition(sid)))
        ts, ds = _payment(sid)
        conn.execute("INSERT INTO payment VALUES (?,?,?)", (sid, ts, ds))

    for sid, *_ in STUDENTS:
        for row in _schedule(sid):
            conn.execute("INSERT INTO schedule VALUES (?,?,?,?,?)", (sid, *row))

    for row in GRADE_ROWS:
        conn.execute("INSERT INTO grades VALUES (?,?,?,?,?,?)", row)
    _reflex_grades(conn)

    # ── 校情与招生 ──────────────────────────────────────────
    conn.execute("INSERT INTO school_profile VALUES (?,?,?,?,?,?)", SCHOOL_PROFILE)
    for row in COLLEGES:
        conn.execute("INSERT INTO colleges VALUES (?,?,?,?,?,?,?)", row)
    for row in ADMISSIONS:
        conn.execute("INSERT INTO admissions VALUES (?,?,?,?,?,?,?,?,?,?)", row)
    for row in CAMPUS_PLACES:
        conn.execute("INSERT INTO campus_places VALUES (?,?,?,?,?,?,?,?)", row)
    for row in LIBRARY_LOANS:
        conn.execute("INSERT INTO library_loan VALUES (?,?,?,?,?,?)", row)
    for row in CAMPUS_CARDS:
        conn.execute("INSERT INTO campus_card VALUES (?,?,?,?,?,?)", row)

    conn.commit()
    conn.close()
    return db_path


def summarize(db_path: Path = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    q = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    print(f"✅ mock 数据库已生成：{db_path}")
    print(f"   students={q('SELECT COUNT(*) FROM students')}  "
          f"assessment={q('SELECT COUNT(*) FROM assessment')}  "
          f"grades={q('SELECT COUNT(*) FROM grades')}  "
          f"subsidy={q('SELECT COUNT(*) FROM subsidy')}  "
          f"awards={q('SELECT COUNT(*) FROM awards')}  "
          f"payment={q('SELECT COUNT(*) FROM payment')}")
    print(f"   colleges={q('SELECT COUNT(*) FROM colleges')}  "
          f"majors={_TOTAL_MAJORS}  "
          f"admissions={q('SELECT COUNT(*) FROM admissions')}  "
          f"places={q('SELECT COUNT(*) FROM campus_places')}  "
          f"library_loan={q('SELECT COUNT(*) FROM library_loan')}  "
          f"campus_card={q('SELECT COUNT(*) FROM campus_card')}")
    print(f"   学期：{TERM}")
    conn.close()


if __name__ == "__main__":
    summarize(build())
