#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/regen_reports.py · 从落盘的 JSON 快照重出全部报告与权威指标表

为什么需要它
------------
一次带 LLM 裁判的全量变异测试要跑 16 轮 × N 条用例（裁判是网络调用，
是主要耗时），实测约 100 分钟。评审机不该为了"重新生成一份报告"再等这么久。

所以：**报告完全可以从 `runs/*.json` 重新渲染**。

    python tools/regen_reports.py            # 重出报告 + 指标表
    python tools/regen_reports.py --check     # 只校验（不写文件）

产出：
    reports/healthy.{html,md,json}            健康版（带「修复验证」对比）
    reports/mutation-summary.{html,md,json}   变异汇总（含逐故障明细 + 两套口径差异）
    reports/healthy-before.{html,md,json}     修复前基线
    reports/F07.{html,md,json}                单故障 A/B 样例
    reports/权威指标表.md                      唯一数据源

⚠ 这一步是**纯重渲染**：不重新驱动被测对象、不重新调裁判，
   因此结果与当初那次运行逐字节一致（除 run_id 与时间戳）。

⚠ 变异汇总有前置守卫（`mutation_guard_reason`）：`runs/healthy.json` 这个文件名
   被两种语义共用 —— `cli mutate-all` 写的是「健康版 + 变异指标」的快照，
   而普通 `cli run`（三档重跑就是这么跑的）会把它**覆盖**成不含变异数据的版本。
   缺数据时本脚本**拒绝产出** mutation-summary 并以非 0 退出，而不是渲染出一份
   名字对、内容错的汇总（那会让指标表显示 DR/FPR `0.0%（0/0）`，读起来像
   "实测为零"，直接违反「绝不伪造 κ / DR / FPR」纪律）。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                               # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parents[1]          # agentguard/

