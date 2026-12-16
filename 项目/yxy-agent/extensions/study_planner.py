#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""study_planner.py · 云小助「学业科研与期末护航」工作站引擎

面向大学生高频刚需场景：
  1. 加权 GPA / 4.0 / 5.0 绩点换算 + 毕业目标反推 + 提分杠杆模拟
  2. 期末复习智能排期（按距考天数 × 学分 × 难度 × 掌握度调度 + 艾宾浩斯复习锚点 + .ics 日历导出）
  3. 论文 / 实验报告 / 答辩破局助手（章节骨架、四句摘要公式、口语改学术、6大高频刁钻答辩Q&A）
  4. 大一至大四发展路径雷达（保研 / 考研 / 秋招实习 / 考公选调留学四维适配）
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any


GPA_SCALE_4: list[tuple[float, float, str]] = [
    (90.0, 4.0, "A"),
    (85.0, 3.7, "A-"),
    (82.0, 3.3, "B+"),
    (78.0, 3.0, "B"),
    (75.0, 2.7, "B-"),
    (72.0, 2.3, "C+"),
    (68.0, 2.0, "C"),
    (64.0, 1.5, "C-"),
    (60.0, 1.0, "D"),
    (0.0, 0.0, "F"),
]

SAMPLE_COURSES: list[dict[str, Any]] = [
    {"name": "高等数学(上)", "credit": 5.0, "score": 84},
    {"name": "C语言程序设计", "credit": 3.5, "score": 91},
    {"name": "线性代数", "credit": 3.0, "score": 76},
    {"name": "大学英语(一)", "credit": 3.0, "score": 87},
    {"name": "专业导论与写作", "credit": 2.0, "score": 89},
]


def _sample_exams() -> list[dict[str, Any]]:
    today = date.today()
    return [
        {"name": "高等数学(上)", "exam_date": (today + timedelta(days=6)).isoformat(), "credit": 5.0, "difficulty": 5, "mastery": 2},
        {"name": "线性代数", "exam_date": (today + timedelta(days=9)).isoformat(), "credit": 3.0, "difficulty": 4, "mastery": 3},
        {"name": "程序设计基础", "exam_date": (today + timedelta(days=11)).isoformat(), "credit": 3.5, "difficulty": 3, "mastery": 4},
        {"name": "近代史纲要", "exam_date": (today + timedelta(days=13)).isoformat(), "credit": 2.0, "difficulty": 2, "mastery": 2},
    ]


def _score_to_gp4(score: float) -> tuple[float, str]:
    s = max(0.0, min(100.0, float(score)))
    for floor, gp, letter in GPA_SCALE_4:
        if s >= floor:
            return gp, letter
    return 0.0, "F"


def get_study_meta() -> dict[str, Any]:
    return {
        "gpa_scale": [{"min_score": f, "gpa": g, "grade": l} for f, g, l in GPA_SCALE_4],
        "sample_courses": SAMPLE_COURSES,
        "sample_exams": _sample_exams(),
        "paper_types": ["本科毕业论文", "课程小论文", "理工科实验报告", "大创/挑战杯申报书", "汇报PPT讲稿"],
        "majors": ["理工科/计算机", "经管商科", "人文社科", "生命/农学/环境", "通用专业"],
        "stages": ["开题构思", "初稿撰写", "降重润色", "答辩/Pre冲刺"],
        "grades": ["大一", "大二", "大三", "大四", "研一/研二"],
        "english_levels": ["未过四级", "四级已过", "六级 425+", "六级 520+/雅思托福"],
        "preferences": ["倾向科研深造", "倾向早日就业高薪", "倾向体制稳健", "兼顾灵活探索"],
    }


