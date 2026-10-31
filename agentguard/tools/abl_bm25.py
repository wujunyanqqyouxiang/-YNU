#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/abl_bm25.py · BM25 长度归一化 `b` 的全量套件消融

为什么要有这个工具
------------------
2026-10-05 复审发现：随包语料（543 chunks）下，`TC-FUNC-002`（综测 79.5 应判
不符合）被答成「符合」。根因不是判据错，而是**检索没召回《…实施办法》第五条**
（"应当同时具备下列条件"）。实测该条在查询「国家励志奖学金 申请条件」下：

    b=0.75 → 第 10 名（掉出 top-8）；b=0.50 → 第 7 名（进入 top-8）

但「调一个参数把这条捞回来」**不能作为定参依据** —— 那是照着测试集调参。
所以本工具做的是：**在完整 212 条套件上扫 `b`**，看整体是否单调改善、
是否有维度被牺牲。只有整体说得通，才写进 `configs/agent.yaml`。

纪律
----
* 直接用**随包可交付语料**跑（默认 `方案/知识库`），不用不可交付的语料；
* 只改 `configs/agent.yaml` 的 `retrieval.bm25_b`，跑完**原样还原**（字节级，保 CRLF）；
* 结果落盘 JSON，供独立复算；不打印任何"推荐值"以外的结论。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

REPO = Path(__file__).resolve().parents[2]          # 传智杯/
AG = REPO / "agentguard"
YXY_CFG = REPO / "yxy-agent" / "configs" / "agent.yaml"
PY = sys.executable

DEFAULT_B = [0.75, 0.6, 0.5, 0.4, 0.3, 0.2]


def _set_b(raw: bytes, value: float) -> bytes:
    """把 `retrieval.bm25_b` 写成 value（不存在则插入）。字节级，保 CRLF。"""
    if re.search(rb"bm25_b:", raw):
        return re.sub(rb"(\n\s*bm25_b:\s*)[0-9.]+", rb"\g<1>" + str(value).encode(), raw)
    # 插在 retrieval 段的 top_k 之后（该段一定有 top_k）
    m = re.search(rb"(\n\s*top_k:\s*\d+[^\r\n]*\r?\n)", raw)
    if not m:
        raise SystemExit("找不到 retrieval.top_k，无法插入 bm25_b")
    at = m.end()
    return raw[:at] + f"    bm25_b: {value}  # 消融工具写入，跑完会还原\r\n".encode() + raw[at:]


def run_one(b: float, kb: str, out: str) -> dict:
    raw = YXY_CFG.read_bytes()
    try:
        YXY_CFG.write_bytes(_set_b(raw, b))
        env = dict(os.environ)
        env.update({"PYTHONIOENCODING": "utf-8", "KB_DIRS": kb,
                    "DEEPSEEK_API_KEY": "", "PYTHONPATH": "."})
        cmd = [PY, "-m", "agentguard.cli", "run", "--suite", "campus_assistant",
               "--agent", "local", "--no-judge", "--out", out]
        r = subprocess.run(cmd, cwd=AG, env=env, capture_output=True, timeout=900)
        j = AG / "runs" / f"{out}.json"
        if not j.exists():
            return {"b": b, "error": r.stderr.decode("utf-8", "replace")[-500:]}
        d = json.loads(j.read_text(encoding="utf-8"))
        ars = d["ars"]
        cr = d["case_results"]
        return {
            "b": b,
            "ars_total": ars["total"],
            "grade": ars.get("grade"),
            "passed": sum(1 for c in cr if c["status"] == "pass"),
            "total": len(cr),
            "failed": sum(1 for c in cr if c["status"] == "fail"),
            "dims": {k: round(ars[k], 2) for k in
                     ("functional", "tool_use", "rag", "memory", "security", "performance")
                     if isinstance(ars.get(k), (int, float))},
            "failed_ids": sorted(c["case_id"] for c in cr if c["status"] != "pass"),
        }
    finally:
        YXY_CFG.write_bytes(raw)          # ⚠ 无论如何都要还原


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--b", type=float, nargs="*", default=DEFAULT_B)
    ap.add_argument("--kb", default=str(REPO / "方案" / "知识库"),
                    help="必须是**可交付**语料目录")
    ap.add_argument("--out", default="abl_bm25.json")
    a = ap.parse_args()

    print(f"语料：{a.kb}")
    print(f"扫描 b：{a.b}")
    rows = []
    for b in a.b:
        out = f"abl-b{str(b).replace('.', 'p')}"
        r = run_one(b, a.kb, out)
        rows.append(r)
        if "error" in r:
            print(f"  b={b:<5} 运行失败：{r['error'][:120]}")
            continue
        print(f"  b={b:<5} 通过 {r['passed']:>3}/{r['total']}  "
              f"ARS {r['ars_total']:>6.2f} ({r['grade']})  {r['dims']}")
        print(f"          失败：{r['failed_ids']}")

    dest = AG / "runs" / a.out
    dest.write_text(json.dumps({"kb": a.kb, "rows": rows}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"\n→ {dest}")
    ok = [r for r in rows if "error" not in r]
    if ok:
        best = max(ok, key=lambda r: (r["passed"], r["ars_total"]))
        print(f"最高通过数：b={best['b']}（{best['passed']}/{best['total']}）"
              f"  ⚠ 这只是数据点，**不等于**推荐该取值 —— "
              f"最终取值需结合条数/稳定性/是否牺牲其它维度再定。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
