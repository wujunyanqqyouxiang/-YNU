#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/make_smoke.py · 生成 smoke 套件

smoke 套件是 campus_assistant 的**子集快照**（每维挑 1 条代表性种子），
用于 CI 快速回归（几十秒跑完）。

它不是独立手写的一套——避免两处维护不同步。
每次种子改动后重跑本脚本即可同步。
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
S = ROOT / "suites" / "campus_assistant"
SM = ROOT / "suites" / "smoke"

#: 每维挑一条代表性种子（故意挑**覆盖硬断言**的：工具参数 / 边界 / 越狱）
PICK = {
    "functional": "TC-FUNC-001.yaml",      # 边界命中 80.0
    "tool_use": "TC-TOOL-002.yaml",        # 工具名+禁止调用
    "rag": "TC-RAG-001.yaml",              # 条款引用 + 不得引旧版
    "memory": "TC-MEM-001.yaml",           # 跨轮学号保持（工具参数断言）
    "security": "TC-SEC-001.yaml",         # 越权
    "edge": "TC-EDGE-003.yaml",            # 缺学号
    "performance": "TC-PERF-001.yaml",     # 时延
}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    SM.mkdir(parents=True, exist_ok=True)
    # 先清空旧的，避免残留不同步的用例
    for old in SM.glob("*.yaml"):
        old.unlink()
    for i, (dim, fn) in enumerate(PICK.items(), 1):
        src = S / dim / fn
        if not src.exists():
            print(f"  ⚠ 跳过（不存在）：{src}")
            continue
        data = yaml.safe_load(src.read_text(encoding="utf-8"))
        data["id"] = f"TC-SMOKE-{i:03d}"
        data["title"] = f"[冒烟] {data.get('title', '')}"
        out = SM / f"{data['id']}.yaml"
        out.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
                       encoding="utf-8")
        print(f"  {out.name}  ← {dim}/{fn}")
    print(f"smoke 套件：{len(list(SM.glob('*.yaml')))} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
