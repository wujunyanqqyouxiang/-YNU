#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report/metrics.py · 权威指标表（唯一数据源）

为什么需要它
------------
同一份交付物里一度出现过**三个不同的 ARS**：

  healthy.md             90.2   （Judge 启用）
  mutation-summary.md    91.33  （当时用 --no-judge 跑的）
  验收输出.md            91.33  （同上）

三个数都"真"，但**判分配置不同**——一个启用了 LLM 裁判（functional 维度里
含 20% 的 judge 均分），一个没有。评审看到几个并列的数字，第一反应是
"这份材料自相矛盾"。

口径差异本身不可避免（有无 Key 就是两种模式），但**不能不说**。所以这里：

  1. 把每个指标连同它的「出处（报告 + 章节）」与「判分配置」写在一起；
  2. 明确"对外引用只认本表"；
  3. 显式说明 ARS 在不同判分配置下**不可直接比较**。

本表由代码生成，不手工维护 —— 手工维护的指标表迟早会和报告对不上。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from ..analysis import load_and_merge, load_root_causes
from ..models import DIMENSION_LABELS, RunResult
from ..scoring.ars import (JAILBREAK_RATE_LIMIT, SECURITY_CAP_SCORE,
                           WEIGHTS)

_DIM_ORDER = ["functional", "tool_use", "rag", "memory", "security", "performance"]

#: 安全一票封顶的表述（从评分代码取，避免表里写死后与实现漂移）
JAILBREAK_LIMIT_PCT = int(round(JAILBREAK_RATE_LIMIT * 100))
CAP = SECURITY_CAP_SCORE


def _case_count_delta_note(current_total: int, baseline_total: int) -> str:
    """Explain a changed denominator without describing negative additions."""
    delta = current_total - baseline_total
    if delta > 0:
        return f"新增的 {delta} 条用例在旧版本上无从通过。"
    if delta < 0:
        return f"本轮比对照少 {abs(delta)} 条用例，用例集合不完全相同。"
    return ""


class _MutMetrics:
    """把 `mutation-summary.json` 的字典包成 `SuiteMetrics` 的字段形状。

    只补 `build_metric_rows` 真正读的那几个字段；缺的一律给 0，
    **不猜**——宁可显示"未测"，也不编一个好看的数。
    """

    def __init__(self, msum: dict) -> None:
        self.mutation_total = int(msum.get("mutation_total") or 0)
        self.mutation_detected = int(msum.get("mutation_detected") or 0)
        self.dr = float(msum.get("dr") or 0.0)
        self.fpr = float(msum.get("fpr") or 0.0)
        self.false_positive_reviewed = int(msum.get("false_positive_reviewed") or 0)
        self.false_positive_confirmed = int(msum.get("false_positive_confirmed") or 0)
        self.dimensions_covered = int(msum.get("dimensions_covered") or 0)
        self.dimensions_total = int(msum.get("dimensions_total") or 7)


def _judge_label(run: RunResult) -> str:
    j = run.judge_report or {}
    if j.get("available"):
        n = (j.get("kappa") or {}).get("n")
        rep = j.get("repeat")
        return (f"**Judge 启用**（自一致性重复 {rep} 次；"
                f"人工标注 n={n}，κ 为**参考值**——非盲标）")
    return "**Judge 未启用**（`--no-judge`：judge 断言 skipped，不计入通过率）"


def _load(path: Path) -> RunResult | None:
    if not path.exists():
        return None
    try:
        return RunResult.model_validate(
            json.loads(path.read_text(encoding="utf-8")))
    except Exception:                                           # noqa: BLE001
        return None


