#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/check_reproducible.py · 可复现性检验（验收项 10）

跑同一套件两次，比对两份结果 JSON，报告差异。

**豁免字段**（本质不可复现的物理测量值 / 运行元数据）：
  run_id / started_at / finished_at / elapsed_ms  —— 运行元数据
  *.latency_ms 与 latency 断言 reason 里的实测毫秒数 —— 物理测量值

**必须一致**（否则就是平台的可复现性缺陷）：
  config_snapshot 的其余字段（含 seed / 版本 / 适配器 / 断言配置）
  ARS 六维与总分
  每条用例的 status 与断言 status
  suite_metrics（DR / FPR / 覆盖率）

**⚠ 三档不可比，可复现性只在确定性档成立**（踩过最大的坑）：
  默认调用会跑 **LLM 档**（配 Key + 裁判启用），被测对象措辞与裁判打分都会
  跨轮抖动 —— 此时「用例状态」「断言判定与证据」出现差异是**预期**，脚本会
  打成 ℹ 而不是 ❌，并且明确提示**不能据此宣称"已验证可复现"**。
  真正的可复现门禁必须在**确定性档**跑（见下 --no-judge）。

用法：
    python tools/check_reproducible.py                    # 默认套件 campus_assistant
    python tools/check_reproducible.py --suite smoke
    python tools/check_reproducible.py --no-judge         # ★ 确定性档：唯一可作 CI 门禁
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # agentguard/
sys.path.insert(0, str(ROOT))

META_KEYS = ("run_id", "started_at", "finished_at", "elapsed_ms")
#: judge 快照里**混着两类字段**：配置（`available`/`repeat`/`self_consistency_target`
#: 随套件固定）与**本次运行的实测计数**（`calls`/`cache_hits`/`self_consistency`…）。
#: 后者与 run_id 同类 —— 调用次数本来次次不同，把它算进 config_snapshot 比对
#: 会让两档都恒红，属假报。只归一化计数，配置字段仍参与严格比对。
_JUDGE_MEASURE_KEYS = ("calls", "cache_hits", "parse_failures", "errors",
                       "self_consistency")
_MS_RE = re.compile(r"[+-]?\d+ms")
#: resources 断言 reason 里的物理测量值：`2.36MB` / `1437.5ms` / `2.68MB`。
#: ⚠ **必须连符号一起吃掉**（2026-10-05 实测假报）：
#:   RSS 增量是可正可负的物理测量（内存回落 / GC 时为负）。旧正则只吃数字，
#:   于是 `"RSS 增量 -1.23MB（并发 10 次）"` 归一成 `"RSS 增量 -<res>…"`，
#:   而 `"RSS 增量 1.82MB…"` 归一成 `"RSS 增量 <res>…"` —— 残下一个 `-`
#:   就让**纯粹的物理波动**被判成"平台不可复现缺陷"。符号和数值一样是测量值，
#:   不携带任何行为信息，必须一起归一。实测复现：TF-PERF-007 假红。
_RES_RE = re.compile(r"[+-]?\d+(?:\.\d+)?\s*(?:MB|GB|KB|ms|s)\b", re.IGNORECASE)


def normalize(d: dict) -> dict:
    """抹掉豁免字段，返回可比对的副本。"""
    out = json.loads(json.dumps(d, ensure_ascii=False))
    out.pop("run_id", None)
    snap = out.get("config_snapshot") or {}
    for k in META_KEYS:
        snap.pop(k, None)
    out["config_snapshot"] = snap
    if isinstance(snap.get("judge"), dict):
        for k in _JUDGE_MEASURE_KEYS:
            if k in snap["judge"]:
                snap["judge"][k] = "<run>"
    for c in out.get("case_results") or []:
        c.pop("latency_ms", None)
        for a in c.get("assertions") or []:
            a.pop("latency_ms", None)
            # 断言 reason 里的实测数值都是物理测量值，一律归一。
            #   顺序很重要：**先 `_RES_RE`（能吃掉 `2.36MB` / `1437.5ms`），
            #   再 `_MS_RE`（吃掉裸的 `555ms`）**。反过来会把 `1437.5ms`
            #   先变成 `1437.5<ms>`，`_RES_RE` 就再也匹配不上，留下 `1437.5`。
            if a.get("reason"):
                a["reason"] = _MS_RE.sub("<ms>", _RES_RE.sub("<res>", a["reason"]))
            # ⚠ 按 **`*_ms` / `rss_delta_mb`** 统一豁免，**不限定 assertion kind**：
            #   并发 evidence（p50/p95/p99/max/mean/wall_ms）会被
            #   `concurrency` **和** `resources` 两种断言共享同一份 dict，
            #   只对 `kind == "concurrency"` 豁免会让 `resources` 断言继续带
            #   原始 ms → 3 条 PERF 用例**假报**不可复现（实测踩到）。
            #   内存增量（`rss_delta_mb`，实测 1.48 vs 1.82MB）同理。
            #   任何 `*_ms` 与 RSS 增量都是物理测量值，按后缀/键名全豁免；
            #   新增分位字段无需再改。
            _PHYS_KEYS = ("rss_delta_mb",)
            if isinstance(a.get("evidence"), dict):
                for k in list(a["evidence"]):
                    if k.endswith("_ms") or k in _PHYS_KEYS:
                        a["evidence"][k] = "<phy>"
    return out


