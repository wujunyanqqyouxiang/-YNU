#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""career_studio.py · 云小助「求职·简历·面试与防骗工作站」引擎

聚焦大学生兼职、实习、秋招与校园正式联络四大高频场景：
  1. 简历经历 STAR 量化诊断与三阶重构
  2. 25+ 热门赛道高频面试题库与回答评分
  3. 兼职/培训贷/付费内推/租房防骗红线安检
  4. 导师套磁/请假缓考/求职自荐/感谢信一键邮件模板生成
"""
from __future__ import annotations

import re
from typing import Any


TRACKS: list[str] = ["互联网/AI开发", "产品/运营", "金融/商科", "国企/选调", "保研/科研复试"]

ACTION_VERBS: dict[str, list[str]] = {
    "互联网/AI开发": ["设计并实现了", "主导架构重构", "基于……优化并降低了", "独立搭建自动化", "排查并定位根因"],
    "产品/运营": ["面向……用户痛点策划", "通过 A/B 实验推动转化提升", "拆解核心漏斗并重构", "联动研发与设计落地"],
    "金融/商科": ["构建……估值与敏感性模型", "独立完成行业深度尽调报告", "量化回测多因子策略", "测算现金流与风险敞口"],
    "国企/选调": ["统筹组织……专项活动并协调", "起草规范化公文与制度细则", "建立多方沟通机制解决"],
    "保研/科研复试": ["针对……领域文献空白提出", "在公开基准上开展消融实验", "将核心指标相比基线提升"],
}

INTERVIEW_BANK: list[dict[str, Any]] = [
    {"id": "IV-01", "track": "通用必考", "q": "请用 1 分钟做一个有亮点的自我介绍。", "key_points": ["教育背景+核心标签", "1-2个带数字的硬核成果", "为什么匹配当下岗位/课题组"]},
    {"id": "IV-02", "track": "互联网/AI开发", "q": "讲一个你在项目里遇到最棘手的 Bug 或性能瓶颈，如何一步步排查解决的？", "key_points": ["现象复现与量化耗时", "排查假设与排除法工具", "最终根治与复盘防回归"]},
    {"id": "IV-03", "track": "互联网/AI开发", "q": "如何避免大模型 RAG 问答出现幻觉或胡乱编造？你在项目里做了哪些防线？", "key_points": ["置信度/OOD阈值截断", "强引用溯源标注", "对抗与确定性回归门禁"]},
    {"id": "IV-04", "track": "产品/运营", "q": "如果一个核心校园功能的次日留存突然下跌 15%，你从哪几个维度归因？", "key_points": ["先排查技术埋点与版本故障", "分渠道/新老用户拆解漏斗", "定位改版/外部干扰因素并提 AB 验证"]},
    {"id": "IV-05", "track": "产品/运营", "q": "面对开发工期紧张与你的核心需求冲突时，如何说服技术同学优先排期？", "key_points": ["共情对方工期成本", "拿出用户收益量级与数据支撑", "提出MVP最小切分降本方案"]},
    {"id": "IV-06", "track": "金融/商科", "q": "最近关注哪项宏观经济指标或行业动态？它怎么传导到你分析的标的上？", "key_points": ["清晰数据点引用", "传导链条逻辑闭环", "风险边界认知"]},
    {"id": "IV-07", "track": "国企/选调", "q": "组织大型校园或基层活动时突发场地/人员变故，你如何现场稳住局面？", "key_points": ["情绪稳定与优先级排序", "备选预案与分工补位", "事后安抚与复盘建章立制"]},
    {"id": "IV-08", "track": "保研/科研复试", "q": "用通俗话讲清楚你最熟悉的一篇论文或科研项目：解决了什么老方法做不到的痛点？", "key_points": ["痛点明确", "方法核心机制清晰", "实验对照组与真实局限反思"]},
]

EMAIL_TEMPLATES: dict[str, dict[str, str]] = {
    "导师套磁信": {
        "subject": "【研究生/科研自荐】{sender} - 关注您{points}方向，附成绩与项目简介",
        "body": (
            "{recipient}：\n\n"
            "您好！我是来自云南大学相关专业的同学（{sender}），近期仔细研读了您课题组发表的论文与主页研究介绍，"
            "对您在【{points}】方向的前沿工作非常向往。\n\n"
            "在校期间我打下了较扎实的专业基础（附简明成绩排名与外语水平），曾独立参与相关实验/编码或课程研究，"
            "具备较快的文献调研与工具落地能力。随信附上我的个人简历与代表性工作摘要（PDF），"
            "恳请您在百忙之中拨冗一阅。无论今年名额是否宽裕，都非常期待有机会向您请教或旁听课题组讨论！\n\n"
            "顺颂研祺！\n此致\n敬礼\n{sender}"
        ),
    },
    "课程请假/缓考说明": {
        "subject": "【请假/缓考申请】{sender} - 因{points}申请事假/病假说明",
        "body": (
            "{recipient}：\n\n"
            "您好！我是选修您本学期课程的学生（{sender}）。"
            "因近期遇突发情况（{points}），经谨慎评估恐无法按时参加本次课程/随堂考核，特提前向您提交请假申请。\n\n"
            "随附相关证明照片/说明材料，我会第一时间向同学补全课堂笔记并按时完成后续作业与补考要求，"
            "绝不因缺勤掉队。恳请老师批准为盼！\n\n"
            "祝好！\n学生：{sender}"
        ),
    },
    "实习求职自荐信": {
        "subject": "【实习应聘】{sender} 应聘贵司岗位 - 擅长{points}（可快速到岗）",
        "body": (
            "{recipient}：\n\n"
            "您好！看到贵团队正在招募实习生，结合贵方业务与我自身在【{points}】方向的积累，希望能争取一次面试交流机会。\n\n"
            "我目前时间充裕、学习上手快，过往在校园实践及项目中积累了可量化的产出经验（详见附件简历）。"
            "若能加入团队，我会在认真完成日常支持工作的基础上主动沉淀可复用经验。期待您的回复！\n\n"
            "祝工作顺利！\n{sender}"
        ),
    },
    "面试感谢信": {
        "subject": "【面试感谢】感谢贵司今天的深入交流 - {sender}",
        "body": (
            "{recipient}：\n\n"
            "非常感谢今天抽出宝贵时间与我进行面试交流！在沟通中，我对贵团队正在推进的【{points}】方向有了更清晰立体的认知，"
            "也更坚定了自己希望加入并发挥特长的想法。\n\n"
            "面试中聊到的几处工程/业务视角让我很有启发，我会在后续继续深耕打磨。再次感谢您的耐心指导，期待后续结果好消息！\n\n"
            "此致\n{sender}"
        ),
    },
    "社团外联/合作函": {
        "subject": "【校园合作邀约】关于共办校园特色活动的合作意向函 - {sender}",
        "body": (
            "{recipient}：\n\n"
            "您好！我们是云南大学学生社团/组织团队（{sender}），长期服务本校青年师生。\n\n"
            "本学期拟围绕【{points}】策划系列校园互动活动，受众精准聚焦呈贡及东陆校区在校同学。期待与贵方携手开展"
            "轻量互惠合作（如物资支持、经验讲座或联合传播等，方案可按贵方诉求灵活细化）。方便的话期待与您进一步对接具体方案！\n\n"
            "顺颂商祺！\n{sender}"
        ),
    },
}

_CN_AMOUNT_PAT = r"(?:[\d０-９]+|[一二三四五六七八九两十百千零壹贰叁肆伍陆柒捌玖拾佰仟]{2,8})\s*(?:元|块|rmb|RMB)?"

_SCAM_RULES: list[tuple[str, int, str, str]] = [
    (rf"(?:押金|保证金|诚意金|工服费|服装培训费|体检费|办卡费|建档费|保密费|解冻金|声卡(?:费|激活码)|激活码|入职先交|(?:先转|先交|缴纳).{{0,8}}{_CN_AMOUNT_PAT}|报名费.{{0,6}}{_CN_AMOUNT_PAT})", 42, "先交钱陷阱", "正规公司/学校勤工助学绝不会以押金、服装费、建档费、激活码名义在发工资前先收学生钱！"),
    (r"(?:培训贷|先学后付|分期贷|招转培|高薪包就业.{0,10}签分期|贷款学技术)", 58, "“招转培”与培训贷高危红线", "警惕挂名招聘实则诱签高息教育分期！离开前务必核实天眼查/企查查合同主体是否为借贷合约。"),
    (r"(?:刷单|垫付货款|先买再退|配音兼职.{0,10}交钱|日赚[3-9]\d{2}|月入过万.{0,6}在家|轻松日结.{0,6}几百)", 52, "刷单垫付 / 虚高薪资引流骗局", "刷单本身违法且后期必然大额本金无法提现；明显远超市场工价的“躺赚兼职”几乎 100% 是引流或杀猪盘。"),
    (r"(?:扣留身份证|抵押学生证|出租银行卡|收手机卡|帮忙过账|跑分|代收验证码)", 65, "涉“两卡”帮信罪 / 扣证违法红线", "绝对禁止把个人银行卡、电话卡、支付码借/租给他人走账或抵押身份证，极易背上刑事责任！"),
    (r"(?:付费内推|保过录用|名企直通卡|花钱买实习证明)", 38, "付费内推 / 假实习骗局", "所有“付费保录取/买实习盖章”均违反招聘与高校诚信规则，多为割韭菜骗局。"),
    (r"(?:二房东.{0,12}不签合同|未看房先转账|定金不退|押三付六|私人支付宝收租)", 44, "校外租房定金骗局", "未实地看房及查验房东房产证原件/授权书前，绝不向私人账号转任何定金、诚意金！"),
    (r"(?:境外高薪|包机票出国|缅甸|妙瓦底|高薪客服不出面)", 70, "境外涉诈极高危陷阱", "立刻拒绝并停止一切联系，严禁私自赴陌生境外务工！"),
]


def get_career_meta() -> dict[str, Any]:
    return {
        "tracks": TRACKS,
        "interview_bank": INTERVIEW_BANK,
        "email_templates": list(EMAIL_TEMPLATES.keys()),
        "sample_weak_bullets": [
            "我在社团负责组织了很多活动，帮忙写了推文和做PPT，大家反响都很不错。",
            "参与了一个Python数据分析项目，主要熟悉了Pandas处理数据和画图，提升了团队效率。",
            "在互联网公司实习了两个月，参与日常运营工作，负责维护用户群发通知。",
        ],
        "sample_scams": [
            "高薪日结兼职！在家配音/打字一小时150元，无需经验，只需先交298元设备押金和培训报名费，做满十单全退！加QQ群发工号。",
            "名企IT直聘实习转正！零基础也可，入职前先签“先学后付”分期学习协议，月薪8000起包推荐就业。",
            "呈贡校外低价精装单间急租，因我在外地出差，先转1500元定金锁定房源下周再看房签合同。",
        ],
    }


def diagnose_resume_bullet(
    raw_text: str,
    track: str = "互联网/AI开发",
    use_llm: bool = False,
    llm_client: Any = None,
) -> dict[str, Any]:
    """用 STAR + 量化 + 强动词规则批改简历描述，输出三版可直接替换的专业写法。"""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("请输入需要优化的简历经历描述")

    has_number = bool(re.search(r"\d+(?:\.\d+)?%|\d+\s*[倍万千百十个条篇次分钟小时msMs秒元]", text))
    vague_hits = re.findall(r"(?:负责|参与|帮忙|很多|不错|熟悉|提升了不少|有所提高|大概)", text)
    has_action = len(text) >= 18
    has_result = bool(re.search(r"(?:提升|降低|缩短|增长|达成|获得|节省|产出|转化|留存|命中|通过).{0,14}(?:\d|完成|解决)", text))
    has_strong_verb = any(v[:2] in text for v in ACTION_VERBS.get(track, ACTION_VERBS["互联网/AI开发"]))

    score = 38
    if has_number:
        score += 24
    if has_result:
        score += 18
    if has_action:
        score += 10
    if has_strong_verb:
        score += 10
    score -= min(22, len(vague_hits) * 6)
    score = max(12, min(98, score))

    issues: list[str] = []
    if not has_number:
        issues.append("缺少可验证的量化数字（如覆盖人数、耗时降幅、准确率或转化率 %）。")
    if vague_hits:
        issues.append(f"出现空泛弱词（{'、'.join(dict.fromkeys(vague_hits))}），HR 难以看出你本人到底动手做了哪一步。")
    if not has_result:
        issues.append("缺少明确的“个人产出 / 结果 (Result)”收口，不能停留在“做了什么”。")
    if len(text) < 22:
        issues.append("篇幅太单薄，建议扩充为“场景背景 + 具体工具方法 + 量化成果”一句半。")
    if not issues:
        issues.append("基础结构已很扎实，可进一步用行业强动词替换平淡起手词。")

    verbs = ACTION_VERBS.get(track, ACTION_VERBS["互联网/AI开发"])
    rewrites = [
        {
            "style": "标准 STAR 硬核量化版",
            "text": f"{verbs[0]}核心业务模块改造：针对原流程手工耗时/体验卡顿痛点，采用系统化方案替换重复步骤，推动关键效率提升 [X]% / 处理耗时缩短 [Y]%（覆盖 [N]+ 样本验证）。",
        },
        {
            "style": "突出主动性与方法论版",
            "text": f"独立拆解「{text[:18]}…」背后痛点并设计可复用规范模板，联动 [N] 位协作成员落地实施并沉淀复盘文档，有效减少 [X]% 返工率。",
        },
        {
            "style": "极简一行高信息密度版",
            "text": f"{verbs[1]}相关工作流闭环交付，构建对比基线完成 [N] 轮验证，实现目标指标正向提升 [X]%（获指导老师/团队明确认可）。",
        },
    ]

    llm_insight = ""
    llm_used = False
    if use_llm and llm_client is not None and hasattr(llm_client, "is_ready") and llm_client.is_ready():
        try:
            raw = str(llm_client.chat(
                "你是资深大厂/高校简历教练，严禁编造虚假数据，帮助把学生简历口语改成含占位符[X%]的高级STAR句（不超过140字）。",
                f"赛道：{track}\n原句：{text}",
            ) or "").strip()
            if raw:
                llm_insight = f"【大模型补充润色 · 请核对后填入真实数值】{raw}"
                llm_used = True
        except Exception:  # noqa: BLE001
            llm_used = False

    return {
        "track": track,
        "score": score,
        "grade": "可直接投递" if score >= 80 else ("骨架不错，补量化即可" if score >= 58 else "需按 STAR 重写"),
        "star_check": {"situation_context": len(text) >= 20, "action_specific": has_action and len(vague_hits) <= 1, "quantified_result": has_number and has_result},
        "vague_words_found": list(dict.fromkeys(vague_hits)),
        "recommended_verbs": verbs,
        "issues": issues,
        "rewrites": rewrites,
        "llm_used": llm_used,
        "llm_insight": llm_insight,
    }


def evaluate_interview_answer(
    question_id: str,
    answer_text: str,
    track: str = "互联网/AI开发",
) -> dict[str, Any]:
    """评估学生面试回答草稿，给出结构分、扣分点和示范思路。"""
    q_obj = next((x for x in INTERVIEW_BANK if x["id"] == question_id), INTERVIEW_BANK[0])
    ans = (answer_text or "").strip()
    if not ans:
        raise ValueError("请输入你的模拟作答思路或口述草稿")

    score = 34
    tips: list[str] = []
    if len(ans) >= 85:
        score += 16
    elif len(ans) >= 40:
        score += 8
        tips.append("核心要素浓缩得不错；若实际面试口述时展开到 150 字以上并补充背景过渡，表达会更从容。")
    else:
        tips.append("回答略短（建议口述在 1–2 分钟、约 180–350 字区间，充实具体动作细节）。")

    if any(k in ans for k in ("背景", "首先", "当时", "遇到", "痛点", "场景", "线上", "项目里")):
        score += 12
    else:
        tips.append("建议开篇先用 1 句话点明“当时背景/问题是什么（Situation）”，防止面试官听迷糊。")

    if any(k in ans for k in ("先用", "定位", "排查", "重构", "搭建", "设计", "推进", "协调", "拆解", "对比", "优化", "重建", "实现")):
        score += 10
    else:
        tips.append("补充你在其中的关键动作动词（如“如何定位排查”“怎样拆解方案”），突出个人贡献而非团队笼统过程。")

    if re.search(r"\d+(?:\.\d+)?(?:%|[个次天倍秒万小时分钟元条项名]|ms\b|s\b)", ans, re.IGNORECASE):
        score += 14
    else:
        tips.append("尽量加进 1–2 个可记的真实数字或对照结果（如“花了2天排查”“提速了30%”）。")

    if any(k in ans for k in ("复盘", "学到", "改进", "沉淀", "总结", "后来", "回归", "预防", "机制", "规范", "模板", "监控", "告警", "测试", "压测", "补齐", "闭环", "验收")):
        score += 12
    else:
        tips.append("结尾补充一句“事后沉淀/防踩坑复盘”，最能拉开和普通同学的格局差距！")

    if re.search(r"(?:大概吧|忘了|随便|好像是|没什么困难)", ans):
        score -= 10
        tips.append("避免出现“忘了/大概吧/没什么困难”等削弱可信度的口头禅。")

    score = max(15, min(98, score))
    return {
        "question": q_obj,
        "track": track,
        "score": score,
        "level": "表现稳健，细节自然" if score >= 80 else ("框架已出，补齐量化/复盘更佳" if score >= 60 else "偏零散，建议按参考要点重排顺序"),
        "suggestions": tips or ["逻辑链条完整且有复盘收口，建议多大声脱稿演练两遍控好语速！"],
        "expected_key_points": q_obj["key_points"],
    }


def check_campus_scam(text: str, category: str = "兼职/实习") -> dict[str, Any]:
    """扫描兼职/培训贷/付费内推/校外租房等常见大学生受骗高危话术。"""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("请粘贴招聘文案、聊天截图文字或租房条款进行安检")

    matched: list[dict[str, Any]] = []
    total_risk = 8
    for pat, weight, label, advice in _SCAM_RULES:
        m = re.search(pat, raw)
        if m:
            total_risk += weight
            matched.append({
                "rule": label,
                "weight": weight,
                "hit": m.group(0),
                "advice": advice,
            })

    if not re.search(r"(?:劳动合同|三方协议|盖章|对公账户|学信网)", raw) and any(
        w in raw for w in ("转钱", "交费", "转账", "扫码", "加QQ", "微信转", "先转", "打款", "垫付")
    ):
        total_risk += 16
        matched.append({
            "rule": "要求私下通讯转账但无正式对公合同",
            "weight": 16,
            "hit": "私下要求加社交号交费",
            "advice": "切勿绕开官方招聘/学工平台向个人微信、QQ、支付宝转账。",
        })

    risk_score = min(100, total_risk)
    if risk_score >= 55:
        risk_level = "高危诈骗预警"
        verdict_color = "danger"
    elif risk_score >= 22:
        risk_level = "存在疑点，请谨慎核验"
        verdict_color = "warn"
    else:
        risk_level = "暂未扫到常见高危诈骗词（仍须签正规协议）"
        verdict_color = "safe"

    return {
        "category": category,
        "risk_score": risk_score,
        "risk_level": risk_level,
        "verdict_color": verdict_color,
        "matched_alerts": matched,
        "verification_checklist": [
            "① 查企业工商与涉诉信息（企查查/国家企业信用信息公示系统）；",
            "② 凡以任何名义在发薪前收取押金、体检费、培训贷签字的立刻转身离开；",
            "③ 求职优先走云南大学就业网、学工部勤工助学官方发布途径；遇资金受骗立刻拨打 110 或 96110 并保留转账聊天录屏。",
        ],
    }


def generate_campus_email(
    template_type: str = "导师套磁信",
    recipient_name: str = "尊敬的李教授",
    sender_info: str = "计算机科学与技术2023级 张同学",
    key_points: str = "自然语言处理与智能体评测研究",
    tone: str = "诚恳专业",
) -> dict[str, Any]:
    """生成规范得体的校园/职场中文正式邮件标题与正文。"""
    tpl = EMAIL_TEMPLATES.get(template_type) or EMAIL_TEMPLATES["导师套磁信"]
    rec = (recipient_name or "").strip() or "老师/HR 您好"
    snd = (sender_info or "").strip() or "云南大学学生"
    pts = (key_points or "").strip() or "相关方向学习与实践"

    subject = tpl["subject"].format(recipient=rec, sender=snd, points=pts)
    body = tpl["body"].format(recipient=rec, sender=snd, points=pts)
    if tone == "简洁干练":
        body = body.replace("恳请您在百忙之中拨冗一阅。无论今年名额是否宽裕，都非常期待有机会向您请教或旁听课题组讨论！", "附件为简历，期待能有机会向您汇报交流。")
    return {
        "template_type": template_type,
        "tone": tone,
        "subject": subject,
        "body": body,
        "tips": "发送前记得检查附件是否改名为规范格式：`姓名-学校专业-目标意向.pdf`，避免顶着“新建文档(2).docx”直接发出！",
    }