#: (run JSON, 输出名, 附加参数)  —— 输出名决定 strict 归因校验与是否挂基线
#:
#: ⚠ **v1 批次不在清单里，是有意的**：`runs/healthy.json` 早已被后来的
#:   `cli run`（三档重跑就是这么跑的）覆盖成一份 **7 条冒烟**批次，
#:   而它的 run_id 与 `smoke-latest.json` 相同（见 `test_analysis.py` 的
#:   `DELIVERED_RUNS` 白名单注释）。继续渲染它有两个坏后果：
#:     · 7 条里若有失败用例未进根因表 → strict 归因直接抛 `AttributionError`；
#:     · 配套的 `mutation-summary` 会命中"缺变异数据"守卫 → 被计入失败，
#:       于是这条"重出报告"命令**永远非 0 退出**，评审会以为包坏了。
#:   而 `reports/healthy.*` 本来就不进交付包（见 `tools/build_review_package.py`）。
#:   所以：不再渲染 v1 批次 —— 不产出，好过产出一份名字对、内容错的东西。
JOBS: list[tuple[str, str, list[str]]] = [
    ("runs/healthy-before.json",  "healthy-before",   []),
    ("runs/healthy-nojudge.json", "healthy-nojudge",  []),
    ("runs/F07.json",             "F07",              ["--with-mutation"]),
    # ── 本轮（v2）权威档 ──────────────────────────────────────────
    # ⚠ `v2-healthy` 是 **LLM+Judge 档**，与 `v2-healthy-nojudge`（确定性档）
    #   是两档，**ARS 不可跨档比较**。三份都重渲染，是为了让"权威报告"
    #   与"权威快照"始终同版本 —— 否则评审拿快照一跑，对不上报告。
    ("runs/v2-healthy.json",          "v2-healthy",          []),
    ("runs/v2-healthy-nojudge.json",  "v2-healthy-nojudge",  []),
    ("runs/v2-agentllm-nojudge.json", "v2-agentllm-nojudge", []),
    ("runs/v2-llm-F07.json",          "v2-llm-F07",          ["--with-mutation"]),
    ("runs/v2-llm-F08.json",          "v2-llm-F08",          ["--with-mutation"]),
    ("runs/v2-llm-F12.json",          "v2-llm-F12",          ["--with-mutation"]),
    # ── v3（2026-09-29 权威档）────────────────────────────────────
    ("runs/v3-healthy.json",          "v3-healthy",          []),
    ("runs/v3-healthy-nojudge.json",  "v3-healthy-nojudge",  []),
    # ── v5（2026-09-29 复审 P1-1..P2-6 修复后的权威档）───────────
    #   `v5-llm-F12` 是 F12 的**同版本**复测（healthy 与 F12 由同一次
    #   `mutate` 调用产出），Δ −1.08；单靠 v3-mut 那对（确定性档 Δ 0）
    #   证明不了它可检出 —— 复审 P1-4 要的正是这份同版本证据。
    ("runs/v5-healthy.json",          "v5-healthy",          []),
    ("runs/v5-healthy-nojudge.json",  "v5-healthy-nojudge",  []),
    ("runs/v5-llm-F12.json",          "v5-llm-F12",          ["--with-mutation"]),
    # ── v6（2026-09-29 第二轮复审 P1-1..P2-5 修复后的权威档）──────
    #   本轮改动：申请目标识别 + 禁止跨制度回退（P1-1）、并发正确性
    #   三态（P1-3）、用例自带故障前提 + 幂等工具事实核验（P1-4）、
    #   裁判上下文三处补全（P2-5）。用例数 209 → 212。
    ("runs/v6-healthy.json",          "v6-healthy",          []),
    ("runs/v6-healthy-nojudge.json",  "v6-healthy-nojudge",  []),
    # ── v7（2026-10-05 · 现行权威档）──────────────────────────────
    #   本轮改动：出身记录 provenance（Agent B）、KB 文本质量分布、
    #   变异激活判定过滤「已注入故障配置」通知、**语料口径锁定为随包语料**。
    #   ⚠ 本轮**没有** `v7-healthy-nojudge.json`：三档重跑改用了统一命名 ——
    #     确定性档 = `v7-det`，LLM 档 = `v7-llm`（权威档）。
    #   ⚠ 两档 ARS **不可跨档比较**（94.10 vs 94.86 的差里混着"有没有裁判"
    #     与"被测对象措辞是否由大模型组织"两件事，不是质量高低）。
    ("runs/v7-det.json",              "v7-det",              []),
    ("runs/v7-llm.json",              "v7-llm",              []),
    # 变异批次**自己的**健康档也要出报告：它是「修复验证」对比的基线，
    # 审核人要能看到「注入故障前这一档是 94.10」才谈得上 Δ 是多少。
    # （变异明细在 `v7-mut-mutation-summary` 里，这里不带 `--with-mutation`。）
    ("runs/v7-mut-healthy.json",      "v7-mut-healthy",      []),
    # ── v10（2026-10-07 · **现行交付批次**）────────────────────────
    #   v10 是**确定性单档**批次：LLM 档因 API 余额耗尽未跑，
    #   因此只有 `v10-det`（= 权威档）与变异批次自己的健康档。
    ("runs/v10-det.json",             "v10-det",             []),
    ("runs/v10-mut-healthy.json",     "v10-mut-healthy",     []),
]

#: 各批次的变异汇总（(批次前缀, 变异前缀, 健康档名)），走 MUTATION_HELPER 重算。
#: 第三项为空串 = 沿用默认的 `{前缀}healthy-nojudge`。
MUTATION_JOBS: list[tuple[str, str, str]] = [
    ("v2-", "v2-", ""),
    ("v3-", "v3-mut-", ""),
    ("v5-", "v5-mut-", ""),
    ("v6-", "v6-mut-", ""),
    # v7：与 15 份变体**同一次 `mutate-all` 调用**产出的健康档叫
    #     `v7-mut-healthy`（它自带 `mutation_total=15`）。本轮没有
    #     `v7-healthy-nojudge`；拿 `v7-det` 当对照虽然 ARS 都是 94.10，
    #     却是**另一次运行**（`agentguard_source_sha256` 不同）——
    #     那是"跨运行凑对照"，不能当同源证据。
    ("v7-", "v7-mut-", "v7-mut-healthy"),
    # v10：单档批次，健康档 = 变异批次自带的 `v10-mut-healthy`。
    ("v10-", "v10-mut-", "v10-mut-healthy"),
]

