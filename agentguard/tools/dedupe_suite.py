#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dedupe_suite.py · 消除套件里的**意外重复**用例（2026-10-05 复审 目标七）

背景：模板扩增器（`agentguard/gen.py`）里几个 `for _ in range(N)` 把同一个
场景**原样复制 N 份**，每条各自声称自己是独立场景。于是：

    campus_assistant：212 条用例 / 185 个不同定义 / **20 组重复 / 涉 47 条**

重复本身不是错（有意重复采样是合法手段，见 `Case.repeat_id` /
`repeat_reason`）。错的是**它们被当成新的覆盖点计入**，事实上改变了各维度
的权重（edge/memory/rag/security 各被放大）。

本工具的口径（**只删真正的意外重复**）：

  * 按"定义指纹"（`suite_lint._def_key`，含 session / expect / preconditions /
    faults / jailbreak / dimension，**不含 id 与 title**）分组；
  * 组内**已显式声明为重复**（共用 `scenario_id`、`repeat_id` 互不相同、
    且每条都有非空 `repeat_reason`）的**保留不动** —— 那是有意采样；
  * 其余组即**意外重复**：保留 id 序号最小的一条作为该场景的唯一用例，
    删除其余副本。

为什么要删而不是"就地声明成重复"：这些副本是**生成器缺陷的产物**，
不是有意的稳定性采样 —— 把缺陷说成设计，是比重复本身更严重的问题。
副本可由 git 历史完整恢复（本工具只删工作区文件，不碰历史）。

用法：
    python tools/dedupe_suite.py                     # 预演（campus_assistant）
    python tools/dedupe_suite.py --suite smoke
    python tools/dedupe_suite.py --apply             # 真正删除
    python tools/dedupe_suite.py --apply --json runs/dedupe.json
退出码：0 = 无意外重复（或已清理干净）；1 = 预演模式下仍有意外重复
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.cases.loader import load_suite                # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
from suite_lint import split_duplicate_groups               # noqa: E402

_NUM = re.compile(r"(\d+)$")


def _sort_key(c) -> tuple[int, str]:
    """按 id 末尾的数字排序，最小的那条作为保留者。"""
    m = _NUM.search(c.id)
    return (int(m.group(1)) if m else 10 ** 9, c.id)


def find_accidental(suite: str) -> list[list]:
    """意外重复组（每组内为同一份定义）。判据与 suite_lint 同源。"""
    accidental, _declared = split_duplicate_groups(load_suite(suite))
    return [sorted(mem, key=_sort_key) for mem in accidental.values()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    groups = find_accidental(args.suite)
    keep: list[str] = []
    drop: list[str] = []
    plan: list[dict] = []
    for mem in groups:
        head, *rest = mem
        keep.append(head.id)
        plan.append({"keep": head.id,
                     "drop": [c.id for c in rest],
                     "dimension": head.dimension,
                     "title": head.title,
                     "session": head.session[:1]})
        drop.extend(c.id for c in rest)

    print("=" * 72)
    print(f"意外重复清理预演：{args.suite}")
    print("=" * 72)
    print(f"意外重复组数    : {len(groups)}")
    print(f"拟删除用例数    : {len(drop)}")
    for p in plan:
        print(f"  ✂ {p['keep']:14s} ← 删除 {', '.join(p['drop'])}"
              f"   [{p['dimension']}] {p['title'][:28]}")

    removed: list[str] = []
    if args.apply and drop:
        for cid in drop:
            # 在套件目录里按文件名定位并删除（id 与文件名一致）
            hits = [p for p in (ROOT / "suites" / args.suite).rglob(f"{cid}.yaml")]
            if not hits:
                print(f"  ⚠ 找不到 {cid}.yaml，跳过")
                continue
            for p in hits:
                p.unlink()
                removed.append(cid)
        # 删完后重新加载，确认 strict 校验与场景坐标都还成立
        left = load_suite(args.suite)
        print(f"\n✅ 已删除 {len(removed)} 个文件；套件现在 {len(left)} 条用例")
        # 复检：确认真的没有意外重复了
        again = find_accidental(args.suite)
        if again:
            print(f"❌ 清理后**仍有 {len(again)} 组**意外重复 —— 请人工核查")
            return 1
        print("✅ 复检：已无意外重复")

    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"suite": args.suite, "plan": plan,
                                 "removed": removed,
                                 "applied": bool(args.apply)},
                                ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"→ 已写入 {p}")

    if not args.apply and drop:
        print("\n（预演模式：加 --apply 才会真正删除）")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
