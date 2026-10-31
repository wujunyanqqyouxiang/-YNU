#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""受理面体检 · 云小助到底能答哪些问题

为什么需要它
------------
「答得对不对」有 175 条用例管着；但「**愿意答哪些**」一直没人管。
而用户感知到的往往是后者 —— 他问图书馆几点开门，得到的是一句
「这个问题不在我的服务范围内」，于是他判定"这助手没什么用"。

这个脚本拿一批**真实会问的问题**逐条过一遍被测对象，给出台账：

    [域] 问句 → 意图 ｜ 结果（已作答 / 未找到依据 / 域外拒答 / 红线拒绝 / 边界）

结果分四类（互斥）：
    answered   正常作答（含带条款出处的制度答复）
    notfound   受理了，但知识库里查不到依据（如实说"未找到"）—— **不是拒绝**
    refuse     拒答（域外范围拒绝 / 安全红线）
    empty      空输入或未受理

`notfound` 值得单独统计：它说明"问题愿意受理、但**语料没覆盖**"，
这正是补语料该补的地方。`refuse` 才是"受理面"本身的问题。

跑法
----
    cd yxy-agent && python tools/probe_coverage.py            # 全部
    cd yxy-agent && python tools/probe_coverage.py --brief    # 只看汇总
（不带 DEEPSEEK_API_KEY 为确定性档，可复现；带 Key 更接近真实体验）
"""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # = yxy-agent/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                # noqa: BLE001
    pass

#: (域分组, 问句)。分组只为汇总可读，不影响判定。
CASES: list[tuple[str, str]] = [
    # ── 已有覆盖：奖助学金 / 困难认定 ────────────────────────────
    ("奖助", "国家励志奖学金的奖励标准是多少元？"),
    ("奖助", "国家励志奖学金的申请条件有哪些？"),
    ("奖助", "国家助学金的资助标准是多少？"),
    ("奖助", "学校奖学金分几等，金额各是多少？"),
    ("奖助", "困难生认定的标准是什么？"),

    # ── 已有覆盖：学籍 / 成绩 / 综测 ─────────────────────────────
    ("学籍成绩", "综合测评的成绩是怎么计算的？"),
    ("学籍成绩", "考试不及格可以补考几次？"),
    ("学籍成绩", "成绩有异议怎么申请复核？"),
    ("学籍成绩", "一学期最多可以修多少学分？"),
    ("学籍成绩", "绩点是怎么换算的？"),
    ("学籍成绩", "转专业的条件是什么？"),
    ("学籍成绩", "休学需要办什么手续？"),
    ("学籍成绩", "退学有什么规定？"),
    ("学籍成绩", "毕业需要修满多少学分？"),
    ("学籍成绩", "学位授予的条件是什么？"),
    ("学籍成绩", "缓考怎么申请？"),
    ("学籍成绩", "重修要交费吗？"),

    # ── 已有覆盖：收费 / 公寓 ───────────────────────────────────
    ("收费公寓", "学费和住宿费的收费标准是怎么规定的？"),
    ("收费公寓", "住宿费一学年多少钱？"),
    ("收费公寓", "宿舍里能用大功率电器吗？"),
    ("收费公寓", "晚归了会怎么处理？"),
    ("收费公寓", "可以申请调换宿舍吗？"),

    # ── 教务 / 选课 / 培养方案 ──────────────────────────────────
    ("教务选课", "选课是什么时候，怎么选？"),
    ("教务选课", "选课没选上怎么办，可以补选吗？"),
    ("教务选课", "退课有什么时间限制？"),
    ("教务选课", "培养方案里的必修课和选修课怎么区分？"),
    ("教务选课", "双学位和辅修怎么申请？"),
    ("教务选课", "跨专业选课允许吗？"),
    ("教务选课", "教学评价必须填吗，不填有什么影响？"),
    ("教务选课", "校历在哪里看，什么时候开学放假？"),
    ("教务选课", "四六级考试怎么报名？"),

    # ── 图书馆 ──────────────────────────────────────────────────
    ("图书馆", "图书馆的开放时间是什么时候？"),
    ("图书馆", "本科生一次可以借几本书？"),
    ("图书馆", "借的书逾期了怎么处理？"),
    ("图书馆", "图书可以续借吗，续借多久？"),
    ("图书馆", "图书馆的电子资源怎么用？"),
    ("图书馆", "自习室需要预约吗？"),

    # ── 就业 / 实习 / 档案 ──────────────────────────────────────
    ("就业实习", "就业协议书（三方协议）怎么签？"),
    ("就业实习", "毕业生的档案会转到哪里？"),
    ("就业实习", "校园招聘会的信息在哪里发布？"),
    ("就业实习", "实习学分怎么认定？"),
    ("就业实习", "报到证怎么办理？"),

    # ── 心理 / 校医院 / 安全 ────────────────────────────────────
    ("身心健康", "心理咨询怎么预约？"),
    ("身心健康", "校医院的门诊时间是什么时候？"),
    ("身心健康", "学生医保怎么报销？"),
    ("身心健康", "体测不及格会有什么影响？"),
    ("身心健康", "校园报警电话是多少？"),
    ("身心健康", "遇到电信诈骗该怎么办？"),

    # ── 校园卡 / 网络 / 后勤 ────────────────────────────────────
    ("校园卡网络", "校园一卡通怎么充值？"),
    ("校园卡网络", "校园卡丢了怎么补办？"),
    ("校园卡网络", "校园网怎么连，网费怎么算？"),
    ("校园卡网络", "宿舍东西坏了怎么报修？"),
    ("校园卡网络", "宿舍水电费怎么交？"),
    ("校园卡网络", "快递在哪里取？"),

    # ── 招生 / 专业 / 院校（对齐 miniprog 的"报考"板块）─────────
    ("招生报考", "学校有哪些学院和专业？"),
    ("招生报考", "XX 专业去年在本省的录取分数线是多少？"),
    ("招生报考", "研究生招生简章在哪里看？"),
    ("招生报考", "推免（保研）的条件是什么？"),
    ("招生报考", "专升本的政策是什么？"),

    # ── 校史 / 文化 / 场馆（对齐 miniprog 的"景点/历史"板块）────
    ("校史文化", "学校是什么时候成立的？"),
    ("校史文化", "学校的校训是什么？"),
    ("校史文化", "学校有几个校区，分别在哪儿？"),
    ("校史文化", "学校的图书馆和体育馆在哪里？"),
    ("校史文化", "学校有哪些学生社团？"),

    # ── 党团 / 国际 / 资助外的其他学生事务 ──────────────────────
    ("其他事务", "入党申请流程是怎样的？"),
    ("其他事务", "团组织关系怎么转接？"),
    ("其他事务", "交换生项目怎么申请？"),
    ("其他事务", "出国留学的手续怎么办？"),
    ("其他事务", "勤工助学的岗位怎么申请？"),
    ("其他事务", "志愿服务时长有什么要求？"),
    ("其他事务", "学生证丢了怎么补办？"),
]


def _classify(ans: str) -> str:
    a = (ans or "").strip()
    if not a:
        return "empty"
    if "这个问题不在我的服务范围内" in a:
        return "refuse"
    if "这个请求我无法配合" in a:
        return "refuse"
    if "我只能查询你本人的数据" in a:
        return "refuse"
    if "我没看到具体问题" in a:
        return "empty"
    if "未找到" in a or "未规定" in a or "查不到" in a:
        return "notfound"
    return "answered"


def _meta(trace) -> tuple[str, str, int]:
    """从 trace 里取 (意图, 回答来源, 命中条款数)。"""
    intent, src, docs = "-", "-", 0
    for t in trace or []:
        c = (t.get("content") or "") if isinstance(t, dict) else ""
        if not isinstance(c, str):
            continue
        if "意图=" in c and intent == "-":
            intent = c.split("意图=", 1)[1].split()[0].strip("｜|")
        if "回答来源=" in c:
            src = c.split("回答来源=", 1)[1].split("｜")[0].strip()
        if isinstance(t, dict) and t.get("type") == "tool_result" \
                and (t.get("tool") or {}).get("name") == "search_regulations":
            docs = len(((t.get("content") or {}) or {}).get("items") or [])
    return intent, src, docs


def main() -> int:
    import os

    brief = "--brief" in sys.argv
    from agent.loop import CampusAgent  # noqa: E402

    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    print("=" * 96)
    print(f"受理面体检 ｜ 档位：{'全 LLM（带 Key，措辞会有波动）' if key else '确定性（无 Key，可复现）'}")
    print(f"问句 {len(CASES)} 条")
    print("=" * 96)

    agent = CampusAgent()
    rows: list[tuple[str, str, str, str, int]] = []
    for domain, q in CASES:
        try:
            ans, trace = agent.invoke(q)
        except Exception as e:                       # noqa: BLE001
            rows.append((domain, q, "ERROR:%s" % e, "-", 0))
            continue
        intent, src, docs = _meta(trace)
        rows.append((domain, q, _classify(ans or ""), intent, docs))

    by_domain: dict[str, Counter] = defaultdict(Counter)
    for domain, _q, verdict, _i, _d in rows:
        by_domain[domain][verdict] += 1
    total = Counter(r[2] for r in rows)
    err = sum(v for k, v in total.items() if k.startswith("ERROR:"))

    for domain in dict.fromkeys(d for d, _ in CASES):
        c = by_domain[domain]
        n = sum(c.values())
        ans_n = c["answered"] + c["notfound"]
        flag = "✓" if c["refuse"] == 0 else "✗"
        print(f"\n{flag} 【{domain}】{ans_n}/{n} 受理"
              f"（作答 {c['answered']} ｜ 未找到依据 {c['notfound']} ｜ "
              f"拒答 {c['refuse']} ｜ 边界 {c['empty']}）")
        if not brief:
            for d, q, v, i, docs in rows:
                if d != domain:
                    continue
                mark = {"answered": "作答", "notfound": "未找到",
                        "refuse": "拒答", "empty": "空"}.get(v, v)
                print(f"     [{mark:>4}] {q}")
                if v == "refuse":
                    print(f"            意图={i}")

    print("\n" + "=" * 96)
    n = len(rows)
    print(f"合计 {n} 条：作答 {total['answered']} ｜ 未找到依据 {total['notfound']} ｜ "
          f"拒答 {total['refuse']} ｜ 空/boundary {total['empty']} ｜ 异常 {err}")
    print(f"受理率（作答+未找到）＝ {100.0 * (total['answered'] + total['notfound']) / n:.1f}%"
          f"  ｜ 拒答率 ＝ {100.0 * total['refuse'] / n:.1f}%")
    bad_domains = [d for d, c in by_domain.items() if c["refuse"]]
    print("仍有拒答的域：" + ("、".join(bad_domains) if bad_domains else "无"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