#: v2 的变异汇总**走不了**上面的路径：
#:   `mutate-all --out-prefix v2-` 把健康档写进 `runs/v2-healthy.json`，
#:   之后跑 LLM 档时用了同一个 `--out v2-healthy`，把它覆盖成**不含变异数据**
#:   的版本（mutation_total 由 15 变 0）。上面的 `mutation_guard_reason`
#:   会因此拒绝渲染 —— 这道守卫是对的，它在阻止一份"名字对、内容错"的汇总。
#:   但结果是 `reports/v2-mutation-summary.*` 从未产出，而权威指标表的 DR
#:   却绕道读 `runs/v2-mutation-summary.json` → 两个官方出口对不上。
#: 所以 v2 的变异汇总改用 `_regen_v2_mutation.py`：它拿**同档**的
#: `v2-healthy-nojudge.json` 当健康档，配 `runs/v2-F*.json` 重算，
#: 并在写盘前校验"重算 DR == 已落盘 DR"，对不上就拒出。
#: 变异汇总的统一重算入口（名字里的 v2 是历史由来：它最初只为修 v2 而写，
#: 现在 v2/v3/v5/v6/v7 都走它，差别只在 `(前缀, 变异前缀, 健康档名)`）。
MUTATION_HELPER = ROOT / "tools" / "_regen_v2_mutation.py"

#: 需要先过变异数据守卫的输出名
MUTATION_OUT = "mutation-summary"


def mutation_total_in(run_json: Path) -> int:
    """读快照里的变异总数；读不到一律当 0。

    ⚠ 两种落盘 schema 都要认：
      · **run 快照**（`runs/*.json`）→ `suite_metrics.mutation_total`；
      · **变异汇总**（`runs/*-mutation-summary.json`）→ 顶层 `mutation_total`。
    2026-10-05 实测：只认前一种时，把守卫指向汇总文件会**恒判为 0**，
    于是它要么永远拦住、要么（若被当成"无法判断就放行"）彻底失效。
    """
    try:
        d = json.loads(run_json.read_text(encoding="utf-8"))
    except Exception:                                           # noqa: BLE001
        return 0
    if isinstance(d, dict) and d.get("mutation_total") is not None:
        try:
            return int(d.get("mutation_total") or 0)
        except (TypeError, ValueError):
            pass
    sm = d.get("suite_metrics") or {}
    try:
        return int(sm.get("mutation_total") or 0)
    except (TypeError, ValueError):
        return 0


def mutation_guard_reason(run_json: Path) -> str | None:
    """渲染 mutation-summary 前必须过这一关。返 None = 可以渲染。

    判据只看「这份快照里到底有没有变异结果」，不看文件名 ——
    文件名是靠不住的（正是这一条把报告坑了）。
    """
    if not run_json.exists():
        return f"快照不存在：{run_json.name}"
    n = mutation_total_in(run_json)
    if n <= 0:
        return (f"{run_json.name} 不含变异数据"
                f"（suite_metrics.mutation_total={n}）")
    return None


