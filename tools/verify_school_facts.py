#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_school_facts.py · 校情库一致性校验（**机器查，不靠人眼**）

为什么需要它
------------
2026-09-29 用户实测反馈「校情数据库的答案存在大量错误」。逐条核下来，错误
分两类：

  A. **数据自相矛盾** —— 例如借阅行「已续借 2 次」却把应还日期写成
     「借出 + 30 天」，把续借的 30 天吞了；
  B. **数据与制度原文对不上** —— 例如场所开放时间漏抄《图书馆管理办法》第五条
     的「周三 14:00—17:00 不开放」。

两类都不是"看代码能看出来"的，只有**拿制度原文当基准逐字段比**才查得出来。
本脚本就是这个基准的落地：改一次数据跑一次，`--strict` 下有任何一条不过就
退出码 1（可挂进 CI）。

用法：
  python yxy-agent/tools/verify_school_facts.py
  python yxy-agent/tools/verify_school_facts.py --strict
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "campus.db"

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ══════════════════════════════════════════════════════════════
# 基准常量：一律**抄自 方案/知识库/*.md 的条文**，注明出处。
# ⚠ 改制度就要改这里 —— 但改了以后本脚本会立刻在别处报错，
#   这正是"把口径钉死"想要的效果。
# ══════════════════════════════════════════════════════════════

# 《某大学图书馆管理办法》第八条（本科生）、第九条（续借）
LOAN_DAYS = 30          # 第八条：本科生借期 30 天
RENEW_DAYS = 15         # 第九条：每次续借 15 天
RENEW_MAX = 2           # 第九条：每册可续借 2 次

# 《某大学校园一卡通管理办法》第十条
CARD_DAILY_LIMIT = 200.0   # 单日累计超过 200 元须输密码

# 《某大学图书馆管理办法》第四条 / 第五条：场馆开放时间必须出现的字串
REQUIRED_SUBSTRINGS: dict[str, tuple[str, str]] = {
    # 场所名 → (必须包含的开放时间片段, 出处)
    "图书馆（新城校区馆）": (
        "7:30—22:30", "《图书馆管理办法》第四条"),
    "图书馆（北山校区图书室）": (
        "8:00—21:00", "《图书馆管理办法》第四条"),
    "校医院": (
        "9:00—12:00、15:00—17:00", "《医疗保障与校医院就诊管理办法》第四条"),
    "田径场": ("6:00—22:00", "《体育场馆管理办法》第四条"),
    "体育馆（综合馆）": ("8:00—21:30", "《体育场馆管理办法》第四条"),
    "游泳馆": ("10:00—21:00", "《体育场馆管理办法》第四条"),
    "网球场": ("8:00—21:00", "《体育场馆管理办法》第四条"),
    "健身房": ("10:00—21:30", "《体育场馆管理办法》第四条"),
    "篮球场 / 排球场（室外）": ("6:30—22:00", "《体育场馆管理办法》第四条"),
    "快递服务中心": ("7:30—21:00", "《后勤服务与设施报修管理办法》第十七条"),
    "快递驿站（北山校区）": ("8:00—20:00", "《后勤服务与设施报修管理办法》第十七条"),
}

#: 图书馆两馆必须写明周三内务整理时段（《图书馆管理办法》第五条）
WEDNESDAY_CLOSED = "周三"

#: 制度列了但我们**必须录全**的场所清单（《体育场馆管理办法》第二条）
REQUIRED_PLACES = ["体育馆（综合馆）", "田径场", "游泳馆", "网球场", "健身房"]

