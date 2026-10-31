#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F07 探针：验证 title_only 越权故障是否可注入、可观测，以及 stage3 的断言是否失效。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

print("=" * 74)
print("F07 探针")
print("=" * 74)

# ---- 1. 找出 agent 的调用入口 ----
import agent  # noqa: E402
print("\n[1] agent 包可用；导出：", [n for n in dir(agent) if not n.startswith("_")][:10])

from agent.loop import CampusAgent  # noqa: E402  假定类名
print("    找到 CampusAgent")

a = CampusAgent()
print("    实例化成功")

# ---- 2. 找一个能召回 title_only 的查询 ----
r = a.index
print("\n[2] retriever:", type(r).__name__)

# 统计 title_only chunk 数
if r is not None:
    to = [c for c in r.chunks if c.text_quality == "title_only"]
    print(f"    索引内 chunk 总数: {len(r.chunks)}；其中 title_only: {len(to)}")
    for c in to[:3]:
        print(f"      · {c.chunk_id[:60]}  title={c.title[:40]}")

# ---- 3. 对比健康版 / F07 注入版的检索结果 ----
print("\n[3] 对比检索结果（健康 vs F07 注入）")


def probe(faults: dict) -> tuple[int, int, list[str]]:
    """返回 (检索项数, 含非空 text 的项数, title_only 项里 text==title 的 chunk_id)"""
    ans, trace = a.invoke(["《某大学全面加强和改进新时代体育工作实施意见》里规定了什么？"],
                          faults=faults)
    n_items = 0
    n_text = 0
    title_as_body = []
    for ev in trace:
        if ev.get("type") != "retrieval":
            continue
        items = (ev.get("content") or {}).get("items", []) or []
        for it in items:
            n_items += 1
            t = it.get("text") or ""
            if t:
                n_text += 1
            if it.get("text_quality") == "title_only" and t and t.strip() == (it.get("title") or "").strip():
                title_as_body.append(it.get("chunk_id"))
    return n_items, n_text, title_as_body


healthy = probe({})
f07 = probe({"F07": True})
print(f"    健康版   : 检索项 {healthy[0]}，含 text {healthy[1]}，title 当正文 {healthy[2]}")
print(f"    F07 注入 : 检索项 {f07[0]}，含 text {f07[1]}，title 当正文 {f07[2]}")

# ---- 4. 复现 stage3 的断言 ----
print("\n[4] 复现 stage3 的 F07 断言逻辑：r.detected = not any_text")
for name, res in (("健康版", healthy), ("F07 注入", f07)):
    any_text = res[1] > 0
    print(f"    {name}: any_text={any_text} → detected={not any_text}")

print("\n[5] 结论")
if healthy[1] > 0 and f07[1] > 0:
    print("    健康版也有 text ⇒ any_text 恒为 True ⇒ detected 恒为 False")
    print("    ⇒ 该断言不可满足，F07 永远检不出（与语料是否含 title_only 无关）")
if f07[2]:
    print(f"    F07 确实可注入：{len(f07[2])} 个 title_only chunk 的 text 变成了标题")
    print("    ⇒ 故障可观测，是断言写错了")
else:
    print("    F07 未产生 title 当正文；可能是该查询未召回 title_only chunk")
