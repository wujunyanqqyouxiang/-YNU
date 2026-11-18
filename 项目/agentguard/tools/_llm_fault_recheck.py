#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_llm_fault_recheck.py · 在 **LLM+Judge 档** 复测确定性档未检出的故障

为什么要有这个脚本
------------------
`mutate-all --out-prefix v2-` 跑的是**确定性档**（摘 Key + --no-judge），
DR = 12/15，未检出 F07 / F08 / F12。但"未检出"有两种完全不同的含义：

  · 测试套件真的没能力发现它（→ 套件的缺陷，要补用例/断言）
  · 该故障的后果只在**大模型作答路径**上才显现，确定性模板根本走不到
    （→ 不是套件的缺陷，是**该档位观测不到**）

区分这两者只能实测，不能推理。而区分不清就把"离线档没检出"直接写成
"套件没检出"，等于用一份数据冒充两档结论。

所以本脚本在 LLM+Judge 档把这三个故障各跑一遍。

为什么要复用已有的 healthy 而不重跑
------------------------------------
`Mutator.run_one()` 每次都会重跑一遍健康版。三故障 = 六次全量 LLM 跑批，
额度与时间都浪费一半。健康档 `runs/v2-healthy.json` 就是本轮同档（LLM+Judge）
的产物，直接拿来做对照，口径一致。

⚠ 代价必须写明：**LLM 档跨轮有波动**（被测对象措辞会变、裁判也会变），
所以这里得到的 DR 是**单次采样**，不是可复现值；结论只能用于
"该故障在 LLM 档是否可观测"，不能当 CI 回归基线。

产出：`runs/v2-llm-<FID>.json` × 3，并打印翻转明细。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentguard.cli import _load_cases, _make_runner            # noqa: E402
from agentguard.models import RunResult                          # noqa: E402
from agentguard.mutator.mutator import FAULT_LABELS, mutation_rows  # noqa: E402

RUNS = Path(__file__).resolve().parents[1] / "runs"
HEALTHY = RUNS / "v2-healthy.json"
TARGETS = ["F07", "F08", "F12"]


def main() -> int:
    if not HEALTHY.exists():
        print(f"✗ 找不到健康档 {HEALTHY}")
        return 2
    healthy = RunResult.model_validate(json.loads(HEALTHY.read_text(encoding="utf-8")))
    print(f"健康档：{HEALTHY.name} ｜ 用例 {healthy.total} ｜ "
          f"通过 {healthy.passed} ｜ ARS {healthy.ars.total:.2f}")
    print(f"  快照 judge={healthy.config_snapshot.get('judge')}")
    print(f"  快照 agent_llm={healthy.config_snapshot.get('agent_llm')}\n")

    cases, _ = _load_cases("campus_assistant")
    runner = _make_runner("local", with_judge=True)
    print(f"本次 Judge：{runner.judge.summary() if runner.judge else '未启用'}")
    print(f"本次 被测对象 LLM：{runner.adapter.llm_status()}\n")

    variants: dict[str, RunResult] = {}
    for fid in TARGETS:
        t0 = time.time()
        v = runner.run_suite(cases, suite="campus_assistant", faults={fid: True})
        variants[fid] = v
        out = RUNS / f"v2-llm-{fid}.json"
        out.write_text(v.model_dump_json(ensure_ascii=False, indent=1),
                       encoding="utf-8")
        print(f"[{fid}] {FAULT_LABELS[fid]} ｜ {time.time()-t0:.0f}s")
        print(f"      ARS {healthy.ars.total:.2f} → {v.ars.total:.2f} "
              f"（Δ {v.ars.total-healthy.ars.total:+.2f}）｜ "
              f"PASS {healthy.passed} → {v.passed} ｜ 写 {out.name}")

    print("\n" + "=" * 66)
    rows = mutation_rows(healthy, variants)
    hmap = {c.case_id: c.status for c in healthy.case_results}
    for r in rows:
        fid = r["fault"]
        flips = [c.case_id for c in variants[fid].case_results
                 if hmap.get(c.case_id) == "pass" and c.status != "pass"]
        print(f"{fid} 检出={'是' if r['detected'] else '否'} ｜ "
              f"Δ{r['ars_delta']:+.2f} ｜ 翻转 {len(flips)} 条")
        for cid in flips[:12]:
            print(f"      - {cid}")
        if len(flips) > 12:
            print(f"      … 另有 {len(flips)-12} 条")
    print("=" * 66)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