def run_once(suite: str, agent: str, out_name: str, no_judge: bool = False) -> dict:
    cmd = [sys.executable, "-m", "agentguard.cli", "run",
           "--suite", suite, "--agent", agent, "--out", out_name]
    env = os.environ.copy()
    if no_judge:
        cmd.append("--no-judge")
        # ⚠ 确定性档必须**把 Key 置空**，不能只加 --no-judge、也不能只挪走 .env：
        #   load_local_env 会把 .env 的 Key 补回环境变量，被测对象的
        #   agent_llm.enabled 依旧为真 → 档位根本没切过去，
        #   于是"确定性档"其实是 LLM 档，结论照样抖。
        env["DEEPSEEK_API_KEY"] = ""
    subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                   encoding="utf-8", errors="replace", env=env)
    p = ROOT / "runs" / f"{out_name}.json"
    if not p.exists():
        raise SystemExit(f"未生成结果文件：{p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _tier(run: dict) -> str:
    """按快照判档位。agent_llm.enabled 为真 ⇒ 被测对象走了 LLM ⇒ LLM 档。"""
    snap = run.get("config_snapshot") or {}
    if (snap.get("agent_llm") or {}).get("enabled"):
        return "LLM 档"
    return "确定性档"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="campus_assistant")
    ap.add_argument("--agent", default="local")
    ap.add_argument("--no-judge", dest="no_judge", action="store_true",
                    help="确定性档（置空 DEEPSEEK_API_KEY 并禁用裁判）；"
                         "这是**唯一**能把可复现性当硬门禁使的档位")
    args = ap.parse_args()

    print("=" * 70)
    print(f"可复现性检验 · suite={args.suite} agent={args.agent}")
    print(f"请求档位：{'确定性档' if args.no_judge else 'LLM 档'}")
    print("=" * 70)
    print("\n[1/2] 第一次运行 …")
    a = run_once(args.suite, args.agent, "repro1", args.no_judge)
    print("[2/2] 第二次运行 …")
    b = run_once(args.suite, args.agent, "repro2", args.no_judge)

    tier = _tier(a)
    if tier == "LLM 档" and args.no_judge:
        print("  ⚠ 请求确定性档，但快照显示 agent_llm 仍启用 —— 切档失败，"
              "下面的“波动”不可当作被测对象缺陷")
    print(f"\n实际档位（按快照）：{tier}")

    na, nb = normalize(a), normalize(b)
    checks: list[tuple[str, bool, str]] = []

    checks.append(("config_snapshot（除时间戳）",
                   na["config_snapshot"] == nb["config_snapshot"],
                   _diff_keys(na["config_snapshot"], nb["config_snapshot"])))
    checks.append(("ARS 六维与总分", na["ars"] == nb["ars"],
                   f"{a['ars']['total']} vs {b['ars']['total']}"))
    checks.append(("suite_metrics（DR/FPR/覆盖）",
                   na["suite_metrics"] == nb["suite_metrics"], ""))

    ca = {c["case_id"]: c for c in na["case_results"]}
    cb = {c["case_id"]: c for c in nb["case_results"]}
    status_diff = [k for k in ca if ca[k]["status"] != cb[k]["status"]]
    checks.append(("用例状态", not status_diff, f"不同的用例 {status_diff[:5]}"))
    assert_diff = [k for k in ca if ca[k]["assertions"] != cb[k]["assertions"]]
    checks.append(("断言判定与证据", not assert_diff, f"不同的用例 {assert_diff[:5]}"))
    checks.append(("用例数", len(ca) == len(cb), f"{len(ca)} vs {len(cb)}"))

    print()
    # ── 分档判定 ────────────────────────────────────────────────────
    # LLM 档下「被测对象措辞」与「裁判打分」都跨轮抖动（三档不可比原则），
    # 这两项差异**不是**可复现性缺陷，只作信息呈现；确定性档下它们是硬门禁。
    # 反过来，若把 LLM 档的抖动记成平台缺陷，方向就错了 —— 那是把裁判的
    # 波动记成产品缺陷（与"被测对象波动 vs 裁判波动"的教训同源）。
    judge_dependent = {"用例状态", "断言判定与证据"}
    strict_ok = True
    info_bad: list[tuple[str, str]] = []
    for name, good, detail in checks:
        if good:
            print(f"  ✅ {name}" + (f"  {detail}" if detail else ""))
        elif tier == "LLM 档" and name in judge_dependent:
            info_bad.append((name, detail))
            print(f"  ℹ  {name}（LLM 档：跨轮波动属预期，不作缺陷）"
                  + (f"  {detail}" if detail else ""))
        else:
            strict_ok = False
            print(f"  ❌ {name}" + (f"  {detail}" if detail else ""))

    print("\n" + "-" * 70)
    print(f"档位：{tier}")
    if tier == "LLM 档":
        if info_bad:
            print("⚠ LLM 档跨轮波动属**预期**（被测对象措辞 + 裁判均非确定性），")
            print("  上述 ℹ 项既不算可复现性缺陷，也**不能当作「已验证可复现」的证据**。")
        print("  → CI 回归口径（真可复现）请用：")
        print("     python tools/check_reproducible.py --no-judge")
    if strict_ok:
        print("结论：严格比对项两次一致"
              "（豁免 run_id / 时间戳 / 实测时延 / judge 本次运行计数）")
    else:
        print("结论：存在不可复现的差异，见上")
    print("-" * 70)
    return 0 if strict_ok else 1


def _diff_keys(x: dict, y: dict) -> str:
    bad = [k for k in set(x) | set(y) if x.get(k) != y.get(k)]
    return f"不同字段 {bad}" if bad else ""


if __name__ == "__main__":
    raise SystemExit(main())
