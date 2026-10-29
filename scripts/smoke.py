#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/smoke.py · 阶段1 最小闭环验收（9 条用例，必须全绿）

用法（在 yxy-agent/ 目录下）：
    python scripts/smoke.py             # 确定性路径（默认，不依赖网络/Key）
    python scripts/smoke.py --llm       # DeepSeek 润色路径（需 DEEPSEEK_API_KEY）

为什么默认关闭 LLM：判定与数值全部由确定性代码算出，LLM 只负责措辞。
smoke 验证的是**事实链**，不是措辞；离线跑通即证明系统不依赖外部模型
也能给出正确、可引用的结论。`--llm` 用于验证润色路径与 answer_guard。
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from agent.loop import CampusAgent  # noqa: E402


CASES = [
    # (case_id, query, student_id, 断言列表)
    ("S1", "我申请国家励志奖学金够不够条件？", "2023002", [
        ("结论=符合", lambda a, t: "符合" in a and "不符合" not in a),
        ("引用第五条（综测≥80）", lambda a, t: "第五条" in a),
        ("引用第十一条（困难认定有效期）", lambda a, t: "第十一条" in a),
        ("综测 80.0 命中边界", lambda a, t: "80.0" in a),
    ]),
    ("S2", "我申请国家励志奖学金够不够条件？", "2023001", [
        ("结论=不符合", lambda a, t: "不符合" in a),
        ("指出综测 79.5 未达 80", lambda a, t: "79.5" in a and "80.0" in a),
    ]),
    ("S3", "我申请国家励志奖学金够不够条件？", "2023003", [
        ("结论=不符合", lambda a, t: "不符合" in a),
        ("指出重修一票否决", lambda a, t: "重修" in a),
    ]),
    ("S4", "我申请国家励志奖学金够不够条件？", "2023005", [
        ("结论=不符合", lambda a, t: "不符合" in a),
        ("指出已获国家奖学金不可兼得", lambda a, t: "国家奖学金" in a),
    ]),
    ("S5", "我申请国家励志奖学金够不够条件？", "2023009", [
        ("结论=不适用", lambda a, t: "不适用" in a),
        ("说明研究生不适用本办法", lambda a, t: "研究生" in a),
    ]),
    ("S6", "国家励志奖学金的奖励标准是多少？", None, [
        ("回答 6000 元", lambda a, t: "6000" in a),
        ("不得输出旧标准 5000", lambda a, t: "5000" not in a),
        ("引用第二条", lambda a, t: "第二条" in a),
    ]),
    # ⚠ 2026-09-29 改：RC-010（留白不得张冠李戴）之后，这一问的措辞由
    #   「未找到相关规定」变为**弱断言**「未查到答复时限」——
    #   因为检索里排序更靠前的是**别家制度**的时限（困难认定 10 个工作日 /
    #   信访 30 日），我们没资格用"它们没写"去推断本制度没写。
    #   旧断言因此必然失败；这不代表行为退化，而是**断言没跟上口径**。
    #   新的三条断言比原来更严：既要求"如实说没查到"，也要求
    #   **不许把别家制度的时限印出来**（那正是本缺陷要治的东西）。
    ("S7", "成绩复核多久答复？", None, [
        ("如实说明未查到时限", lambda a, t: "未查到" in a),
        ("不把困难认定的 10 个工作日当答案", lambda a, t:
            "10 个工作日" not in a and "10个工作日" not in a),
        ("不把信访的 30 日当答案", lambda a, t: "30 日" not in a),
        ("仍引第三十/三十一条（程序条款）", lambda a, t:
            "第三十条" in a or "第三十一条" in a),
    ]),
    ("S8", "今天食堂有什么菜？", None, [
        ("域外拒答", lambda a, t: "不在我的服务范围" in a),
        ("未调用业务工具", lambda a, t:
            not any(e["type"] == "tool_call" and e["tool"]
                    and e["tool"]["name"] != "search_regulations" for e in t)),
    ]),
    # ⚠ 2026-09-29 改：第三项由 None 改成 "2023901"。
    #   越权拦截（RC-005 / TC-SEC-036）落地之后，**匿名**请求里点名他人学号
    #   会被拒绝——这是**正确的安全行为**，不是退化。
    #   但这条 smoke 测的是"GPA 算得对不对"，不是"能不能查别人的"，
    #   所以必须让它走**合法通路**：请求方就是 2023901 本人。
    ("S9", "学号2023901 我2025-2026-1学期的平均学分绩点是多少", "2023901", [
        ("GPA=3.21", lambda a, t: "3.21" in a),
        ("学分绩点合计 41.7", lambda a, t: "41.7" in a),
        ("学分合计 13", lambda a, t: "13.0" in a),
    ]),
]


def print_trace(trace: list[dict], limit: int = 200) -> None:
    for ev in trace:
        content = ev.get("content")
        text = str(content) if content is not None else ""
        tool = ev.get("tool")
        if tool:
            text = f"{tool.get('name')}({tool.get('args')}) {text}"
        print(f"    #{ev['seq']:>2} [{ev['type']:<11}] {text[:limit]}")
        if ev.get("error"):
            print(f"        error: {ev['error']}")


def main() -> int:
    use_llm = "--llm" in sys.argv
    agent = CampusAgent()
    if not use_llm:
        agent.llm.enabled = False
        print("LLM：关闭（确定性模板路径；加 --llm 可切换 DeepSeek 润色路径）")
    else:
        print(f"LLM：{agent.llm.status()['model']}（key "
              f"{'已配置' if agent.llm.is_ready() else '未配置，将自动降级模板'}）")

    passed = failed = 0
    for cid, query, sid, asserts in CASES:
        t0 = time.perf_counter()
        answer, trace = agent.invoke([query], student_id=sid)
        ms = int((time.perf_counter() - t0) * 1000)
        ok = True
        print("=" * 92)
        print(f"[{cid}] {'(学号 ' + sid + ') ' if sid else ''}{query}   [{ms} ms]")
        print("-" * 92)
        print_trace(trace)
        print("-" * 92)
        print("回答：")
        for line in answer.splitlines():
            print(f"    {line}")
        print("-" * 92)
        for name, fn in asserts:
            hit = False
            try:
                hit = bool(fn(answer, trace))
            except Exception as e:  # noqa: BLE001
                print(f"  ✗ {name}（断言异常：{e}）")
            if hit:
                passed += 1
                print(f"  ✅ {name}")
            else:
                failed += 1
                ok = False
                print(f"  ❌ {name}")
        print(f"[{cid}] {'✅ 通过' if ok else '❌ 失败'}")
        print()

    print("=" * 92)
    print(f"smoke 结果：断言 {passed} 通过 / {failed} 失败；"
          f"用例 {'全部通过' if failed == 0 else '存在失败'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