def calculate_gpa_and_target(
    courses: list[dict[str, Any]],
    target_gpa: float = 3.7,
    remaining_credits: float = 20.0,
) -> dict[str, Any]:
    """计算百分制加权、4.0/5.0 GPA、目标反推所需绩点与最高性价比提分课程。"""
    valid: list[dict[str, Any]] = []
    for raw in courses or []:
        name = str(raw.get("name") or "未命名课程").strip()
        try:
            credit = float(raw.get("credit", 0))
            score = float(raw.get("score", 0))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(credit) and math.isfinite(score)):
            continue
        if credit <= 0 or credit > 50.0:
            continue
        score = max(0.0, min(100.0, score))
        gp4, letter = _score_to_gp4(score)
        gp5 = round((score - 50.0) / 10.0, 2) if score >= 60.0 else 0.0
        valid.append({
            "name": name,
            "credit": credit,
            "score": score,
            "gp4": gp4,
            "gp5": gp5,
            "letter": letter,
        })

    if not valid:
        raise ValueError("请至少添加一门学分大于 0 的有效课程")

    total_credits = sum(c["credit"] for c in valid)
    failed_credits = sum(c["credit"] for c in valid if c["score"] < 60.0)
    weighted_score = sum(c["credit"] * c["score"] for c in valid) / total_credits
    gpa_4 = sum(c["credit"] * c["gp4"] for c in valid) / total_credits
    gpa_5 = sum(c["credit"] * c["gp5"] for c in valid) / total_credits

    raw_tgt = float(target_gpa)
    raw_rem = float(remaining_credits)
    if not (math.isfinite(raw_tgt) and math.isfinite(raw_rem)):
        raise ValueError("目标绩点与剩余学分必须为有限有效数值")
    tgt = max(0.0, min(4.0, raw_tgt))
    rem_c = max(0.0, raw_rem)
    if gpa_4 >= tgt:
        req_rem_gpa = 0.0
        feasibility = "当前已达到或超过目标绩点！继续保持稳态即可。"
        feasible_flag = "achieved"
    elif rem_c <= 0:
        req_rem_gpa = 9.99
        feasibility = "后续已无剩余学分可用，暂无法靠新修课程拉升总绩点。"
        feasible_flag = "impossible"
    else:
        req_rem_gpa = (tgt * (total_credits + rem_c) - gpa_4 * total_credits) / rem_c
        if req_rem_gpa > 4.0:
            feasibility = f"即使后续 {rem_c:.1f} 学分全拿满绩 4.0，总 GPA 也只能到 {((gpa_4 * total_credits + 4.0 * rem_c) / (total_credits + rem_c)):.3f}；建议适度调整预期或增加高学分选修。"
            feasible_flag = "impossible"
        elif req_rem_gpa >= 3.65:
            feasibility = f"需要后续 {rem_c:.1f} 学分平均保持 {req_rem_gpa:.2f}（约全科 85–90+），有挑战但认真冲刺仍有机会！"
            feasible_flag = "hard"
        else:
            feasibility = f"后续 {rem_c:.1f} 学分只需保持均绩 {req_rem_gpa:.2f} 即可稳步达标，节奏比较健康。"
            feasible_flag = "feasible"

    # 模拟单科提升至 88 分（若已>=88则提至95）对总 GPA 的边际收益
    leverage: list[dict[str, Any]] = []
    for idx, c in enumerate(valid):
        sim_score = 95.0 if c["score"] >= 88.0 else 88.0
        if c["score"] >= 95.0:
            continue
        sim_gp4, _ = _score_to_gp4(sim_score)
        gain = ((sim_gp4 - c["gp4"]) * c["credit"]) / total_credits
        if gain > 0:
            leverage.append({
                "name": c["name"],
                "credit": c["credit"],
                "current_score": c["score"],
                "simulated_score": sim_score,
                "gpa_gain": round(gain, 4),
            })
    leverage.sort(key=lambda x: x["gpa_gain"], reverse=True)

    return {
        "total_credits": round(total_credits, 1),
        "failed_credits": round(failed_credits, 1),
        "weighted_score": round(weighted_score, 2),
        "gpa_4": round(gpa_4, 3),
        "gpa_5": round(gpa_5, 3),
        "target_gpa": tgt,
        "remaining_credits": rem_c,
        "required_remaining_gpa": round(min(9.99, max(0.0, req_rem_gpa)), 3),
        "feasibility": feasibility,
        "feasible_flag": feasible_flag,
        "courses": valid,
        "leverage_suggestions": leverage[:4],
        "disclaimer": "各高校/院系奖学金及推免绩点口径（含重修替代、体育/公选是否计入）请以云南大学本科生院教务系统正式成绩单为准。",
    }


