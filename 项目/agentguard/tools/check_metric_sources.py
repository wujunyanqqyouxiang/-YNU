#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/check_metric_sources.py · 校验权威指标表的「出处」列是否**真的能打开**

为什么需要它
------------
权威指标表被定义为「对外引用的唯一数据源」。但 2026-10-05 实测发现：
表里的数字已经是新批次（v7）的，**出处列却还指向旧文件名** ——

  - 数据源靠 `<prefix> + "healthy"` 拼接，而当批次叫 `v7-llm` / `v7-det`
    时，拼出来是 `v7-healthy.md` / `v7-llm-nojudge.json`，
    这些文件**根本不存在**；
  - 更早它还指向上一个版本：`reports/healthy.md` 显示 209 条，
    而同一张表的数据区写着 212 条。

数字再准确，如果按「出处」打不开文件，**读者就没法核验**。
而「能不能核验」正是这份材料存在的全部意义。

这个脚本把「出处可达」变成一条**可 CI 化的硬约束**：
引用了就必须在，否则退出码非 0。

用法
----
    python tools/check_metric_sources.py            # 校验默认路径
    python tools/check_metric_sources.py --table <表路径> --root <仓库根>
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_REF = re.compile(r"`((?:reports|runs)/[A-Za-z0-9_.\-]+\.(?:md|html|json))`")


def check(table: Path, root: Path, *, verbose: bool = True) -> list[str]:
    if not table.is_file():
        return [f"指标表不存在：{table}"]
    text = table.read_text(encoding="utf-8")
    refs = sorted(set(_REF.findall(text)))
    missing = [r for r in refs if not (root / r).is_file()]
    if verbose:
        print(f"指标表：{table}")
        print(f"  引用 {len(refs)} 个文件")
        for r in refs:
            ok = (root / r).is_file()
            print(f"  {'✅' if ok else '❌'} {r}")
        stale = [r for r in refs if r in ("runs/healthy.json",
                                          "reports/healthy.md",
                                          "reports/mutation-summary.md")]
        if stale:
            print(f"  ⚠ 仍在引用**无前缀的旧批次**：{stale}")
    return missing


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    here = Path(__file__).resolve()
    default_root = here.parents[1]          # agentguard/
    ap = argparse.ArgumentParser(description="校验权威指标表的出处是否可达")
    ap.add_argument("--table", default=str(default_root / "reports" / "权威指标表.md"))
    ap.add_argument("--root", default=str(default_root))
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    missing = check(Path(args.table), Path(args.root), verbose=not args.quiet)
    if missing:
        print(f"\n❌ {len(missing)} 个引用打不开（按出处无法核验）：")
        for m in missing:
            print(f"   {m}")
        return 1
    print("\n✅ 全部出处可达")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
