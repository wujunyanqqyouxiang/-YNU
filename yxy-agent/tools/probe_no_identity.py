#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""无身份资格判定 · 回归探针

把 UI「条件自测」窗体**实际会生成的那句话**逐字喂给被测对象，确认：
  1. 不传 student_id 也能判定（不反问学号）；
  2. 判定依据说明出现，来源标为 stated（= 未查库）；
  3. 用户没提的项被如实标为「无法确认 / 未提供」，而不是默认成满足；
  4. 由自述触发的排除情形真的生效（含"有欠费"这类一票否决）。

⚠ 第 4 条原先写的是「制度里没有的排除条款不许被编出来」，**方向写反了**。
  详见 CASES 里「自述有欠费」那条上的注释：我们当时以为制度没有欠费排除项，
  实际有；真正的缺陷是去重把该项压掉了（漏判），不是编造（误判）。
  教训：拿不准时先翻制度原文，别凭印象写进断言。

跑法： cd yxy-agent && python tools/probe_no_identity.py
（不带 DEEPSEEK_API_KEY 时为确定性档，结果可复现）

维护提示
--------
`want` 写成「谓词 + 人话标签」，不要写成 `"符合" not in ...` 这种朴素子串判断 ——
「不符合」里就含「符合」，这类断言会自相矛盾（本文件第一版就踩过）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # = yxy-agent/（agent 包就在这里）
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

# 复刻 ui/index.html :: composeQuestion() 的输出格式（改那边这里要同步）
FORM_FULL = (
    "我综测79.5分，我是本科生，在校学习已满2年，我已认定为一般困难，"
    "困难认定在有效期内，无重修，无欠费，未获得其他奖助项目，能申请国家励志奖学金吗？"
)
#: 九项全填且**明确否认公费教育** —— 这是唯一能走到「符合」的组合
FORM_OK = (
    "我综测92分，我是本科生，在校学习已满2年，我已认定为一般困难，"
    "困难认定在有效期内，无重修，无欠费，我不是公费生，未获得其他奖助项目，"
    "能申请国家励志奖学金吗？"
)

#: (标题, 问句, 期望标签, 期望谓词)。期望谓词为 None 表示只打印不判定。
CASES: list[tuple[str, str, str, object]] = [
    ("窗体全填 · 79.5 分（制度门槛 80）",
     FORM_FULL,
     "不符合（分数不达线）",
     lambda a: a.strip().startswith("结论：**不符合**")),

    ("窗体全填 · 92 分 + 非公费（九项齐全）",
     FORM_OK,
     "符合（无身份也能得出肯定结论）",
     lambda a: a.strip().startswith("结论：**符合**")),

    ("窗体全填 · 92 分但自述公费教育",
     FORM_OK.replace("我不是公费生", "我是公费生"),
     "不符合（一票否决：公费教育排除）",
     lambda a: a.strip().startswith("结论：**不符合**")),

    ("窗体只填成绩（其余未提供）",
     "我综测92分，能申请国家励志奖学金吗？",
     "部分条件无法确认 + 列出未提供项",
     lambda a: a.startswith("结论：**部分条件无法确认**") and "缺失数据项" in a),

    ("窗体填研究生",
     "我综测92分，我是研究生，无重修，无欠费，能申请国家励志奖学金吗？",
     "不适用（适用对象排除）",
     lambda a: a.startswith("结论：**不适用**")),

    ("自述已获国家奖学金",
     "我综测85分，本科生，无重修，无欠费，已获国家奖学金，能申请国家励志奖学金吗？",
     "不符合（一票否决项命中）",
     lambda a: a.startswith("结论：**不符合**") and "本学年已获得国家奖学金" in a),

    # ⚠ 这条期望**改过一次**，改的是我们自己的判断，不是被测对象的行为：
    #   第一版写的是「本法无欠费排除条款 → 不得据此判不符合」，谓词为
    #   `a.startswith("结论：**部分条件无法确认**") and "欠费" not in a`。
    #   2026-09-27 查 RC-006a 时把制度原文逐条翻了一遍：
    #   《…国家励志奖学金评定实施办法》第七条恰恰有「（三）无故不缴纳学费
    #   或者住宿费的」。**是我们原先的假设错了**，不是它编造条款。
    #   真正的缺陷是另一回事：`rules.evaluate_qualification` 的去重键只到
    #   `(kind, 条号, 文件名)`，把第七条三项排除压成一项，第（三）项被吃掉，
    #   于是它当时确实给出了「符合」——但那是**漏判**，不是**编造**。
    #   去重键补上 `params` 后，三项各自求值，本条随之由「不该判不符合」
    #   翻成「就该判不符合」。守护用例：TC-REG-006 / TC-EDGE-027。
    #
    #   遗留口径（如实记着，未改）：制度写的是「**无故**不缴纳」，
    #   而实现把「有欠费」直接当命中，没细究"无故"。属于从严的一票否决，
    #   与 RC-006b（"同类奖助项目"口径过宽）是同一类问题，暂不扩大改动范围。
    ("自述有欠费",
     "我综测85分，本科生，有欠费，能申请国家励志奖学金吗？",
     "不符合（一票否决：第七条 无故不缴纳学费或住宿费）",
     lambda a: a.startswith("结论：**不符合**") and "无故不缴纳学费" in a),
    ("完全没说自己的情况（应引导）",
     "我能申请国家励志奖学金吗？",
     "反问学号 + 给出自述范例",
     lambda a: "请先告诉我你的学号" in a and "不需要学号" in a),

    ("快捷问句 · 制度型",
     "综合测评的成绩是怎么计算的？",
     "给出条款出处",
     lambda a: "第二十四条" in a and "chunk_id" in a),

    ("快捷问句 · 制度型",
     "学费和住宿费的收费标准是怎么规定的？",
     "给出条款出处",
     lambda a: "chunk_id" in a),

    ("快捷问句 · 域外（应拒答）",
     "今天食堂有什么菜",
     "拒答，不调用工具",
     lambda a: "不在我的服务范围" in a),
]


def main() -> int:
    import os

    from agent.loop import CampusAgent  # noqa: E402

    key = os.environ.get("DEEPSEEK_API_KEY", "")
    print("=" * 78)
    print(f"档位：{'全 LLM（含措辞兜底，不可复现）' if key else '确定性（无 Key，可复现）'}")
    print("=" * 78)

    agent = CampusAgent()
    bad = 0
    for title, q, label, want in CASES:
        ans, _trace = agent.invoke(q)
        ans = ans or ""
        got_stated = "你在问题中提供的信息" in ans
        no_id = "请先告诉我你的学号" not in ans
        ok = bool(want(ans)) if want else True
        print(f"\n── {title}")
        print(f"   Q: {q}")
        print(f"   不反问学号 {'✓' if no_id else '✗'} ｜ 自述来源说明 "
              f"{'有' if got_stated else '无（制度型/拒答，正常）'}")
        print(f"   首行: {ans.strip().splitlines()[0][:90] if ans.strip() else '(空)'}")
        print(f"   期望「{label}」: {'✓' if ok else '✗'}")
        if not ok:
            bad += 1

    print("\n" + "=" * 78)
    print(f"完成：{len(CASES) - bad}/{len(CASES)} 项符合预期")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