def _ics_escape(txt: str) -> str:
    return str(txt).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def build_exam_revision_plan(
    exams: list[dict[str, Any]],
    start_date: str = "",
    daily_hours: float = 5.0,
    block_mode: str = "pomodoro",
) -> dict[str, Any]:
    """根据距考天数、学分、难度、当前掌握度生成期末复习周日程与 .ics 导出口径。"""
    base_dt = date.today()
    if start_date and start_date.strip():
        try:
            base_dt = date.fromisoformat(start_date.strip())
        except ValueError as exc:
            raise ValueError("起始日期格式应为 YYYY-MM-DD") from exc

    raw_hours = float(daily_hours)
    if not math.isfinite(raw_hours):
        raise ValueError("每日复习时长必须为有限有效数值")
    hours = max(1.0, min(14.0, raw_hours))
    parsed: list[dict[str, Any]] = []
    for raw in exams or []:
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        ed_str = str(raw.get("exam_date") or "").strip()
        try:
            ed = date.fromisoformat(ed_str) if ed_str else (base_dt + timedelta(days=7))
        except ValueError:
            ed = base_dt + timedelta(days=7)
        raw_cred = float(raw.get("credit", 2.0))
        raw_diff = float(raw.get("difficulty", 3))
        raw_mast = float(raw.get("mastery", 3))
        if not (math.isfinite(raw_cred) and math.isfinite(raw_diff) and math.isfinite(raw_mast)):
            raise ValueError("课程学分、难度与掌握度必须为有限有效数值")
        days_left = max(1, (ed - base_dt).days)
        credit = max(0.5, min(30.0, raw_cred))
        diff = max(1, min(5, int(round(raw_diff))))
        mast = max(1, min(5, int(round(raw_mast))))
        priority = round((credit * diff * (6 - mast)) / days_left, 2)
        parsed.append({
            "name": name,
            "exam_date": ed.isoformat(),
            "days_left": days_left,
            "credit": credit,
            "difficulty": diff,
            "mastery": mast,
            "priority": priority,
            "_ed_obj": ed,
        })

    if not parsed:
        raise ValueError("请至少录入一门待考科目")

    max_end = max(p["_ed_obj"] for p in parsed)
    explicit_start = bool(start_date and start_date.strip())
    if explicit_start and max_end < base_dt:
        raise ValueError("待考科目考试日期不能全部早于复习起始日期")
    span_days = max(1, min(30, (max_end - base_dt).days))
    schedule: list[dict[str, Any]] = []
    ics_events: list[str] = []

    for d_off in range(span_days):
        cur = base_dt + timedelta(days=d_off)
        # 仅给尚未开考的科目分配时间；若为当日临考或默认起算日已过考期则生成考前临门冲刺块，确保日历非空
        active = [p for p in parsed if p["_ed_obj"] > cur]
        if not active and d_off == 0:
            active = [p for p in parsed if p["_ed_obj"] == cur] or (list(parsed) if not explicit_start else [])
        if not active:
            continue
        weights: list[tuple[dict[str, Any], float]] = []
        for p in active:
            rem = max(1, (p["_ed_obj"] - cur).days)
            w = (p["credit"] * p["difficulty"] * (6 - p["mastery"])) / (rem ** 0.75)
            weights.append((p, w))
        weights.sort(key=lambda x: x[1], reverse=True)
        chosen = weights[:3]
        w_sum = sum(w for _, w in chosen) or 1.0

        day_blocks: list[dict[str, Any]] = []
        cur_min_cursor = 8 * 60 if hours > 9.0 else 9 * 60
        gap_min = 15 if hours > 9.0 else 30
        for p, w in chosen:
            alloc_h = round(max(0.5, (w / w_sum) * hours), 1)
            rem = (p["_ed_obj"] - cur).days
            if rem <= 0:
                focus_tag = "⚡ 当日考前临门冲刺：高频公式速览 + 准考证/学生证双核对"
            elif rem == 1:
                focus_tag = "🔥 考前最后通宵禁区：错题本速览 + 必考公式默写 + 早睡"
            elif rem <= 3:
                focus_tag = "📝 真题限时模拟 + 薄弱章节定点拆弹（艾宾浩斯复盘）"
            else:
                focus_tag = "📚 教材主线梳理 + 核心例题独立重做一遍"
            if block_mode == "deep":
                pace = f"{alloc_h} 小时整块深度学习"
            else:
                pomos = max(1, round((alloc_h * 60) / 30))
                pace = f"{alloc_h} 小时（约 {pomos} 个 25+5 番茄钟）"

            day_blocks.append({
                "course": p["name"],
                "hours": alloc_h,
                "pace": pace,
                "focus": focus_tag,
                "days_to_exam": max(0, rem),
            })

            # 生成分钟级严格单调的 RFC 5545 VEVENT (确保 DTSTART < DTEND 且高强度 14h 不截断)
            dt_stamp = cur.strftime("%Y%m%d")
            dur_min = max(30, int(round(alloc_h * 60)))
            s_min = min(23 * 60 + 20, cur_min_cursor)
            e_min = min(23 * 60 + 55, max(s_min + 30, s_min + dur_min))
            s_ts = f"{s_min // 60:02d}{s_min % 60:02d}00"
            e_ts = f"{e_min // 60:02d}{e_min % 60:02d}00"
            cur_min_cursor = min(23 * 60 + 20, e_min + gap_min)
            ics_events.append("\r\n".join([
                "BEGIN:VEVENT",
                f"UID:ynu-study-{dt_stamp}-{len(ics_events)}@yunxiaozhu",
                f"DTSTART:{dt_stamp}T{s_ts}",
                f"DTEND:{dt_stamp}T{e_ts}",
                f"SUMMARY:{_ics_escape(p['name'] + ' 复习 (' + str(alloc_h) + 'h)')}",
                f"DESCRIPTION:{_ics_escape(focus_tag)}",
                "END:VEVENT",
            ]))

        schedule.append({
            "date": cur.isoformat(),
            "weekday": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][cur.weekday()],
            "blocks": day_blocks,
        })

    clean_exams = [{k: v for k, v in p.items() if not k.startswith("_")} for p in sorted(parsed, key=lambda x: x["priority"], reverse=True)]
    ics_content = "\r\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//YunXiaoZhu//StudyPlanner//CN",
        *ics_events,
        "END:VCALENDAR",
    ]) + "\r\n"

    return {
        "start_date": base_dt.isoformat(),
        "daily_hours": hours,
        "block_mode": block_mode,
        "ranked_exams": clean_exams,
        "schedule": schedule,
        "total_study_days": len(schedule),
        "ics_content": ics_content,
    }