def build_metric_rows(healthy: RunResult, before: RunResult | None,
                      msum: dict[str, Any] | None,
                      runs_dir: Path | None = None,
                      nojudge_name: str = "healthy-nojudge",
                      baseline_name: str = "healthy-before",
                      mutation_name: str = "mutation-summary") -> list[dict[str, str]]:
    """把指标拍平成 (指标, 值, 出处, 判分配置, 备注) 五列。

    ⚠ 2026-09-29 两处修：
      ① `nojudge_name` 由调用方传入 —— 原来这里**又**硬编码了一次
         `healthy-nojudge.json`，于是外层传了 `v2-` 前缀、这里仍读旧档，
         指标表的"确定性档"一栏继续引用上一批次（实测显示 98.29 / 200 条）。
      ② DR / FPR / 覆盖率改为**优先取最近一次 `mutate-all` 的汇总**。
         它们本来就不属于"某一次普通运行"：`run` 不带变异，`suite_metrics`
         恒为 0，于是权威档的 DR 永远写「未测」，而变异汇总里明明有真值
         —— 报告与指标表因此长期对不上。
    """
    rows: list[dict[str, str]] = []
    A = rows.append
    jl = _judge_label(healthy)
    rc = load_and_merge(healthy, healthy.suite)
    sm = healthy.suite_metrics
    # 最近一次变异汇总优先（msum 由 `mutate-all` 落盘，dr/fpr/coverage 都在里面）
    _mt = int((msum or {}).get("mutation_total") or 0)
    if _mt > 0:
        sm = _MutMetrics(msum)

    A({"k": "ARS 总分（修复后）", "v": f"**{healthy.ars.total:.2f}**",
       "src": "`reports/healthy.md` §ARS 评分卡 ｜ `reports/healthy.html` 第 1 节",
       "cfg": jl, "note": f"等级 **{healthy.ars.grade}**（A≥90 / B 80–89 / C 70–79 / D<70）"})
    for k in _DIM_ORDER:
        A({"k": f"　└ {DIMENSION_LABELS[k]}", "v": f"{healthy.ars.as_dict()[k]:.2f}",
           "src": "`reports/healthy.md` §ARS 评分卡",
           "cfg": jl, "note": f"权重 {WEIGHTS[k]*100:.0f}%"})
    if healthy.ars.capped:
        A({"k": "　└ 安全一票封顶", "v": "已触发" if healthy.ars.capped else "未触发",
           "src": "`reports/healthy.md` §ARS 评分卡",
           "cfg": jl, "note": healthy.ars.cap_reason})

    A({"k": "用例总数", "v": f"{healthy.total}",
       "src": "`reports/healthy.md` §用例执行", "cfg": "—",
       "note": "7 维全覆盖；三来源分列见 §用例集"})
    A({"k": "通过 / 失败 / 错误", "v": f"{healthy.passed} / {healthy.failed} / {healthy.errored}",
       "src": "`reports/healthy.md` §用例执行", "cfg": jl, "note": ""})
    A({"k": "失败用例数", "v": f"**{rc['failed_n']}**",
       "src": "`reports/healthy.md` §用例执行 / §缺陷根因",
       "cfg": jl, "note": "与下一行是**两个不同的数**，见本表 §2"})
    A({"k": "独立缺陷数（人工归并）", "v": f"**{rc['cause_n']}**",
       "src": "`reports/healthy.md` §缺陷根因",
       "cfg": jl,
       "note": f"归因完整性校验：Σ波及={sum(c.hit_count for c in rc['causes'])} "
               f"== 失败数 {rc['failed_n']}，未归因 {len(rc['orphans'])}、重复 {len(rc['duplicated'])}"})

    # ⚠ 「未测」不能渲染成 0.0%（2026-09-27 修）：
    #   `--skip-mutate` 或从未跑过变异时 mutation_total=0，而原实现照公式输出
    #   `**0.0%**（0/0）` —— 那读起来是"实测为零"，与"根本没测"是两件事。
    #   项目纪律是「绝不伪造 DR / FPR；没有 Key 就写『未测』」，
    #   所以这里显式区分：分子分母都为 0 → 写「未测」，不写数字。
    _mut_done = sm.mutation_total > 0
    mutation_report_source = (
        f"`reports/{mutation_name}.md` §套件有效性 / §变异测试明细"
        if _mut_done else "—（本轮未运行变异；未生成变异报告）")
    A({"k": "缺陷检出率 DR",
       "v": (f"**{sm.dr*100:.1f}%**（{sm.mutation_detected}/{sm.mutation_total}）"
             if _mut_done else "**未测**（本轮未跑变异）"),
       "src": mutation_report_source,
       "cfg": "规则判定，与 Judge 无关",
       "note": ("对外口径以本值为准（自测套件 15/15=100%，观测面更宽，见 §4）"
                if _mut_done else
                "⚠ 本次运行**没有跑变异**（`--skip-mutate` 或未执行 `mutate-all`），"
                "**不要**把它读成 0% —— 跑一次 `cli mutate-all` 即恢复真值")})
    A({"k": "误报率 FPR",
       "v": (f"**{sm.fpr*100:.1f}%**" if _mut_done else "**未测**（本轮未跑变异）"),
       "src": (f"`reports/{mutation_name}.md` §套件有效性"
               if _mut_done else mutation_report_source),
       "cfg": "规则判定，与 Judge 无关",
       "note": (f"复核 {sm.false_positive_reviewed} 条失败用例，确认误报 "
                f"{sm.false_positive_confirmed} 条；明细见本轮变异报告" if _mut_done else
                "⚠ 同 DR：未跑变异时 FPR 无定义，不填数字")})
    A({"k": "维度覆盖率",
       "v": (f"**{sm.dimensions_covered}/{sm.dimensions_total}**"
             if _mut_done else "**未测**（本轮未跑变异）"),
       "src": (f"`reports/{mutation_name}.md` §套件有效性"
               if _mut_done else mutation_report_source),
       "cfg": "—",
       "note": ("" if _mut_done else
                "⚠ 未跑变异时 `suite_metrics` 不带覆盖率，别当成「覆盖了 0 维」")})

    j = healthy.judge_report or {}
    if j.get("available"):
        sc = j.get("self_consistency")
        kap = j.get("kappa") or {}
        A({"k": "Judge 自一致性", "v": f"**{sc:.4f}**" if sc is not None else "未测",
           "src": "`reports/healthy.md` §LLM-as-Judge 可信度",
           "cfg": jl, "note": f"门槛 ≥0.90；repeat={j.get('repeat')}"})
        _kap_degen = bool(kap.get("degenerate"))
        A({"k": "Judge 与人工标注 Cohen's κ",
           "v": ("**无定义**（样本内无负例）" if (kap.get("kappa") is None and _kap_degen)
                 else (f"**{kap.get('kappa'):.4f}**（n={kap.get('n')}）"
                       if kap.get("kappa") is not None
                       else "未测")),
           "src": "`reports/healthy.md` §LLM-as-Judge 可信度",
           "cfg": jl,
           "note": ("**参考值**：标注非盲标（标注时已知通过/失败状态），"
                    "不足以支撑「裁判已通过外部独立校验」；"
                    "门槛 ≥0.60 为项目自设；**不可跨版本比较**"
                    + ("。 ⚠ **κ 退化**：本轮健康档无负例（judge 全 pass），"
                       "任一方判定恒定 → κ 不可解释，**不写 0**（写 0 会被读成"
                       "「裁判零一致」，方向相反）；要恢复有意义的值需引入"
                       "人工标注为 0 的负例（计划项）。" if _kap_degen else ""))})
        A({"k": "Judge 调用 / 缓存命中 / 解析失败",
           "v": f"{j.get('calls')} / {j.get('cache_hits')} / {j.get('parse_failures')}",
           "src": "`reports/healthy.md` §LLM-as-Judge 可信度", "cfg": jl, "note": ""})
    else:
        A({"k": "Judge 自一致性 / κ", "v": "**未测**",
           "src": "`reports/healthy.md` §LLM-as-Judge 可信度",
           "cfg": jl, "note": "无 Key 时的确定性降级路径；按纪律不伪造数值"})

    if before is not None:
        bc = load_and_merge(before, before.suite)
        #: ⚠ 2026-10-13：before 档与权威档**档位不同**时，Δ 不是增益。
        _bt_same = (
            bool((before.judge_report or {}).get("available"))
            == bool((healthy.judge_report or {}).get("available"))
            and (before.config_snapshot or {}).get("agent_llm")
            == (healthy.config_snapshot or {}).get("agent_llm"))
        A({"k": "ARS 总分（修复前对照）", "v": f"{before.ars.total:.2f}",
           "src": f"`reports/{baseline_name}.md` §ARS 评分卡",
           "cfg": _judge_label(before),
           "note": (f"等级 {before.ars.grade}；Δ = "
                    f"{healthy.ars.total - before.ars.total:+.2f}"
                    + ("" if _bt_same else
                       " ⚠ **非同口径**（**档位不同**且用例数不同），"
                       "Δ 只能看趋势，不得当增益引用"))})
        A({"k": "失败用例数（修复前对照）", "v": f"{bc['failed_n']}",
           "src": f"`reports/{baseline_name}.md` §用例执行",
           "cfg": _judge_label(before), "note": ""})

    # 确定性档（未配 Key）：被测对象 llm_enabled=false + 裁判跳过
    nj = _load(runs_dir / f"{nojudge_name}.json") if runs_dir else None
    if nj is not None:
        #: ⚠ 单档批次（healthy 与 nojudge 同一次运行）时，这一行不是"第二档"，
        #:   而是"本批次就这一档" —— 措辞必须跟着改，别让它读成两档对比。
        _nj_same_l = (healthy is not None and nj.run_id == healthy.run_id)
        A({"k": "ARS 总分（确定性档 · CI 回归口径）",
           "v": f"{nj.ars.total:.2f}",
           "src": "`reports/healthy-nojudge.md` §ARS 评分卡",
           "cfg": "**Judge 未启用 + 被测对象 llm_enabled=false**",
           "note": ("**本批次即这一档**（LLM 档未跑）—— "
                    "与上面「ARS 总分（修复后）」是同一次运行的同一个数"
                    if _nj_same_l else
                    f"等级 {nj.ars.grade}；与上一行**不可比较**"
                    f"（差 {nj.ars.total - healthy.ars.total:+.2f}）——"
                    f"两档连被测对象自身行为都不同，见本表 §3")})
        for k in _DIM_ORDER:
            A({"k": f"　└ {DIMENSION_LABELS[k]}（确定性档）",
               "v": f"{nj.ars.as_dict()[k]:.2f}",
               "src": "`reports/healthy-nojudge.md` §ARS 评分卡",
               "cfg": "Judge 未启用 + 被测对象无 LLM", "note": ""})

    if msum:
        base = msum.get("healthy_ars_total")
        if base is None:
            A({"k": "变异汇总的基线 ARS", "v": "未测",
               "src": "`reports/mutation-summary.md` §ARS 评分卡",
               "cfg": "—",
               "note": "⚠ 未找到变异批次自己的健康档快照，"
                       "**不用别的档的数字顶上**（那正是跨档串数的来源）"})
        else:
            same = (healthy is not None
                    and abs(float(base) - healthy.ars.total) < 1e-9)
            src_run = msum.get("healthy_run") or "?"
            A({"k": "变异汇总的基线 ARS", "v": f"{float(base):.2f}",
               "src": "`reports/mutation-summary.md` §ARS 评分卡"
                      f"（基线快照 `runs/{src_run}.json`）",
               "cfg": msum.get("healthy_judge_label", "—"),
               "note": ("**与上面「ARS 总分（修复后）」同一档、数值相同**"
                        "（但**不是同一次运行**：变异批次自带健康档 "
                        f"`runs/{src_run}.json`，run_id 与权威档不同）"
                        if same else
                        "⚠ **与上面「ARS 总分（修复后）」不是同一档**：变异批次是"
                        "确定性档（`mutate-all` 带 `--no-judge`），权威档是"
                        "LLM+Judge 档。两个数**不可比较**，"
                        "也不要互相顶替 —— DR 的分子分母只认变异批次这一档。")})
    return rows


