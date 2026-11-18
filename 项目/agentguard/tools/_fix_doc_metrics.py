#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_fix_doc_metrics.py · 按 `doc_metrics` 门禁的**复算口径**修正文档数字。

⚠ 原则（项目长期约定第 20 条）：**改文档，不改门禁、不开豁免**。
  门禁从随包原始 JSON 复算；文档与它对不上就是文档错了。

⚠ 按字节改（各文档行尾不一致，逐个探测）；⚠ 单独成文件。
"""
from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                          # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "dist" / "AgentGuard-审核包"

REPS: dict[str, list[tuple[str, str]]] = {
    # 13/15 = 86.6667%，不是 80.0%
    "01-作品介绍文档.md": [("13 / 15 = 80.0%", "13 / 15 = 86.7%")],
    "02-结论与证据链.md": [("13 / 15 = 80.0%", "13 / 15 = 86.7%")],
    "09-视频脚本与分镜.md": [("13 / 15 = 80.0%", "13 / 15 = 86.7%")],
    "05-已知局限与诚实披露.md": [
        ("applicable_dr = 12/12", "applicable_dr = 13/13"),
        ("dr = 12/15", "dr = 13/15"),
    ],
    "06-故障注入清单.md": [
        ("applicable_dr = 13/14", "applicable_dr = 13/13"),
    ],
    # 一次性探针产物不随包 → 引用改成"未随包"的自述
    "RAG指标口径与证据.md": [] if False else [
        ("runs/c-kbprobe-det.json", "语料剥离探针（一次性产物，**未随包**）"),
    ],
}


def main() -> int:
    for name, reps in REPS.items():
        p = PKG / name
        if not p.is_file():
            print(f"  跳过（不存在）：{name}")
            continue
        b = p.read_bytes().decode("utf-8")
        E = "\r\n" if b.count("\r\n") else "\n"
        n = 0
        for old, new in reps:
            o, c = old.replace("\n", E), new.replace("\n", E)
            if o in b:
                b = b.replace(o, c)
                n += 1
            else:
                print(f"  未命中[{name}]: {old[:44]}")
        p.write_bytes(b.encode("utf-8"))
        print(f"  {name}: {n}/{len(reps)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