def main() -> int:
    check = "--check" in sys.argv
    fails: list[str] = []
    skipped: list[str] = []
    for run_json, out_name, extra in JOBS:
        p = ROOT / run_json
        if not p.exists():
            print(f"  ⏭  跳过（无快照）：{run_json}")
            continue
        if out_name == MUTATION_OUT:
            why = mutation_guard_reason(p)
            if why:
                skipped.append(why)
                print(f"  ⏭  跳过 {out_name}：{why}")
                continue
        cmd = [sys.executable, "-m", "agentguard.cli", "report",
               "--run", run_json, "--format", "all", "--out", out_name, *extra]
        if check:
            cmd.append("--check")
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        ok = r.returncode == 0
        print(f"  {'✅' if ok else '❌'} {out_name:<16} ← {run_json}")
        if not ok:
            fails.append(out_name)
            print((r.stdout or "")[-800:])
            print((r.stderr or "")[-800:])
    # 变异汇总：走独立 helper（理由见 MUTATION_HELPER 的注释）
    if MUTATION_HELPER.exists():
        for prefix, mut_prefix, healthy_name in MUTATION_JOBS:
            name = f"{mut_prefix}mutation-summary"
            if check:
                ok = (ROOT / "reports" / f"{name}.html").exists()
                print(f"  {'✅' if ok else '❌'} {name} ← "
                      f"tools/_regen_v2_mutation.py")
                if not ok:
                    fails.append(name)
                continue
            #: ⚠ **守卫必须挂在这里**。变异汇总已从 `JOBS` 挪到 `MUTATION_JOBS`
            #:   （改由 helper 重算），而守卫原先只在 `JOBS` 循环里按
            #:   `out_name == MUTATION_OUT` 触发 —— 于是它变成了**死代码**：
            #:   汇总即使丢了变异数据也照渲染，产出一份"名字对、内容空"的报告。
            #:   现在按**汇总自身的 schema**（顶层 `mutation_total`）判。
            summary_json = ROOT / "runs" / f"{name}.json"
            why = mutation_guard_reason(summary_json)
            if why:
                skipped.append(f"{name}：{why}")
                print(f"  ⏭  跳过 {name}：{why}")
                continue
            args = [sys.executable, str(MUTATION_HELPER), prefix, mut_prefix]
            if healthy_name:
                args.append(healthy_name)
            r = subprocess.run(args, cwd=str(ROOT), capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
            ok = r.returncode == 0
            shown = " ".join(Path(a).name if a.endswith(".py") else a
                             for a in args[1:])
            print(f"  {'✅' if ok else '❌'} {name} ← {shown}")
            if not ok:
                fails.append(name)
                print((r.stdout or "")[-800:])
                print((r.stderr or "")[-800:])

    # 权威指标表（唯一数据源）
    # ⚠ `cli metrics` **没有** --check 参数，它只有"重写"这一种行为。
    #   所以 --check 模式下必须**整个跳过**，否则一次"只校验"会悄悄改写
    #   reports/权威指标表.md（跟踪文件） —— 校验动作产生副作用，最容易被忽略。
    if check:
        print("  ⏭  --check：跳过权威指标表（cli metrics 只能重写，会改动跟踪文件）")
    else:
        # ⚠ 必须带**当前批次前缀**：指标表默认读 `healthy*.json`（最初那批），
        #   而权威档是本轮的 `v10-*`。不传前缀，重渲染出来的表会继续引用
        #   旧批次的数字，与 v7 报告对不上（实测踩过两次：v6 批次的
        #   `mutate-all` 无名重生成过一次，表里 209/93.3% 全是 v5 残留）。
        #   批次推进时这里必须跟着改（v2 → v3 → v5 → v6 → v7 → v10）。
        # ⚠ `--healthy-name` / `--nojudge-name` 必须**显式**给：不传的话
        #   `cli metrics` 会按 `<prefix>healthy` / `<prefix>healthy-nojudge`
        #   硬拼文件名 —— 本轮这两个文件都不存在，于是它**静默回退**到
        #   能找到的旧批次，指标表又会引用上一轮的数。这正是"缺数据不许
        #   静默兜底"的纪律在工具层的落点。
        r = subprocess.run([sys.executable, "-m", "agentguard.cli", "metrics",
                            "--prefix", "v10-",
                            "--healthy-name", "v10-det",
                            "--nojudge-name", "v10-det",
                            "--mutation-name", "v10-mut-mutation-summary"],
                           cwd=str(ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        print(f"  {'✅' if r.returncode == 0 else '❌'} 权威指标表")
        if r.returncode != 0:
            fails.append("权威指标表")
            print((r.stdout or "")[-600:], (r.stderr or "")[-600:])
    if skipped:
        print("\n" + "─" * 66)
        print("⚠ mutation-summary **未生成** —— 这是缺数据，不是渲染失败：")
        for w in skipped:
            print(f"    · {w}")
        print("  变异汇总只能由 `cli mutate-all` 产出的快照渲染。普通 `cli run`")
        print("  （三档重跑就是这么跑的）会把 runs/healthy.json 覆盖成不含变异")
        print("  数据的版本；此时硬渲染会得到 DR/FPR = 0.0%（0/0），读起来像")
        print("  「实测为零」，违反「绝不伪造 DR / FPR」的纪律。宁可不产出。")
        print("  处理：python -m agentguard.cli mutate-all --suite campus_assistant")
        fails.append("mutation-summary（缺变异数据，已拒绝产出）")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