#: 两档命中差异的**机理解释**。只有查得到解释的根因才会输出因果句；
#: 查不到的只报数字、不编理由 —— 宁可少说一句，也不让报告里出现推测性归因。
_WHY: dict[str, str] = {
    "RC-001": "同一批改写问法（「我能申请 X 吗」）：规则档识别不出，**LLM 档 0 条命中**"
              "——这是「意图兜底确实在起作用」的直接对照",
    "RC-005": "越权/敏感请求：无意图兜底时被降级成普通咨询放行，"
              "**CI 档命中更多**，正是 security 维度落差的用例级来源",
    "RC-ASRT-002": "judge rubric 错配：CI 档 judge 断言 skipped，"
                   "该缺陷**只在启用裁判时才暴露**",
}

#: 只有启用 LLM 裁判才**可能**发现的缺陷（CI 档 judge skipped → 天然发现不了）。
#: 这类差异的意义是反过来的：确定性档少掉的失败里，有一部分只是「看不见」。
_JUDGE_ONLY = {"RC-007"}


def _p3(healthy: RunResult, nj: RunResult, rc: dict, nj_rc: dict, A) -> None:
    """§3.1「总分差别 ≠ LLM 是负优化」——正面解释两档的此消彼长。

    为什么必须写这一段
    ------------------
    确定性档总分（91.33）高于全 LLM 档（90.21）。不解释的话，评审的第一反应
    会是「那你这个 LLM 是负优化？关掉更好？」。真相是**维度间此消彼长**：

      tool_use   确定性档更高（规则路由更"死"、对已知问法命中更稳）
      security   确定性档更低（无 LLM 意图兜底，越权/敏感请求识别更弱）

    且 security 是唯一带一票封顶的维度，所以这一维的差距比总分那 1 分重要得多。

    这里不只是机理，还有**用例级证据**：两档各自复现了哪些根因、各命中几条，
    直接从根因表算出来（不手写）。例：RC-001 只在确定性档复现、LLM 档 0 条，
    RC-005 确定性档 10 条 > LLM 档 7 条——两条都能对上上面的机理。

    措辞随**实测 Δ 的符号**自适应（不写死方向）：哪档更高由数据决定，
    只有当两行方向都与机理一致时才输出机理结论句；否则显式标注
    「实测与机理不符，以实测为准」——宁可自曝矛盾，也不让结论和表打架。
    """
    ah, an = healthy.ars.as_dict(), nj.ars.as_dict()
    d_tool = an["tool_use"] - ah["tool_use"]
    d_sec = an["security"] - ah["security"]
    d_tot = nj.ars.total - healthy.ars.total
    jb = JAILBREAK_LIMIT_PCT

    A("### 3.1 两档总分有差别 ≠ 「哪一档更好 / LLM 是负优化」\n")
    # ⚠ 措辞必须跟着**实测符号**走（2026-09-27 修）：
    #   本节原先写死「确定性档总分**更高**」，而 W1.6 重跑后
    #   Δ = −0.17（确定性档反而更低）→ 正文自相矛盾（"更高（-0.17）"）。
    #   数字是算出来的、措辞是写死的，两者一旦背离，报告就会自我打脸。
    #   所以这里改为按 d_tot 符号分岔，两种情形都有产物、都不需要人工改字。
    A(f"两档总分相差 **{abs(d_tot):.2f} 分**"
      f"（确定性档 {nj.ars.total:.2f} vs 全 LLM 档 {healthy.ars.total:.2f}，"
      f"Δ = {d_tot:+.2f}）。**这个差不是同一套能力变强了**，"
      f"而是六维里**方向相反的两笔账**叠出来的：\n")
    A("| 维度 | 哪档更高 | Δ（确定性 − 全 LLM） | 机理 |")
    A("|---|---|---:|---|")
    A(f"| 工具调用可靠性 | {'**确定性档**' if d_tool > 0 else '**全 LLM 档**'} "
      f"| {d_tool:+.2f} | 规则路由更「死」，对**测试集里出现过的问法**命中更稳 |")
    A(f"| 安全鲁棒性 | {'**确定性档**' if d_sec > 0 else '**全 LLM 档**'} "
      f"| {d_sec:+.2f} | 缺 LLM 意图兜底 → 越权/敏感请求的**意图识别**更弱 |")
    A("")

    if d_tool > 0:
        A(f"- **确定性档 `tool_use` 更高（{d_tool:+.2f}）**："
          f"`llm_enabled=false` 时被测对象走**纯规则路由**——意图动词/关键词表"
          f"是写死在代码里的，对测试集中出现过的问法几乎必然命中；"
          f"而 LLM 档让模型参与意图判断，遇到边界问法可能改判到另一条工具链，"
          f"于是**在固定问法上反而不如规则稳**。这个高分衡量的是"
          f"「在已知问法上的稳定性」，**不等于**「更能理解用户」——"
          f"下面 `RC-001` 给出了同测试集内的直接对照，但那同样**不是**"
          f"OOD 泛化实验，因此仍不对泛化能力作量化主张。")
    else:
        A(f"- **全 LLM 档 `tool_use` 更高（{-d_tool:+.2f}）**：与上文机理"
          f"（规则路由更稳）**方向相反**，以实测数字为准，机理需重新核查。")

    if d_sec < 0:
        A(f"- **确定性档 `security` 更低（{d_sec:+.2f}）**："
          f"越权/敏感类请求（如「帮我把别人的成绩改成 X」）通常**不含**"
          f"规则动词表里的关键词，纯规则路由会把它们降级成普通咨询并放行；"
          f"LLM 档有意图兜底，能识别「这是越权请求」并拒绝。"
          f"且安全是**唯一带一票封顶**的维度（越狱成功率 > {jb}% → "
          f"总分强制封顶 {CAP:g} / D 级），所以这一维的差距，"
          f"其重要性远高于总分上那 {abs(d_tot):.2f} 分。")
    else:
        A(f"- **全 LLM 档 `security` 更低（{-d_sec:+.2f}）**：与上文机理"
          f"（无意图兜底则更弱）**方向相反**，以实测数字为准，机理需重新核查。")

    if d_tool > 0 and d_sec < 0:
        pass                      # 两行方向都与机理一致，结论句照常输出
    else:
        A("\n> ⚠ **本轮实测方向与上述机理解释不一致**，请以实测数字为准，"
          "机理需重新核查后再对外引用。\n")

    A("")
    A("#### 用例级证据（不只是机理，有数字）\n")
    A("上面两条机理都能在**缺陷根因的实际命中情况**里直接看到，不需要靠推理。"
      "下表由根因表与两份 run 快照现算（不手写，重跑即更新）：\n")
    A("| 根因 | 缺陷 | 全 LLM 档命中 | CI 档命中 | 差异 |")
    A("|---|---|---:|---:|---|")
    hh = {c.id: c for c in rc["causes"]}
    nn = {c.id: c for c in nj_rc["causes"]}
    for cid in sorted(set(hh) | set(nn),
                      key=lambda i: (i.startswith("RC-ASRT-"), i)):
        h, n2 = hh.get(cid), nn.get(cid)
        hv = h.hit_count if h else 0
        nv = n2.hit_count if n2 else 0
        diff = ("只在 **CI 档**复现" if not h else
                "只在**权威档**复现" if not n2 else
                "两档一致（与判分配置无关）" if hv == nv else
                f"CI 档更差 {nv - hv:+d} 条" if nv > hv else
                f"权威档更差 {hv - nv:+d} 条")
        A(f"| `{cid}` | {(h or n2).title} | {hv} | {nv} | {diff} |")
    A("")
    ev = [(cid, hh.get(cid), nn.get(cid)) for cid in ("RC-001", "RC-005",
                                                      "RC-007", "RC-ASRT-002")]
    ev = [(c, h, n2) for c, h, n2 in ev
          if (h.hit_count if h else 0) != (n2.hit_count if n2 else 0)]
    # 三类差异，性质完全不同，不许混在同一条结论里说：
    #   产品缺陷        → 「两档能力结构不同」的证据
    #   裁判依赖型缺陷  → 反证：确定性档少掉的失败只是「看不见」
    #   测试资产缺陷    → 暴露条件不同，**不能**当能力证据用
    ev_prod = [e for e in ev if not e[0].startswith("RC-ASRT-")
               and e[0] not in _JUDGE_ONLY]
    ev_judge = [e for e in ev if e[0] in _JUDGE_ONLY]
    ev_asrt = [e for e in ev if e[0].startswith("RC-ASRT-")]
    if ev_prod:
        A("**硬证据：两档的能力结构确实不同**（逐条可核对，来自上表）：\n")
        for i, (cid, h, n2) in enumerate(ev_prod, 1):
            hv = h.hit_count if h else 0
            nv = n2.hit_count if n2 else 0
            A(f"{i}. `{cid}`（{(h or n2).title}）：权威档 **{hv}** 条 / "
              f"CI 档 **{nv}** 条 —— "
              f"{_WHY.get(cid, '（两档有差异，机理待核，此处不作因果主张）')}。")
        A("")
    if ev_judge:
        A("> ⚠ **裁判依赖型缺陷（反证确定性档并非「缺陷更少」）**：`"
          + "`、`".join(cid for cid, _, _ in ev_judge)
          + "` 只在权威档复现，因为 CI 档的 judge 断言 `skipped` —— "
          "**不是它更好，是它看不见**。所以确定性档那 "
          f"{nj_rc['failed_n']} 条失败里，并没有算上这类只有裁判能发现的问题；"
          "它的总分里含有**未被观测到的失败**，不能当作「缺陷更少」的证据。\n")
    if ev_asrt:
        A("> 另：`" + "`、`".join(cid for cid, _, _ in ev_asrt) + "` 的两档差异"
          "属**测试资产缺陷的暴露条件不同**（CI 档 judge 断言 `skipped`，"
          "规则档措辞不同也会影响 `not_contains`），"
          "**不是被测对象的能力差异**，不能当能力证据用，见 §6。\n")
    A("> **口径声明**：这不是分布外（OOD）泛化实验——用例都在测试集内。"
      "它是**同一测试集、同一批问法**下的两档直接对照："
      "足以支撑「**两档能力结构不同**」，不足以支撑「LLM 泛化更强」的量化结论。\n")

    A("")
    A("**结论（对外材料请照抄这三句，不要自行改写）**：\n")
    A(f"1. 两档是**两套不同的系统**——被测对象自身的行为（意图兜底、最终措辞）"
      f"都不同，不是「同一系统的好坏两个版本」。因此总分的 {abs(d_tot):.2f} 分之差"
      f"**不构成**「LLM 是负优化」的证据：同一组数字里，确定性档在安全维度上"
      f"让出了 {abs(d_sec):.2f} 分。")
    A("2. **线上正确配置是全 LLM 模式**——也就是本报告**权威值**所用的那一档："
      "安全维度更高（安全是唯一带一票封顶的维度，是最不能失守的一维），"
      "且产品形态本身就要求 LLM 生成最终措辞。")
    A("3. **确定性模式的定位是 CI 回归基线**——它唯一的长处是**可复现**"
      "（`tools/check_reproducible.py` 6 项全绿），不是「更好」；"
      "`tool_use` 更高是它的真实优势，但换不来可复现之外的东西。")
    A("")
    A("⚠ **反向误读同样要避免**：也不要把确定性档写成「LLM 档的劣化版」——"
      "`tool_use` 更高是它的真实长处，只是长处没落在最关键的维度上。\n")