_CAMPUSES = {"新城校区", "北山校区"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="有任何一条不过即以退出码 1 结束（CI 用）")
    args = ap.parse_args()

    if not DB.exists():
        print(f"✗ 找不到数据库：{DB}（先跑 data/build_mock_db.py）")
        return 2

    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    errs: list[str] = []

    def bad(tag: str, msg: str) -> None:
        errs.append(f"[{tag}] {msg}")

    # ── 1. school_profile 的学院数/专业数必须等于 colleges 实际 ──────────
    prof = conn.execute("SELECT * FROM school_profile LIMIT 1").fetchone()
    colleges = conn.execute(
        "SELECT college_code,college_name,campus,majors,office FROM colleges").fetchall()
    n_col = len(colleges)
    majors: list[str] = []
    for c in colleges:
        majors += [m for m in (c["majors"] or "").split("、") if m]
    if prof:
        m = re.search(r"(\d+)\s*个学院", prof["intro"])
        if not m:
            bad("school_profile", "简介里没有「N 个学院」，无法机器校验")
        elif int(m.group(1)) != n_col:
            bad("school_profile",
                f"简介写 {m.group(1)} 个学院，colleges 实际 {n_col} 个")
        # 两种写法都要认：「31 个本科专业」和「本科专业 31 个」
        m = (re.search(r"(\d+)\s*个本科专业", prof["intro"])
             or re.search(r"本科专业\s*(\d+)\s*个", prof["intro"]))
        if not m:
            bad("school_profile", "简介里没有「N 个本科专业」，无法机器校验")
        elif int(m.group(1)) != len(majors):
            bad("school_profile",
                f"简介写 {m.group(1)} 个专业，colleges 实际 {len(majors)} 个")

    # ── 2. admissions 的专业→学院归属必须与 colleges 一致 ────────────────
    major2col = {m: c["college_name"] for c in colleges
                 for m in (c["majors"] or "").split("、") if m}
    for r in conn.execute("SELECT DISTINCT college,major FROM admissions"):
        if r["major"] not in major2col:
            bad("admissions", f"专业「{r['major']}」不在 colleges 的专业清单里")
        elif major2col[r["major"]] != r["college"]:
            bad("admissions",
                f"「{r['major']}」在 colleges 里属 {major2col[r['major']]}，"
                f"在 admissions 里却写 {r['college']}")

    # ── 3. library_loan：应还 = 借出 + 借期 + 续借；状态与"当前"自洽 ────
    #    "当前"取 campus_card 最晚使用时间的日期部分（两张表同一时间基准）
    latest = conn.execute("SELECT MAX(last_used_at) FROM campus_card").fetchone()[0]
    today = date.fromisoformat(str(latest)[:10])
    for r in conn.execute("SELECT * FROM library_loan"):
        n = r["renew_count"]
        if n > RENEW_MAX:
            bad("library_loan", f"{r['book_title']}：续借 {n} 次，超过制度上限 {RENEW_MAX}")
            continue
        due = date.fromisoformat(r["borrow_date"]) + timedelta(
            days=LOAN_DAYS + RENEW_DAYS * n)
        if r["due_date"] != due.isoformat():
            bad("library_loan",
                f"{r['book_title']}：续借 {n} 次，制度应还 = 借期 {LOAN_DAYS}"
                f" + 续借 {RENEW_DAYS}×{n} = {due.isoformat()}，"
                f"实际写 {r['due_date']}")
        want = "已超期" if due < today else "在借"
        if r["state"] != want:
            bad("library_loan",
                f"{r['book_title']}：应还 {r['due_date']}，"
                f"{'早' if due < today else '不早'}于当前 {today.isoformat()}，"
                f"状态应为「{want}」，实际「{r['state']}」")

    # ── 4. campus_card：单日限额必须与制度一致 ──────────────────────────
    for r in conn.execute("SELECT * FROM campus_card"):
        if float(r["daily_limit"]) != CARD_DAILY_LIMIT:
            bad("campus_card",
                f"{r['card_no']}：单日限额 {r['daily_limit']}，"
                f"制度（《一卡通管理办法》第十条）应为 {CARD_DAILY_LIMIT}")
    # 卡号形如 C+学号，别写成两张表对不上
    for r in conn.execute("SELECT * FROM campus_card"):
        if r["card_no"] != "C" + r["student_id"]:
            bad("campus_card", f"{r['student_id']}：卡号 {r['card_no']} 与学号不匹配")

    # ── 5. campus_places：校区枚举 + 制度要求录全的场所 + 开放时间片段 ──
    places = {r["name"]: r for r in conn.execute("SELECT * FROM campus_places")}
    for name, r in places.items():
        if r["campus"] not in _CAMPUSES:
            bad("campus_places", f"{name}：校区「{r['campus']}」不在 {_CAMPUSES}")
    for name in REQUIRED_PLACES:
        if name not in places:
            bad("campus_places", f"制度列出的「{name}」未录入场所表")
    for name, (frag, src) in REQUIRED_SUBSTRINGS.items():
        if name not in places:
            continue
        hours = places[name]["open_hours"] or ""
        if frag not in hours:
            bad("campus_places",
                f"{name}：开放时间「{hours}」不含 {src} 规定的「{frag}」")
    # 图书馆两馆必须写明周三内务整理
    for name, r in places.items():
        if r["category"] == "图书馆" and WEDNESDAY_CLOSED not in (r["open_hours"] or ""):
            bad("campus_places",
                f"{name}：未写明《图书馆管理办法》第五条的周三内务整理时段")

    # ── 6. 场所简介**只要开口列举了入住单位，就必须列全** ───────────────
    #    防的就是"北山书院简介说住着文学院与外国语学院，艺术学院却也登记在这里"。
    #    ⚠ 只在简介**确实在做列举**时才校验 —— 明理楼简介只说"本科课程主要
    #    教学楼"，没列入住学院，那是"没写"不是"写错"，不该报错。
    all_college_names = [c["college_name"] for c in colleges]
    for p in places.values():
        intro = p["intro"] or ""
        if "办公" not in intro:
            continue
        listed = [n for n in all_college_names if n in intro]
        if not listed:
            continue
        for c in colleges:
            office = (c["office"] or "").strip()
            if p["name"] and p["name"] in office and c["college_name"] not in listed:
                bad("campus_places",
                    f"「{p['name']}」简介写明入驻 {listed}，但 "
                    f"{c['college_name']} 的办公地点也登记在这里（{office}）"
                    f"—— 两种说法自相矛盾")

    # ── 汇总 ────────────────────────────────────────────────────────────
    conn.close()
    if errs:
        print(f"✗ 校情库一致性校验：{len(errs)} 处不一致\n")
        for e in errs:
            print("  " + e)
        print(f"\n数据时间基准（campus_card 最晚使用）：{today.isoformat()}")
        return 1
    print("✅ 校情库一致性校验：全部通过")
    print(f"   colleges={n_col}  majors={len(majors)}  places={len(places)}  "
          f"时间基准={today.isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
