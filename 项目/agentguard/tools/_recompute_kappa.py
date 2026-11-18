#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_recompute_kappa.py · 按当前人工标注重算快照里的 κ（只改 judge_report.kappa）

为什么需要它
------------
`judge_report.kappa` 是在**跑测时**算好写进快照的。本轮回填了两件事，都必须
让快照跟上，否则报告（由快照重渲染）与实际标注对不上：

  1. `_human_labels.yaml` 里 4 条负例随缺陷修复**改标为 1**（v6：无负例）；
  2. `cohens_kappa()` 新增 `degenerate` 标记（任一方判定恒定时 κ 不可解释）。

⚠ 这是**纯重算**：只读快照里已有的 `case_results`（裁判结论）+ 当前的标注文件，
   不重新驱动被测对象、不重新调裁判。重算用的输入与当初那次运行**逐字节一致**，
   唯一的变量是"人工标注"——而标注本来就该随版本更新（见标注文件头部纪律）。

用法：
    python tools/_recompute_kappa.py runs/v6-healthy.json
    python tools/_recompute_kappa.py runs/v6-healthy.json --check   # 只看不写
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.judge import build_pairs, cohens_kappa, load_human_labels  # noqa: E402
from agentguard.models import RunResult                                     # noqa: E402

LABELS = ROOT / "suites" / "campus_assistant" / "_human_labels.yaml"


def _detect_nl(b: bytes) -> bytes:
    if b.count(b"\r\r\n"):
        return b"\r\r\n"
    if b.count(b"\r\n"):
        return b"\r\n"
    return b"\n"


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    check = "--check" in sys.argv
    if not args:
        print("用法：python tools/_recompute_kappa.py <run.json> [--check]")
        return 2
    run_path = ROOT / args[0]
    raw = run_path.read_bytes()
    nl = _detect_nl(raw)
    d = json.loads(raw.decode("utf-8"))
    run = RunResult.model_validate(d)

    human = load_human_labels(str(LABELS.relative_to(ROOT)).replace("\\", "/"))
    pairs = build_pairs(run.case_results, human)
    new_kappa = cohens_kappa(pairs) if pairs else None

    old = (d.get("judge_report") or {}).get("kappa")
    print(f"文件：{run_path.name}")
    print(f"  旧 kappa：{old}")
    print(f"  新 kappa：{new_kappa}")
    if check:
        print("  --check：不写盘")
        return 0
    if not isinstance(d.get("judge_report"), dict):
        d["judge_report"] = {}
    d["judge_report"]["kappa"] = new_kappa
    d["judge_report"]["human_labels_n"] = len(human)
    # ⚠ 全程 bytes 写回：JSON 缩进 + 探测到的行尾，避免整份文件被改成 LF。
    text = json.dumps(d, ensure_ascii=False, indent=2)
    if nl != b"\n":
        text = text.replace("\n", nl.decode("ascii"))
    run_path.write_bytes(text.encode("utf-8"))
    print(f"  ✅ 已写回 {run_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