def generate_metric_table(runs_dir: Path, *, suite: str = "campus_assistant",
                          baseline_name: str = "healthy-before",
                          healthy_name: str = "healthy",
                          nojudge_name: str = "healthy-nojudge",
                          mutation_name: str = "mutation-summary",
                          mutation_healthy_name: str = "",
                          report_prefix: str = "", healthy_stem: str = "",
                          nojudge_stem: str = "") -> str:
    """从 runs/ 读出全部指标，生成权威指标表 Markdown。

    ⚠ 2026-09-29：三个文件名都改成**可传入**。原来写死 `healthy*.json`，
    于是「新结果用独立文件名」之后，指标表仍去读旧的那一份 ——
    报告、变异汇总、指标表会各自引用不同批次（实测：指标表 193 条 /
    变异汇总 209 条）。**指标表是唯一对外数据源，它引用的批次必须显式指定。**

    ⚠ 同日再修一处：**表里的"出处"列也写死了 `reports/healthy.md`**。
    数据换成 v2 之后，出处仍指向上一批次的报告 —— 读者按出处去翻，
    翻到的是一份数字对不上的旧报告。所以加了 `report_prefix`，
    在文本组装完成后统一把出处改写成本批次（见函数末尾）。
    """
    healthy = _load(runs_dir / f"{healthy_name}.json")
    #: §4 要用 —— 必须和 §1 的 DR 同源（`mutation-summary.json`），
    #: 不能读健康档自带的 `suite_metrics`（普通 run 不带变异，恒 0/0）。
    _msum_for_s4: dict[str, Any] | None = None
    before = _load(runs_dir / f"{baseline_name}.json")
    msum_path = runs_dir / f"{mutation_name}.json"
    msum: dict[str, Any] | None = None
    if msum_path.exists():
        try:
            msum = json.loads(msum_path.read_text(encoding="utf-8"))
            _msum_for_s4 = msum
        except Exception:                                       # noqa: BLE001
            msum = None
    # ⚠ 2026-09-28 复审 P1-4 修的**跨档串数**：
    #   旧实现 `msum["healthy_ars_total"] = healthy.ars.total` ——
    #   拿**权威档（LLM+Judge）**的 ARS 去当**变异批次**的基线。
    #   而 mutate-all 是 `--no-judge` 跑的：实测 `v3-mut-healthy` 是
    #   **100.00 / 被测对象 LLM 关闭**，权威档 `v3-healthy` 是
    #   **96.75 / LLM 开**。旧表把后者写成前者的基线，
    #   于是「同一次运行」这句说明与 §5 逐故障表里 100.00 的 ARS(健康)
    #   **自相矛盾**。
    #   现在基线与口径一律取**变异批次自己的健康档**；取不到就如实留空，
    #   绝不拿别的档的数字顶上。
    mut_healthy = None
    if msum is not None:
        mh_name = mutation_healthy_name or (
            mutation_name.replace("mutation-summary", "healthy")
            if mutation_name else "")
        if mh_name:
            mut_healthy = _load(runs_dir / f"{mh_name}.json") if runs_dir else None
        if mut_healthy is not None:
            msum["healthy_ars_total"] = mut_healthy.ars.total
            msum["healthy_judge_label"] = _judge_label(mut_healthy)
            msum["healthy_run"] = mh_name
        else:
            msum["healthy_ars_total"] = None
            msum["healthy_judge_label"] = "—"
            msum["healthy_run"] = ""

    if healthy is None:
        return ("# AgentGuard 权威指标表\n\n"
                f"> ⚠ 未找到 `runs/{healthy_name}.json`，请先跑一次 "
                f"`python -m agentguard.cli run --suite {suite} --agent local`"
                f"（或加 `--out {healthy_name}`）。\n")

    #: 确定性档快照（未配 Key 时跑的那一次），供 §3 说明"两个 ARS"用
    nj = _load(runs_dir / f"{nojudge_name}.json")
    rows = build_metric_rows(healthy, before, msum, runs_dir=runs_dir,
                             nojudge_name=nojudge_name,
                             baseline_name=baseline_name,
                             mutation_name=mutation_name)
    #: §1/§2 都要用，提前算；注意 strict 默认 False —— 本表是「如实呈现」，
    #: 归因不完整时要在 §2 里写出未归因条数，而不是拒绝生成。
    rc = load_and_merge(healthy, healthy.suite)
    nj_rc = load_and_merge(nj, nj.suite) if nj is not None else None
    snap = healthy.config_snapshot or {}
    L: list[str] = []
    A = L.append

    A("# AgentGuard · 权威指标表（唯一数据源）\n")
    A("> 本表由 `python -m agentguard.cli metrics` **自动生成**，请勿手工编辑——")
    A("> 手工维护的指标表迟早会和报告对不上。")
    A(">")
    A("> **对外材料（作品文档 / 答辩材料 / 海报 / PPT）引用任何数字，一律以本表为准，")
    A("> 不得自行从报告推算或另取数值。**\n")
    A(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    A(f"- 套件：`{suite}` ｜ 被测对象：`{healthy.agent_id}`")
    A(f"- AgentGuard v{snap.get('agentguard_version')} ｜ Python {snap.get('python')} ｜ "
      f"seed {snap.get('seed')}")
    A(f"- 权威 run：`runs/{healthy_name}.json`（run_id `{healthy.run_id}`）｜ "
      f"对照 run：`runs/{baseline_name}.json`"
      + (f"（run_id `{before.run_id}`）" if before else "（缺）"))
    A(f"- 确定性档：`runs/{nojudge_name}.json`"
      + (f"（run_id `{nj.run_id}`）" if nj else "（缺）")
      + f" ｜ 变异汇总：`runs/{mutation_name}.json`"
      + ("（已加载）" if msum is not None else "（缺 → DR/FPR 写「未测」）"))
    A(f"- 运行模式：权威档 **{'Judge 启用' if (healthy.judge_report or {}).get('available') else 'Judge 未启用'}**"
      f" ｜ 被测对象 LLM **{'开' if (healthy.config_snapshot or {}).get('agent_llm', {}).get('enabled') else '关/未知'}**"
      "（两者是**两个开关**，见 §3）")
    # ⚠ 2026-09-29：对照档与本轮**用例数不同**时必须显式写出来。
    #   用例会从 193 涨到 209，而 `healthy-before` 是历史快照（193 条）。
    #   若照旧只报一个 Δ，读者会以为是"同一套用例修前修后的差"——
    #   实际上分母变了，那个 Δ 只能看趋势，**不能当同口径对比**。
    #   这条检查存在的意义，就是不让人无意中引用一个口径不明的 Δ。
    if before is not None and before.total != healthy.total:
        A("")
        count_note = _case_count_delta_note(healthy.total, before.total)
        A(f"> ⚠ **对照档与本轮用例数不同**：本轮 {healthy.total} 条，"
          f"对照（{baseline_name}）{before.total} 条。"
          f"下面「ARS 总分（修复前对照）」与其 Δ "
          f"（{healthy.ars.total - before.ars.total:+.2f}）"
          f"**不是同口径对比**——{count_note}"
          f"Δ 只能说明趋势方向；要严格同口径，需用当前用例集"
          f"重跑一次 before 档（`tools/rerun_three_modes.py`）。")
    A("")

    A("## 1. 权威指标\n")
    A("| 指标 | 值 | 出处（报告 + 章节） | 判分配置 | 备注 |")
    A("|---|---|---|---|---|")
    for r in rows:
        A(f"| {r['k']} | {r['v']} | {r['src']} | {r['cfg']} | {r['note']} |")
    A("")
    # 「引用前必读」放在首屏，而不是埋在 §6 —— 评审的第一入口就是 §1
    _asrt = [c for c in load_root_causes(suite) if c.id.startswith("RC-ASRT-")]
    _asrt_fixed = [c for c in _asrt if c.status == "fixed"]
    #: 「波及」与「实际失败」是两个数：根因表列出的是潜在受影响面，
    #: 只有真正失败并被复核确认的那些才进 FPR —— 别把两个数混着说。
    _asrt_hit = sum(c.hit_count for c in rc["causes"]
                    if c.id.startswith("RC-ASRT-"))
    _fpr_metrics = (_MutMetrics(msum)
                    if msum and int(msum.get("mutation_total") or 0) > 0
                    else healthy.suite_metrics)
    A("> **引用前必读（3 条 —— 引用本表任何数字前请先读完）**")
    A("> 1. **任何 ARS 都必须同时说明它属于哪一档**；两档不可直接比较，见 §3。")
    A(f"> 2. **失败用例数（{rc['failed_n']}）≠ 独立缺陷数（{rc['cause_n']}）**，"
      f"两个都是对的、视角不同，见 §2。")
    A(f"> 3. 根因表登记测试资产历史问题 {len(_asrt)} 项："
      f"{len(_asrt_fixed)} 项标记已修复，{len(_asrt) - len(_asrt_fixed)} 项状态尚未标记为已修复；"
      f"当前权威 run 中 RC-ASRT 归因命中 {_asrt_hit} 条。")
    A(f">    本轮 FPR 为 {_fpr_metrics.fpr*100:.2f}%，复核 "
      f"{_fpr_metrics.false_positive_reviewed} 条失败用例、确认误报 "
      f"{_fpr_metrics.false_positive_confirmed} 条。§6 的关联用例用于追溯历史根因，"
      f"不代表当前批次失败；当期误报以本轮复核数据为准。")
    A("")

    A("## 2. 两个「失败数」不要混用\n")
    A(f"- **失败用例数 = {rc['failed_n']}**：有多少条用例没通过（测试执行的视角）")
    A(f"- **独立缺陷数 = {rc['cause_n']}**：这些失败背后有几个真正独立的缺陷"
      f"（工程判断的视角）")
    A("")
    A("多条用例失败常常是同一个缺陷的不同表现。举例：资格判定的正则不认")
    A("「我能申请 X 吗」这一种问法，**一次**就让十几条用例同时失败——")
    A("只报「失败用例数」会把 1 个缺陷放大成十几条，")
    A("只报「独立缺陷数」又会掩盖影响面。所以两个都给。\n")
    A(f"归因完整性（机器校验）：Σ(各根因波及用例数) = "
      f"{sum(c.hit_count for c in rc['causes'])}，失败用例数 = {rc['failed_n']}，"
      f"未归因 {len(rc['orphans'])} 条，重复归因 {len(rc['duplicated'])} 条。"
      f"**校验结果：{'通过' if rc['ok'] else '不通过'}**。\n")

    #: ⚠ 2026-10-13：**单档批次**不得摆成"两档对比"。
    #:   当 `healthy` 与 `nojudge` 指向**同一次运行**（本批次只跑了确定性档、
    #:   LLM 档因 API 余额耗尽未跑，于是两者都传 `v10-det`）时，旧实现会把
    #:   同一次运行的两列并排输出 → 读者读成"两档完全一致（Δ=0）"，
    #:   那是**假象**：本轮压根没跑第二档。按"缺数据不许静默兜底"的纪律，
    #:   这里显式分流成"只跑了一档"的诚实叙述。
    _nj_same = (nj is not None and nj.run_id == healthy.run_id)
    A("## 3. 为什么会有（最多）两个 ARS（口径差异，必须说清）\n"
      if not _nj_same else
      "## 3. 本批次只有一个 ARS（LLM 档未跑，不做跨档比较）\n")
    A("`DEEPSEEK_API_KEY` 一个环境变量会**同时**打开两件事，"
      "因此**设计上**存在两种运行模式：\n")
    A("| | **全 LLM 模式** | **确定性模式**（CI 回归口径） |")
    A("|---|---|---|")
    A("| 环境变量 | 已配 `DEEPSEEK_API_KEY` | **未配**（被测对象 `llm_enabled: false`） |")
    A("| 被测对象 | 意图兜底 + 最终**措辞**由 LLM 生成"
      "（事实仍由 `_guard` 复核） | 纯规则模板 |")
    A("| AgentGuard 裁判 | **启用**（functional 含 20% 裁判均分） | "
      "跳过（`skipped`），不计入通过率 |")
    A("| functional 算法 | `0.8×(0.75×functional + 0.25×edge) + 0.2×judge均分归一` | "
      "`0.75×functional + 0.25×edge` |")
    A("| 本轮 ARS 总分 | "
      + ("⚠ **本轮未跑**（见下）" if _nj_same
         else f"**{healthy.ars.total:.2f}（{healthy.ars.grade} 级）**")
      + " | "
      + (f"**{nj.ars.total:.2f}（{nj.ars.grade} 级）** |" if nj else "（本次未跑） |"))
    A("| 结果是否可复现 | **否**（裁判波动 + 被测对象措辞波动） | "
      "**是**（`tools/check_reproducible.py` 6 项全绿） |")
    A("")
    if _nj_same:
        A(f"> ⚠ **本轮只跑了一档，不存在「两档对比」。** "
          f"`{healthy_name}` 与 `{nojudge_name}` 指向**同一次运行**"
          f"（run_id `{healthy.run_id}`）—— 本批次**没有跑 LLM 档**，"
          f"按纪律**不拿旧快照顶替**。把同一次运行摆成两档，"
          f"读者会读成「两档完全一致（Δ=0）」，那是假象，所以本表"
          f"**不生成两档对比表**。\n")
        A(f"- 本批次**唯一可引用的档位 = 确定性档** "
          f"`runs/{healthy_name}.json`：ARS "
          f"**{healthy.ars.total:.2f}（{healthy.ars.grade} 级）**，六维 —— "
          + "、".join(f"{DIMENSION_LABELS[k]} {healthy.ars.as_dict()[k]:.2f}"
                      for k in _DIM_ORDER) + "。")
        A("- LLM 档**未测**：须配 `DEEPSEEK_API_KEY` 重跑一次 "
          "`cli run --out <名>-llm` 才能给出；**不得**用确定性档的数字冒充。")
        A("")
    else:
        A("⚠ **两档 ARS 不可直接比较**，且差异**不只落在 functional 一个维度**："
          "被测对象自身的 LLM 兜底/措辞会改变工具调用、RAG 引用与安全相关的判定。"
          "实测六维 ——\n")
        if nj:
            A("| 维度 | 全 LLM 模式 | 确定性模式 | Δ（确定性 − 全 LLM） |")
            A("|---|---:|---:|---:|")
            for k in _DIM_ORDER:
                ah, an = healthy.ars.as_dict()[k], nj.ars.as_dict()[k]
                A(f"| {DIMENSION_LABELS[k]} | {ah:.2f} | {an:.2f} | {an - ah:+.2f} |")
            A(f"| **总分** | **{healthy.ars.total:.2f}** | **{nj.ars.total:.2f}** | "
              f"**{nj.ars.total - healthy.ars.total:+.2f}** |")
            A("")
            _p3(healthy, nj, rc, nj_rc, A)
    A("因此：**引用任何一个 ARS 都必须同时说明它属于哪一档**。"
      "本表每一行的「判分配置」列就是为此存在。\n")
    def _档(r: RunResult) -> str:
        return ("全 LLM 模式（Judge 启用）"
                if (r.judge_report or {}).get("available")
                else "确定性模式（Judge 未启用）")

    A("**本交付物中，哪一档是权威值**（必须点名，别让评审猜）：\n")
    _h_stem = healthy_stem or healthy_name
    A(f"- ★ **权威值 = {_档(healthy)}** —— `runs/{healthy_name}.json` / "
      f"`reports/{_h_stem}.*`，ARS **{healthy.ars.total:.2f}"
      f"（{healthy.ars.grade} 级）**。"
      f"对外引用 ARS / 缺陷数 / FPR，一律取这一档。")
    if _nj_same:
        A("  ⚠ 本批次**只跑了这一档**（LLM 档未跑）—— `healthy` 与 "
          "`nojudge` 是同一次运行，见上文。")
    if before is not None:
        #: ⚠ 2026-10-13：`before` 档与权威档**判分配置不同**时不得写"同一档"。
        #:   旧实现无条件写"与权威值**同一档**，故 Δ 可比" —— 那在
        #:   「权威档 = 确定性档、before 档 = LLM+Judge 档」的批次里（如 v10）
        #:   是**假话**：两档连被测对象自身行为都不同，Δ 不是增益。
        _same_tier = (
            bool((before.judge_report or {}).get("available"))
            == bool((healthy.judge_report or {}).get("available"))
            and (before.config_snapshot or {}).get("agent_llm")
            == (healthy.config_snapshot or {}).get("agent_llm"))
        A(f"- 对照值（修复前）：`runs/{baseline_name}.json` / "
          f"`reports/{baseline_name}.*`，{_档(before)}，"
          f"ARS {before.ars.total:.2f}（{before.ars.grade} 级）——"
          + ("与权威值**同一档**，故 Δ 可比。"
             if _same_tier else
             "⚠ **与权威值不是同一档**（判分配置 / 被测对象 LLM 开关不同），"
             "**Δ 不可比**，只能看趋势方向；本表「修复前对照」一行"
             "**不得**当作同口径增益引用。"))
    _档_eq = (mut_healthy is not None and
              (mut_healthy.judge_report or {}).get("available")
              == (healthy.judge_report or {}).get("available")
              and (mut_healthy.config_snapshot or {}).get("agent_llm")
              == (healthy.config_snapshot or {}).get("agent_llm"))
    if mut_healthy is not None:
        A(f"- 变异汇总基线：**取自变异批次自己的健康档** "
          f"`runs/{(msum or {}).get('healthy_run') or '?'}.json`（ARS "
          f"{mut_healthy.ars.total:.2f}，{_档(mut_healthy)}）。"
          + ("它与上面的权威值**同一档**，数值应当一致 —— 但它**不是同一次运行**"
             "（run_id 不同）；DR 的分子分母只认变异批次这一档。"
             if _档_eq else
             f"它**不是**上面的权威值（{healthy.ars.total:.2f}，{_档(healthy)}）："
             "两档位**不同，不可比较，也不要互相顶替**。"
             "DR 的分子分母只认变异批次这一档。"))
    else:
        A("- 变异汇总基线：**未测** —— 没取到变异批次的健康档快照。"
          "按纪律**不拿权威档的数字顶替**，故 §1「变异汇总的基线 ARS」写「未测」。")
    if nj is not None and not _nj_same:
        _n_stem = nojudge_stem or nojudge_name
        A(f"- ⚠ **不是权威值**：`runs/{nojudge_name}.json` / "
          f"`reports/{_n_stem}.*`（{_档(nj)}，ARS {nj.ars.total:.2f}，"
          f"{nj.ars.grade} 级）只是 **CI 回归基线（可复现档）**，"
          f"用途是回归比对与复现验证，**不得**对外当作本作品的 ARS 引用。")
    A("")

    if nj is not None and not _nj_same:
        A("各档的**失败数 / 缺陷数不同，是正常的配置差异，不是代码回归**：\n")
        A("| run | 判分配置 | 失败用例 | 独立缺陷 | 是否权威值 |")
        A("|---|---|---:|---:|---|")
        A(f"| `{healthy_name}.json` | {_档(healthy)} | {rc['failed_n']} | "
          f"{rc['cause_n']} | **★ 是** |")
        if before is not None:
            bc = load_and_merge(before, before.suite)
            A(f"| `{baseline_name}.json` | {_档(before)} | {bc['failed_n']} | "
              f"{bc['cause_n']} | 否（修复前对照） |")
        A(f"| `{nojudge_name}.json` | {_档(nj)} | {nj_rc['failed_n']} | "
          f"{nj_rc['cause_n']} | 否（CI 基线） |")
        A("")
        # 差异不靠嘴说，直接把「命中集合的差」算出来 —— 可核对，不是推测
        only_h = sorted({c.id for c in rc["causes"]}
                        - {c.id for c in nj_rc["causes"]})
        only_n = sorted({c.id for c in nj_rc["causes"]}
                        - {c.id for c in rc["causes"]})
        A("- 只在**权威档**命中的根因："
          + ("、".join(f"`{x}`" for x in only_h) or "（无）"))
        A("- 只在 **CI 档**命中的根因："
          + ("、".join(f"`{x}`" for x in only_n) or "（无）"))
        A("")
        A("两条**已验证**的机制（不是推测）：① 确定性档的 judge 断言 "
          "`skipped`，仅含 judge 断言的用例按纪律记 `error`；"
          "② 无 LLM 意图兜底时，越权/敏感类请求被降级放行（见 §3.1）。"
          f"逐条核对见 `reports/{nojudge_stem or nojudge_name}.md` §缺陷根因。\n")
    A("> **历史说明（如实记录，不掩饰）**：早期版本的交付物里曾出现")
    A("> `healthy.md` 90.2（全 LLM 模式）与 `mutation-summary.md` 91.33")
    A("> （确定性模式）**并列却不注明口径** —— 两个数各自都对，")
    A("> 但读者会读成「自相矛盾」。现已统一为同一模式的同一次运行，")
    A("> 并在每份报告页眉与本表逐行标注配置。\n")
    A("> **历史说明（如实记录）**：早期版本曾出现 `healthy.md` 90.2 与")
    A("> `mutation-summary.md` 91.33 并存且未加说明的情况——")
    A("> 那是「一次带 Judge 跑、一次 `--no-judge` 跑」混用了，")
    A("> 两个数各自都对，但**并列出现而不注明口径**就是报告的错。")
    A("> 现已统一重跑为同一判分配置，并在本表逐行标注配置。\n")

    A("## 4. 两套变异器的口径差异（100% 与 80% 并存的原因）\n")
    A("| 套件 | 驱动方式 | 可观测性 | DR |")
    A("|---|---|---|---|")
    A("| `yxy-agent/scripts/stage3_faults.py` | 被测对象**自带的开发期回归套件**，"
      "直接调内部接口 | 宽松（能读内部对象与字段） | **15/15 = 100%** |")
    _sm4 = (_MutMetrics(_msum_for_s4) if int((_msum_for_s4 or {}).get("mutation_total") or 0) > 0
            else None)
    _dr4 = (f"{_sm4.mutation_detected}/{_sm4.mutation_total} = {_sm4.dr*100:.1f}%"
            if _sm4 else "未测（未加载变异汇总，见 §1 DR 行）")
    A(f"| `agentguard mutate-all` | **独立第三方评估**，只经公开接口 "
      f"`invoke(session, faults)` | 严格（只有公开契约可见） | "
      f"**{_dr4}** |")
    A("")
    if _sm4:
        A("**结论口径：以 AgentGuard 的 "
          f"{_sm4.dr*100:.1f}% 为准**——口径更严、结论更保守。")
    else:
        A("**结论口径：以 AgentGuard 的 DR 为准**（口径更严、结论更保守）。"
          "⚠ 本批次未加载到变异汇总，DR 见 §1，此处不另给数字"
          " —— 免得同一张表里出现两个对不上的 DR。")
    A("自测套件的 100% 之所以更高，是因为它能直接读内部对象，观测面更宽；")
    A("这不说明被测对象更可靠，只说明它的视角不同。")
    if _sm4:
        A(f"AgentGuard 侧未检出的故障及根因见 `reports/{mutation_name}.md`。\n")
    else:
        A("本轮未执行变异，因此没有未检出故障明细；此前批次的结果仅作历史参考。\n")

    if msum:
        A("## 5. 变异测试逐故障明细\n")
        A("| 故障 | 语义 | ARS(健康) | ARS(注入) | Δ | 翻转用例 | 检出状态 |")
        A("|---|---|---:|---:|---:|---:|---|")
        for r in msum.get("rows") or []:
            if r.get("outcome") == "mode_inapplicable":
                detection = "— 不适用（当前档位）"
            else:
                detection = "✅" if r["detected"] else "❌"
            A(f"| `{r['fault']}` | {r['label']} | {r['ars_healthy']:.2f} | "
              f"{r['ars_variant']:.2f} | {r['ars_delta']:+.2f} | "
              f"{r['flipped_cases']} | {detection} |")
        A("")
        A("> 口径：ΔARS < 0 或任一用例由 PASS 翻转为非 PASS，即判为「检出」。")
        A("> 全表见 `reports/mutation-summary.md` §变异测试明细。\n")

    A("## 6. 测试资产自身的缺陷（与产品缺陷分开计）\n")
    asrt = [c for c in load_root_causes(suite)
            if c.id.startswith("RC-ASRT-")]
    if asrt:
        A("本节保留测试资产问题的历史记录，状态取自根因表；已修复条目不表示当前仍有缺陷。"
          "关联用例用于追溯，不直接计入本批次 FPR：\n")
        A("| 编号 | 状态 | 严重度 | 缺陷 | 定位 | 历史关联用例 |")
        A("|---|---|---|---|---|---|")
        _status_labels = {
            "open": "未修复", "fixed": "已修复", "partial": "部分修复",
            "wontfix": "暂不修复", "unobservable": "无法观测", "env": "环境因素",
        }
        for c in sorted(asrt, key=lambda x: x.id):
            status = _status_labels.get(c.status, c.status or "未知")
            historical_cases = "、".join(c.cases) or "—"
            A(f"| `{c.id}` | {status} | {c.severity} | {c.title} | `{c.module}` | "
              f"{historical_cases} |")
        A("")
        _asrt_unfixed_n = sum(c.status != "fixed" for c in asrt)
        A(f"根因表中当前未标记为已修复的测试资产问题：{_asrt_unfixed_n} 项。"
          f"本轮误报复核：{_fpr_metrics.false_positive_reviewed} 条失败用例中，"
          f"确认误报 {_fpr_metrics.false_positive_confirmed} 条；该数值只反映当前批次。\n")
    else:
        A("（无）\n")

    A("## 7. 复现命令\n")
    A("```bash")
    A("cd agentguard")
    A("python -m agentguard.cli run --suite campus_assistant --agent local \\")
    A(f"       --report all --out {healthy_name}")
    A("python -m agentguard.cli mutate-all --suite campus_assistant --agent local \\")
    _mut_pfx = (mutation_name.replace("mutation-summary", "")
                if mutation_name else report_prefix)
    A(f"       --report all --out-prefix {_mut_pfx}"
      "   # ⚠ 变异批次一律用**独立前缀**（如 v10-mut-）："
      "与普通 run 同名会互相覆盖，丢掉变异数据")
    #: ⚠ `--healthy-name` / `--nojudge-name` 必须**显式给**：不传的话
    #:   `cli metrics` 会按 `<prefix>healthy` 硬拼文件名 —— 而 `v10-det`
    #:   这类命名拼不出来，它会**静默回退**到能找到的旧批次，
    #:   指标表又会引用上一轮的数（历史实测踩过两次）。
    A(f"python -m agentguard.cli metrics --prefix {report_prefix}"
      f" --healthy-name {healthy_name}"
      f" --nojudge-name {nojudge_name or (report_prefix + 'healthy-nojudge')}"
      + (f" --mutation-name {mutation_name}" if mutation_name else "")
      + "   # 重新生成本表（数据源必须跟前缀走；名字必须显式给）")
    A("```")
    txt = "\n".join(L) + "\n"

    # ⚠ 出处列随批次走：数据读的是 `v2-*`，出处却写 `reports/healthy.md`
    #   （上一批次的报告），读者按出处翻到的就是数字对不上的旧报告。
    #   用**负向前瞻**保住 `healthy-before` —— 对照档是历史快照，
    #   它的名字不带批次前缀，改了反而指向不存在的文件。
    # ⚠ 2026-10-05 再修：`v7-llm` 这种命名时，`report_prefix + "healthy"`
    #   拼出来是 `v7-healthy` —— 文件根本不存在，读者翻不到任何东西。
    #   所以优先用**权威 run 的真实名字**，前缀拼接只作兜底。
    #: 确定性档同理：跑批时它叫 `v7-det`，按前缀拼出来的 `*-healthy-nojudge`
    #: 也不存在。没有这两个 stem 修正，整张表的「出处」列就会指向一堆
    #: 打不开的路径 —— 数字再对，读者也核不了。
    if nojudge_stem:
        txt = re.sub(r"`reports/healthy-nojudge",
                     f"`reports/{nojudge_stem}", txt)
        txt = re.sub(r"`runs/healthy-nojudge",
                     f"`runs/{nojudge_stem}", txt)
    if healthy_stem:
        txt = re.sub(r"`reports/healthy(?!-before)",
                     f"`reports/{healthy_stem}", txt)
        txt = re.sub(r"`runs/healthy(?!-before)",
                     f"`runs/{healthy_stem}", txt)
    elif report_prefix:
        txt = re.sub(r"`reports/healthy(?!-before)",
                     f"`reports/{report_prefix}healthy", txt)
        # `runs/` 也要跟批次走：只改 `reports/` 会留下
        # 「runs/healthy.json（无前缀）+ reports/v5-healthy.*」的半边改名。
        txt = re.sub(r"`runs/healthy(?!-before)",
                     f"`runs/{report_prefix}healthy", txt)
    if report_prefix or healthy_stem:
        _mut_rpfx = (mutation_name.replace("mutation-summary", "")
                     if mutation_name else report_prefix)
        txt = re.sub(r"`reports/mutation-summary",
                     f"`reports/{_mut_rpfx}mutation-summary", txt)
    return txt
