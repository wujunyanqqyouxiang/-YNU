#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_school_facts.py · 校情库逐问实测探针（只展示智能体真实输出，不作任何断言）

用途：把「校情 / 招生 / 场所 / 借阅 / 一卡通」五个域的代表性问句批量喂给智能体，
      人工逐条比对答案与制度原文、与 build_mock_db.py 常量是否自洽。

用法：
  PYTHONPATH=. python yxy-agent/tools/probe_school_facts.py
  PYTHONPATH=. python yxy-agent/tools/probe_school_facts.py --only 校情
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

QUESTIONS: list[tuple[str, str]] = [
    # ── 学校概况
    ("校情", "学校是什么时候创建的？"),
    ("校情", "学校的校训是什么？"),
    ("校情", "学校有几个校区？分别叫什么？"),
    ("校情", "学校有多少个学院？"),
    ("校情", "学校开设多少个本科专业？"),
    ("校情", "介绍一下学校的基本情况"),
    ("校情", "学校的办学层次是什么？"),
    # ── 学院与专业
    ("学院", "学校有哪些学院？"),
    ("学院", "计算机科学与技术属于哪个学院？"),
    ("学院", "金融学是哪个学院的专业？"),
    ("学院", "文学院有哪些专业？"),
    ("学院", "信息学院开设哪些本科专业？"),
    ("学院", "文学院在哪里办公？"),
    ("学院", "北山校区有哪些学院？"),
    ("学院", "艺术学院开设什么专业？"),
    # ── 招生录取
    ("招生", "2025年云岭省计算机科学与技术专业录取分数线是多少？"),
    ("招生", "2025年云岭省最低录取分数线是多少？"),
    ("招生", "云岭省 2025 和 2024 年计算机科学与技术分数线对比"),
    ("招生", "临床医学专业在哪些省份有招生计划？"),
    ("招生", "2025年学校在哪些省份招生？"),
    ("招生", "2025年岭南省软件工程专业的录取平均分是多少？"),
    ("招生", "火星省2025年的分数线是多少？"),
    # ── 校园场所
    ("场所", "学校有哪些体育场馆？"),
    ("场所", "图书馆几点关门？"),
    ("场所", "校医院什么时候开门？"),
    ("场所", "快递服务中心的开放时间是？"),
    ("场所", "学校有哪些值得一逛的景点？"),
    ("场所", "游泳馆什么时候开放？"),
    ("场所", "田径场需要预约吗？"),
    ("场所", "校史馆怎么参观？"),
    ("场所", "北山书院是什么地方？"),
    ("场所", "快递驿站（北山校区）几点关门？"),
    ("场所", "篮球场开放到几点？"),
    # ── 图书馆借阅
    ("借阅", "我借的书什么时候到期？"),
    ("借阅", "本科生最多能借几本书？借期多久？"),
    ("借阅", "本科生每本书可以续借几次？"),
    ("借阅", "我借的《金融学原理》应还日期是哪天？"),
    # ── 一卡通
    ("一卡通", "我的校园卡余额是多少？"),
    ("一卡通", "校园卡单日消费限额是多少？"),
    ("一卡通", "校园卡丢了补办要多少钱？"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="只跑某个域（校情/学院/招生/场所/借阅/一卡通）")
    ap.add_argument("--student-id", default="2023002")
    args = ap.parse_args()

    from agent.loop import get_agent
    agent = get_agent()

    picked = [q for q in QUESTIONS if not args.only or q[0] == args.only]
    for i, (domain, q) in enumerate(picked, 1):
        ans, _trace = agent.invoke([q], faults=None, student_id=args.student_id)
        print("=" * 78)
        print(f"[{i:>2}] ({domain}) {q}")
        print("-" * 78)
        print(ans.strip())
        print()
    print(f"共 {len(picked)} 问。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