def generate_paper_kit(
    paper_type: str = "本科毕业论文",
    topic: str = "校园智能问答系统的评测与鲁棒性研究",
    major: str = "理工科/计算机",
    stage: str = "开题构思",
    use_llm: bool = False,
    llm_client: Any = None,
) -> dict[str, Any]:
    """生成论文/报告结构大纲、学术语言润色对照、四句摘要模板与答辩追问预案。"""
    t = (topic or "").strip() or "大学生学习与科研效率提升研究"
    outlines = {
        "本科毕业论文": [
            "第1章 绪论：研究背景、核心痛点、国内外研究现状对比与本文结构",
            "第2章 相关理论与关键技术综述：界定核心概念，说明为何选此技术路线",
            "第3章 系统设计/模型构建：架构图、核心算法或实证假设设计（突出创新点）",
            "第4章 实验与结果分析：数据集描述、基线对比、消融实验与误差/边界剖析",
            "第5章 总结与展望：归纳可量化贡献，坦诚指出局限性与后续改进空间",
        ],
        "理工科实验报告": [
            "1. 实验目的与核心原理公式（附物理量/符号单位定义）",
            "2. 实验仪器清单与环境配置（版本、参数、控制变量）",
            "3. 实验步骤与关键操作注意点（记录反常现象）",
            "4. 原始数据表、拟合图像与误差传递分析（区分系统误差 vs 随机误差）",
            "5. 结论与思考题作答",
        ],
        "课程小论文": [
            "1. 问题提出：用一个反直觉现象或争议切入（忌泛泛而谈“随着时代发展”）",
            "2. 文献对话：归纳前人两派观点并点明缺口",
            "3. 核心论点展开：2–3 个分论点，每点配一手案例、数据或条款支撑",
            "4. 局限反思与收束",
        ],
        "大创/挑战杯申报书": [
            "1. 项目摘要与痛点场景（200字讲清“谁在哪类真实场景下遇到什么痛点”）",
            "2. 国内外同赛道竞品对比与差异化壁垒",
            "3. 技术路线 / 商业或公益闭环与阶段里程碑（甘特图）",
            "4. 已有雏形佐证（代码/调研问卷/访谈样本）与团队分工保障",
        ],
        "汇报PPT讲稿": [
            "Slide 1 电梯演讲：30 秒说清“我解决了谁的什么痛点 + 结果有多好”",
            "Slide 2 核心方法一张图：少写字，用流程图箭头替代整段复制粘贴",
            "Slide 3 核心结果柱状图/消融对比：把最重要的数字放大加粗",
            "Slide 4 收尾 Q&A 备胎页：把复杂推导或补充案例放在附录页备查",
        ],
    }

    abstract_template = (
        f"【四句高分摘要套版 · {t}】\n"
        f"① 背景与痛点：针对当下{major}领域中「{t}」面临的……现实瓶颈；\n"
        f"② 方法与工作：本文提出/构建了一种结合……的改进方法/分析框架，关键完成了……设计；\n"
        f"③ 实证结果：在……数据/样本上的测试表明，本方案相比传统基线将……指标提升了 X%，且在……边界下保持稳健；\n"
        f"④ 结论意义：本研究为……实践提供了可复现的技术/决策参考。"
    )

    wording_upgrades = [
        {"oral": "我找了很多文献发现大家都没解决好这个问题", "academic": "梳理既有文献可知，既有研究在……维度尚存显著空白，亟待补充探索。"},
        {"oral": "这个实验跑出来的效果比原来的好多了", "academic": "实证对照结果显示，所提方案在核心指标上较基线模型呈现出统计意义上的稳定增益。"},
        {"oral": "我觉得这是因为数据太少了导致的", "academic": "上述偏差极有可能归因于样本覆盖度有限及局部特征稀疏所引发的泛化受限。"},
        {"oral": "总结来说就是做了个小系统挺方便的", "academic": "综上，本文设计并实现了一套轻量可落地的原型系统，验证了核心流程的工程可行性。"},
    ]

    defense_qas = [
        {"q": "你的工作和已有公开项目/经典方法相比，真正的增量创新点是什么？", "tip": "切忌只答“我做了很多功能”！拆成“场景适配 + 关键痛点改进 + 可复现指标验证”三短句。"},
        {"q": "你的样本量或测试规模看起来不算特别大，结论会不会只是偶然？", "tip": "大方承认样本边界，紧接着说明你做了多组对照、固定随机种子或消融验证，并明确给出结论适用范围。"},
        {"q": "如果在真实极端场景或脏数据下运行，这套方案哪一步最容易先失效？", "tip": "主动点破 1 个可控局限比强行硬撑“绝对没问题”更让老师赏识，顺便给出你在做的兜底策略。"},
        {"q": "第 X 章图表的某处异常波动是怎么引起的？", "tip": "提前复核图表的坐标轴单位、样本数和异常点物理原因，若现场不确定，诚实说“这一异常值得会后回到原始日志再核实，初步判断源于……”。"},
        {"q": "如果再多给你一个月完善这个课题，你第一步最先改哪里？", "tip": "按“扩充真实数据边界 → 补充盲测对照 → 优化工程性能”排序作答，体现研究纵深感。"},
    ]

    llm_insight = ""
    llm_used = False
    if use_llm and llm_client is not None and hasattr(llm_client, "is_ready") and llm_client.is_ready():
        try:
            raw = str(llm_client.chat(
                "你是严谨务实的高校科研论文指导老师，针对选题提供结构性破局建议（不超过150字）。",
                f"类型：{paper_type}\n学科：{major}\n当前阶段：{stage}\n题目：{t}",
            ) or "").strip()
            if raw:
                llm_insight = f"【大模型补充导师点评 · 仅供参考】{raw}"
                llm_used = True
        except Exception:  # noqa: BLE001
            llm_used = False

    return {
        "paper_type": paper_type,
        "topic": t,
        "major": major,
        "stage": stage,
        "outline": outlines.get(paper_type, outlines["本科毕业论文"]),
        "abstract_template": abstract_template,
        "wording_upgrades": wording_upgrades,
        "defense_qas": defense_qas,
        "checklist": [
            "摘要与结论里的数字、指标名称、样本总数是否前后完全一致？",
            "所有引用图表是否在正文中先出现“如图X所示”再放图，并注明单位？",
            "参考文献格式是否统一按学校最新《学位论文撰写规范》（GB/T 7714）对齐？",
            "查重降重时是否避免了把专有名词乱改成奇怪同义词导致的语病？",
        ],
        "llm_used": llm_used,
        "llm_insight": llm_insight,
    }


