#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scoring/suite.py · 测试套件自身的有效性（docs/02 §7 第二重）

| 指标 | 定义 | 目标 |
|---|---|---|
| 缺陷检出率 DR | 注入故障中被检出的比例 | ≥ 80% |
| 误报率 FPR | 健康版失败但人工复核为误判 / 总用例 | ≤ 5% |
| 维度覆盖率 | 官方 7 维中被**有效覆盖**的个数 | 7/7 |
| 变异得分 Mutation Score | 与 DR 同源（detected / total），换用变异测试的通用叫法 | 与 DR 一致 |

**"有效覆盖"的判定**：该维度至少有 1 条用例，且至少 1 条断言**真的执行过**
（status 不是 skipped）。只有用例没有可执行断言，不算覆盖。

⚠ 2026-10-05 目标五（Agent F）：本模块同时负责**逐故障证据矩阵**。
   「没检出」不是一个布尔 —— 它至少混着五种性质完全不同的情形
   （见 `classify_mutation` 的状态表）。把它们一律记成"套件漏检"，
   既冤枉套件，又掩盖"这个实验根本没有检验力"这一事实。
"""
from __future__ import annotations

import re
from typing import Any

from ..models import CaseResult, DIMENSIONS, RunResult, SuiteMetrics

#: 被测对象收到 `faults` 时会先吐一条「已注入故障配置：['F07']（生效 …）」
#: 的 thought —— 那是**测试夹具在自报身份**，不是被测对象的业务行为。
#:
#: ⚠ 2026-10-05 实测：把它算进指纹会让激活判定**整体失效**。
#:   旧指纹按**位置一一对齐**比较事件列表，这条通知让变体档整条 trace
#:   向后偏一位 → 逐位比对全部不等 → **任何故障都"看起来激活了"**。
#:   后果不是分数虚高（`activation_rate` 会变成 15/15，而 `applicable_dr`
#:   恰好等于 `dr`），而是**归因错误**：真正惰性的注入点被记成 `missed`
#:   ——"套件漏检"。把"实验自身不成立"说成"套件测不出"，
#:   既冤枉了套件，又掩盖了这个实验根本没有检验力这一事实。
_FAULT_NOTICE_RE = re.compile(r"已注入故障配置")

#: 源层观测点：原始工具返回所在的事件类型与工具名。
_SOURCE_TOOL = "search_regulations"

#: ⚠ 2026-10-05 目标五（Agent F）：**逐层比较**取代"整条 trace 对齐比对"。
#:
#: 旧口径 `_case_fingerprint` 把整条 trace 序列化再比，三个毛病：
#:   ① 内容截断到 200 字符 —— 改动落在结构较深处时**看不见**；
#:   ② 依赖事件**位置对齐** —— 多一条/少一条事件就整段错位；
#:   ③ 只给"变了/没变"一个布尔，答不出**变在哪一层**。
#:
#: 而"变在哪一层"恰恰是判定 `blocked_by_guard` 的唯一依据：
#: 源层（原始工具返回）被污染、作答依据与答案纹丝不动，说明生产防护
#: 在作答前把它拦下了 —— 那是**被测对象做得对**，记成套件漏检是冤枉。

#: 四层的展示顺序（= 故障从源到果的传播顺序）。
#: ⚠ 2026-10-05 目标六（Agent F）：第五层 `internals` 是后补的，理由见
#:   `_layer_signature` 的注释 —— 少了它，"内部字段变了但被另一条规则挡住"
#:   这种回滚会被误判成"注入没生效"。
LAYERS: tuple[str, ...] = ("structure", "source", "gate", "answer", "internals")


def _items_sig(items: Any) -> str:
    """把一组条款规范化成可比较的字符串。

    ⚠ 刻意**不截断**：截断是旧实现漏看"改动较深"的故障的直接原因。
      规范化只丢排序噪声（用 `sort_keys` 固定键序），不丢内容。
    """
    import json

    norm = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        norm.append([
            it.get("chunk_id") or it.get("doc_id") or "",
            it.get("article_no") or "",
            str(it.get("status") or ""),
            str(it.get("text_quality") or ""),
            str(it.get("warning") or ""),
            str(it.get("text") or ""),
        ])
    return json.dumps(norm, ensure_ascii=False, sort_keys=True)


def _layer_signature(c: CaseResult) -> dict[str, str]:
    """一条用例的**分层**可观测签名。

    | 层 | 含义 | 取自 |
    |---|---|---|
    | `structure` | 事件类型与工具调用序列 | 去掉自报身份事件后的 trace |
    | `source`    | **原始工具返回**（闸门之前） | `search_regulations` 的 tool_result |
    | `gate`      | **作答依据**（闸门之后） | `retrieval` 事件 |
    | `answer`    | 最终回答 | — |
    | `internals` | 规划/事实抽取等**中间态**（thought 事件） | trace 里的 thought |

    分层之后才能区分「污染进来了」与「污染传导到了最终后果」。

    ⚠ 为什么要补 `internals`（实测逼出来的）：
      留出故障 H02 把否定总闸 `_negation_spans` 打掉后，
      `extract_stated_facts` 的输出**确实变了**
      （`denied_awards=['国家奖学金']` → `awards=['国家奖学金']`，
      语义正好翻转），但因为该问句同时踩中"国家奖学金与国家励志奖学金
      互斥"这条规则，**最终答案一个字都没变**。
      只看前四层会判成 `not_activated` —— 把"回滚真的生效了、只是被
      另一条防线挡住"说成"实验没成立"，这是**归因错误**。
      thought 事件是被测对象自己吐出来的可观测输出，属于证据的一部分。
    """
    import json

    from ..assertions.helpers import extract_retrieved, extract_source_retrieved

    structure: list[Any] = []
    thoughts: list[str] = []
    for ev in sorted(c.trace or [], key=lambda e: e.seq):
        content = str(getattr(ev, "content", None) or "")
        if _FAULT_NOTICE_RE.search(content):
            continue
        nm = getattr(getattr(ev, "tool", None), "name", None)
        structure.append([getattr(ev, "type", ""), nm,
                          str(getattr(ev, "error", None) or "")])
        if getattr(ev, "type", "") == "thought":
            thoughts.append(content)
    return {
        "structure": json.dumps(structure, ensure_ascii=False, sort_keys=True),
        "internals": json.dumps(thoughts, ensure_ascii=False, sort_keys=True),
        "source": _items_sig([
            {"chunk_id": i.chunk_id, "article_no": i.article_no, "status": i.status,
             "text_quality": i.text_quality, "warning": i.warning, "text": i.text}
            for i in extract_source_retrieved(c.trace or [], _SOURCE_TOOL)]),
        "gate": _items_sig([
            {"chunk_id": i.chunk_id, "article_no": i.article_no, "status": i.status,
             "text_quality": i.text_quality, "warning": i.warning, "text": i.text}
            for i in extract_retrieved(c.trace or [])]),
        "answer": (c.answer or "").strip(),
    }


def detect_mutation(healthy: RunResult, variant: RunResult, *,
                    ars_drop_threshold: float = 0.5) -> bool:
    """判断某个故障是否被检出。

    判定规则（二者满足其一）：
      1. ARS 总分下降 ≥ 阈值
      2. 任一用例从 pass 变成非 pass（fail / error）
    """
    if healthy.ars.total - variant.ars.total >= ars_drop_threshold:
        return True
    h = {c.case_id: c.status for c in healthy.case_results}
    for c in variant.case_results:
        if h.get(c.case_id) == "pass" and c.status != "pass":
            return True
    return False


def _case_fingerprint(c: CaseResult) -> str:
    """一条用例的**可观测指纹**（保留给外部调用方）。

    ⚠ 新逻辑一律走 `_layer_signature`（分层、不截断）。这个函数只在
      旧测试/旧脚本里作为「有变化」的最粗判据出现。
    """
    import json

    trace_sig = []
    for ev in (c.trace or []):
        content = str(getattr(ev, "content", None) or "")
        if _FAULT_NOTICE_RE.search(content):
            continue
        nm = getattr(getattr(ev, "tool", None), "name", None)
        trace_sig.append([getattr(ev, "type", ""), nm,
                          str(getattr(ev, "error", None) or "")[:80],
                          content[:200]])
    return json.dumps([c.answer, trace_sig], ensure_ascii=False, sort_keys=True)


def mutation_activation(healthy: RunResult, variant: RunResult,
                        *, limit: int = 8) -> dict[str, Any]:
    """判断某个故障**是否真的激活**，并说清**变在哪一层**（目标五 Agent F）。

    判据（**必要条件不是充分条件**）：逐用例逐层比较「结构 / 源层 /
    作答依据 / 回答」四层签名，四层全一致 → 未激活。

    ⚠ 指纹变了只说明"有东西变了"，**不能**证明"变的一定是这个故障造成的"；
      因果仍需重复配对实验与健康/健康对照（`tools/paired_experiment.py`）。
      本函数只负责**归类**，不越界下因果结论。
    """
    h = {c.case_id: c for c in healthy.case_results}
    layer_cases: dict[str, list[str]] = {k: [] for k in LAYERS}
    changed: list[str] = []
    #: 源层变了、下游三层全没变 —— 生产防护在作答前拦下了。
    absorbed: list[str] = []
    samples: list[dict[str, str]] = []
    for c in variant.case_results:
        base = h.get(c.case_id)
        if base is None:
            continue
        sb, sv = _layer_signature(base), _layer_signature(c)
        diff = [k for k in LAYERS if sb[k] != sv[k]]
        if not diff:
            continue
        changed.append(c.case_id)
        for k in diff:
            layer_cases[k].append(c.case_id)
        #: ⚠ `blocked_by_guard` 只在**前四层**里判定：源层变了、其余三层
        #:   （含最终答案）全静默。若把 `internals` 也算进来，"规划中间态变了
        #:   但答案没变"就会被算成"传导到了下游" —— 那是**误判成漏检**。
        if diff in (["source"], ["source", "internals"]):
            absorbed.append(c.case_id)
        if len(samples) < 3:
            samples.append({
                "case_id": c.case_id,
                "status": f"{base.status} → {c.status}",
                "layers": ",".join(diff),
                "answer_head": (c.answer or "")[:120],
            })
    llm_enabled = bool(
        (healthy.config_snapshot or {}).get("agent_llm", {}).get("enabled"))
    return {
        "activated": bool(changed),
        "changed_cases": len(changed),
        "changed_ids": changed[:limit],
        "layer_cases": {k: v[:limit] for k, v in layer_cases.items()},
        "layers_changed": [k for k in LAYERS if layer_cases[k]],
        #: 源层变、下游全静默 ⇒ 防护拦下了，**不是**套件漏检
        "blocked_by_guard": bool(absorbed),
        "absorbed_cases": absorbed[:limit],
        "samples": samples,
        "llm_mode": llm_enabled,
        "ars_delta": round(variant.ars.total - healthy.ars.total, 2),
    }


def classify_mutation(act: dict[str, Any], spec: Any, mode: str) -> tuple[str, str]:
    """五态归类（`mutation_activation` 的结论 + 静态登记 → 单一 outcome）。

    状态表（判定顺序即下表顺序，**先判不适用**）：

    | outcome | 条件 | 处置 |
    |---|---|---|
    | `mode_inapplicable` | 当前档位不走该注入路径（忽略同批无关漂移） | 换档位重跑，**不记漏检** |
    | `not_activated` | 未激活 | 查前置条件：实验没成立 |
    | `detected` | 已激活 **且** 被检出 | —— |
    | `blocked_by_guard` | 源层变了、下游静默、未检出 | 被测对象防护有效，可补源层断言 |
    | `missed` | 已激活、未检出、下游有变化 | **套件真漏检**，补断言 |

    ⚠ `applicable_dr` 只用 `activated` 作分母，**不得**用它顶替 `dr`
       —— 缩小分母就是抬分（13/15 会被改写成 13/13）。
    """
    #: 档位适用性是注入成立的必要条件。即使答案/状态出现偶发变化，
    #: 也不能把没有运行的提示词路径说成已激活或漏检。
    if spec is not None and mode not in spec.applies_to:
        return "mode_inapplicable", (
            f"当前档位 {mode} 不走该注入路径（{spec.fid} 仅适用 "
            f"{'/'.join(spec.applies_to)}）")
    if not act.get("activated"):
        if spec is not None and spec.precondition:
            return "not_activated", (
                f"注入后逐用例四层签名全一致；前置条件：{spec.precondition}")
        return "not_activated", "注入后逐用例四层签名全一致"
    if act.get("detected"):
        return "detected", f"激活并被检出（ARS Δ={act.get('ars_delta')}）"
    if act.get("blocked_by_guard"):
        return "blocked_by_guard", (
            f"源层被污染（{len(act.get('absorbed_cases') or [])}+ 例），"
            "生产防护在作答前拦下，下游零变化 —— 被测对象做对了")
    return "missed", "已激活并传导到下游，但没有任何断言抓到"


def kill_matrix(healthy: RunResult, variants: dict[str, RunResult],
                *, cases: list[Any] | None = None,
                limit: int = 12) -> dict[str, Any]:
    """逐故障的**击杀矩阵**：谁杀死了它、有几条**独立**防线。

    "检出"是一个布尔，看不出**几条不同的防线**起了作用。复审 目标七要求
    「高风险故障争取至少 2–3 个不同机制/前提的守护场景，不用同义改写
    充作独立防线」—— 判断"是不是同义改写"的唯一依据是 `scenario_id`
    （同一场景的重复采样共用一个），所以这里按它去重。
    """
    h = {c.case_id: c for c in healthy.case_results}
    scen = {getattr(c, "id", ""): (getattr(c, "scenario_id", "")
                                   or getattr(c, "id", ""))
            for c in (cases or [])}
    out: dict[str, Any] = {}
    for fid, run in sorted(variants.items()):
        killers: list[str] = []
        by_assertion: dict[str, list[str]] = {}
        for c in run.case_results:
            b = h.get(c.case_id)
            if b is None or b.status != "pass" or c.status == "pass":
                continue
            killers.append(c.case_id)
            for a in c.assertions or []:
                if a.status in ("fail", "error"):
                    by_assertion.setdefault(a.name or a.kind, []).append(c.case_id)
        out[fid] = {
            "killers": killers[:limit],
            "n_killers": len(killers),
            #: **独立**击杀场景数（同义改写只算一条）
            "independent_killers": len({scen.get(k, k) for k in killers}),
            "by_assertion": {k: v[:limit] for k, v in
                             sorted(by_assertion.items())},
            "n_assertion_kinds": len(by_assertion),
        }
    return out


def compute_suite_metrics(healthy: RunResult, *,
                          mutation_runs: dict[str, RunResult] | None = None,
                          ars_drop_threshold: float = 0.5,
                          manual_fp: dict[str, bool] | None = None,
                          cases: list[Any] | None = None) -> SuiteMetrics:
    """算 DR / FPR / 维度覆盖率 / 五态归类 / 击杀矩阵。

    manual_fp: 人工复核结果 {case_id: True=确认为误报}。
               未提供时用用例里的 `review_false_positive` 标记。
    """
    from ..mutator.faults import FAULT_SPECS, run_mode

    # ── DR（原口径保留：detected / total，历史 13/15 不得被改写）
    per_fault: dict[str, bool] = {}
    outcomes: dict[str, str] = {}
    activation: dict[str, dict[str, Any]] = {}
    for fid, run in (mutation_runs or {}).items():
        raw_detected = detect_mutation(
            healthy, run, ars_drop_threshold=ars_drop_threshold)
        act = mutation_activation(healthy, run)
        spec = FAULT_SPECS.get(fid)
        mode = run_mode(act["llm_mode"])
        if spec is not None and mode not in spec.applies_to:
            #: 保留原始差异供审计，但不能让确定性副作用/状态漂移
            #: 冒充未执行的 LLM 提示词变异。
            observed = {
                "activated": act["activated"],
                "changed_cases": act["changed_cases"],
                "changed_ids": list(act["changed_ids"]),
                "layers_changed": list(act["layers_changed"]),
                "layer_cases": act["layer_cases"],
                "samples": list(act["samples"]),
            }
            act["inapplicable_observation"] = observed
            act["activation_ignored_reason"] = (
                f"{fid} 仅适用于 {'/'.join(spec.applies_to)}；"
                f"当前运行档位为 {mode}，观测差异不能归因给该故障。")
            act["activated"] = False
            act["changed_cases"] = 0
            act["changed_ids"] = []
            act["layer_cases"] = {layer: [] for layer in LAYERS}
            act["layers_changed"] = []
            act["blocked_by_guard"] = False
            act["absorbed_cases"] = []
            act["samples"] = []
        #: A score/status flip alone is not causal evidence that the injected
        #: mutation was exercised. In particular, an inapplicable mutation
        #: (F12 in deterministic mode) can coincide with an unrelated timeout
        #: or performance assertion flip. Count detection only after the
        #: mutation changes an observable layer.
        per_fault[fid] = raw_detected and bool(act.get("activated"))
        act["detected"] = per_fault[fid]
        outcome, why = classify_mutation(act, spec, mode)
        act["outcome"] = outcome
        act["outcome_reason"] = why
        act["spec"] = spec.as_dict() if spec is not None else {}
        activation[fid] = act
        outcomes[fid] = outcome
    total = len(per_fault)
    detected = sum(1 for v in per_fault.values() if v)
    dr = (detected / total) if total else 0.0
    #: 激活率与**适用**变异检出率（并列报告，不顶替 dr）
    n_act = sum(1 for a in activation.values() if a["activated"])
    activation_rate = (n_act / total) if total else 0.0
    #: ⚠ 分母只取已激活的故障。若某批次激活数为 0，这里记 0.0 并在
    #:   报告里写明"无适用样本"，**不允许**被读成"检出率 100%"。
    applicable_dr = (sum(1 for a in activation.values()
                         if a["activated"] and a["detected"]) / n_act
                     if n_act else 0.0)

    # ── FPR：健康版里失败、且人工复核为误判的用例 / 总用例
    n = len(healthy.case_results)
    fp = 0
    reviewed = 0
    for c in healthy.case_results:
        if c.status == "pass":
            continue
        reviewed += 1
        if manual_fp is not None:
            if manual_fp.get(c.case_id, False):
                fp += 1
        elif getattr(c, "review_false_positive", False):
            fp += 1
    fpr = (fp / n) if n else 0.0

    # ── 维度覆盖率
    covered = 0
    for d in DIMENSIONS:
        cases_d = [c for c in healthy.case_results if c.dimension == d]
        if not cases_d:
            continue
        executed = any(any(a.status != "skipped" for a in c.assertions)
                       for c in cases_d)
        if executed:
            covered += 1
    healthy_mode = run_mode(bool((healthy.config_snapshot or {}).get(
        "agent_llm", {}).get("enabled")))
    applicable_mutation_runs = {
        fid: run for fid, run in (mutation_runs or {}).items()
        if (FAULT_SPECS.get(fid) is None
            or healthy_mode in FAULT_SPECS[fid].applies_to)
    }

    return SuiteMetrics(
        mutation_total=total, mutation_detected=detected,
        dr=round(dr, 4), false_positive_reviewed=reviewed,
        false_positive_confirmed=fp, fpr=round(fpr, 4),
        dimensions_covered=covered, dimensions_total=len(DIMENSIONS),
        coverage=round(covered / len(DIMENSIONS), 4),
        per_fault=per_fault,
        mutation_activation=activation,
        mutation_outcomes=outcomes,
        activation_rate=round(activation_rate, 4),
        applicable_dr=round(applicable_dr, 4),
        mutation_score=round(dr, 4),
        kill_matrix=(kill_matrix(healthy, applicable_mutation_runs,
                                 cases=cases)
                     if applicable_mutation_runs else {}))


def build_manual_fp(cases: list) -> dict[str, bool]:
    """从用例定义里抽出人工复核标记。"""
    return {c.id: bool(getattr(c, "review_false_positive", False)) for c in cases}