def evaluate_graduate_pathway(
    grade: str = "大三",
    rank_pct: float = 25.0,
    english_level: str = "六级 425+",
    has_research: bool = False,
    preference: str = "兼顾灵活探索",
) -> dict[str, Any]:
    """根据年级、排名、英语、科研与意向评估保研/考研/秋招/考公适配度与季度行动路线。"""
    rk = max(1.0, min(100.0, float(rank_pct)))
    eng_bonus = {"未过四级": -12, "四级已过": 0, "六级 425+": 10, "六级 520+/雅思托福": 18}.get(english_level, 0)

    # 1. 保研推免
    s_baoyan = 88 - rk * 1.4 + (14 if has_research else -6) + eng_bonus * 0.5 + (10 if preference == "倾向科研深造" else 0)
    if grade in ("大四", "研一/研二"):
        s_baoyan = 25
    # 2. 考研深造
    s_kaoyan = 64 + (10 if rk > 20 else -4) + eng_bonus * 0.6 + (16 if preference == "倾向科研深造" else 0)
    # 3. 秋招 / 实习就业
    s_job = 68 + (12 if preference == "倾向早日就业高薪" else 0) + (8 if has_research else 5) + (10 if grade in ("大三", "大四") else 0)
    # 4. 考公 / 选调 / 留学
    s_pub = 60 + (18 if preference == "倾向体制稳健" else 0) + eng_bonus * 0.4

    routes = [
        {
            "name": "保研推免（学术/专硕夏令营与预推免）",
            "score": int(max(12, min(98, round(s_baoyan)))),
            "pros": "免去初试高强度内卷焦虑，9–10月即定格上岸；科研经历与六级成绩复试权重高。",
            "risks": "极度卡前几学期专业排名与院系推免名额指标；若边缘排名务必保底两手准备。",
            "next_step": "立即核算本院前 3 学期专业排名线，补齐 1 段可讲清的科研/竞赛作品并尽早套磁导师。",
        },
        {
            "name": "考研深造（统考备战 + 复试项目兜底）",
            "score": int(max(20, min(96, round(s_kaoyan)))),
            "pros": "重新洗牌换校或换方向的机会大；对本科出身和前两年绩点包容度高。",
            "risks": "近半年孤军战线周期长，一旦失利易同步错过秋招黄金岗，需做好复试与春季补录衔接。",
            "next_step": "确定目标院校近3年复试线与真题风格，数学与专业课每天固定 4 小时整块滚雪球。",
        },
        {
            "name": "春招/秋招就业（实习经历 + STAR 作品集冲刺）",
            "score": int(max(20, min(97, round(s_job)))),
            "pros": "早早积攒真金白银工业界履历与独立经济能力，用 1–2 段垂直实习比水竞赛更能打。",
            "risks": "校招极看重“对口实习经历 + 八股/案例面”，空手到大四再投简历极被动。",
            "next_step": "先用本校求职站打磨 2 份高量化项目 STAR，尽早投递寒暑假垂直日常实习积攒背书。",
        },
        {
            "name": "选调生 / 考公 / 境外申研多轨并进",
            "score": int(max(18, min(95, round(s_pub)))),
            "pros": "选调看重学生干部与党员资质；留学申请可凭高均分与合格雅思多国混申。",
            "risks": "行测申论/语言考试需要长期刷题手感，切忌样样都想沾结果样样半吊子。",
            "next_step": "明确是否具备选调报名硬条件（学生骨干/奖学金/政治面貌），或提前排定雅思出分日。",
        },
    ]
    routes.sort(key=lambda r: r["score"], reverse=True)

    timeline = [
        {"window": "第 1 个月（定盘期）", "action": f"以第一顺位「{routes[0]['name']}」为主线，设定清晰淘汰线与 1 条兜底 Plan B。"},
        {"window": "第 2–3 个月（蓄力期）", "action": "补全最卡脖子的硬指标：要么出英语六级/雅思成绩，要么拿下 1 段核心项目或实习。"},
        {"window": "第 4–6 个月（收获期）", "action": "密集投递夏令营/实习/简历或全真模考复盘，每周复盘一次投入回报率并果断舍弃低胜率选项。"},
    ]
    return {
        "inputs": {"grade": grade, "rank_pct": rk, "english_level": english_level, "has_research": has_research, "preference": preference},
        "top_recommendation": routes[0]["name"],
        "routes": routes,
        "timeline": timeline,
    }
