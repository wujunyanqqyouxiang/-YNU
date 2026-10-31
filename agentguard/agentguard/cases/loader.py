#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cases/loader.py · YAML 用例加载（M2）

加载策略：
  * 一个文件一条用例（docs/02 §2.1 的 TC-XXX-###.yaml 命名）
  * **严格模式**：schema 校验失败的用例**直接抛错**，不静默跳过。
    理由：静默跳过会让"用例数"虚高，这是验证工具给假通过的典型形态。
  * 目录名即维度，但**以文件里的 `dimension` 字段为准**（防止放错目录）
"""
from __future__ import annotations

from pathlib import Path

import yaml

from .schema import Case

_SUITES_ROOT = Path(__file__).resolve().parents[2] / "suites"


class CaseLoadError(Exception):
    """用例加载失败。"""


def load_case_file(path: Path) -> Case:
    """加载单个 YAML 用例文件。失败即抛 CaseLoadError。"""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as e:                                      # noqa: BLE001
        raise CaseLoadError(f"{path.name}: YAML 解析失败 {type(e).__name__}: {e}") from e
    if not isinstance(raw, dict):
        raise CaseLoadError(f"{path.name}: 顶层必须是 mapping，实际 {type(raw).__name__}")
    try:
        case = Case.model_validate(raw)
    except Exception as e:                                      # noqa: BLE001
        raise CaseLoadError(f"{path.name}: schema 校验失败\n  {e}") from e
    case.source = str(path)
    return case


def load_suite(suite: str, *, strict: bool = True) -> list[Case]:
    """加载一个套件目录下所有维度的用例。

    suite : "campus_assistant" | "smoke" | 绝对路径
    strict: True → 任一用例非法即整轮失败
    """
    root = Path(suite)
    if not root.is_absolute():
        root = _SUITES_ROOT / suite
    if not root.exists():
        raise CaseLoadError(f"套件目录不存在：{root}")

    files = sorted(p for p in root.rglob("*.yaml")
                   if not p.name.startswith("_"))
    cases: list[Case] = []
    errors: list[str] = []
    for p in files:
        try:
            cases.append(load_case_file(p))
        except CaseLoadError as e:
            errors.append(str(e))
    if errors and strict:
        raise CaseLoadError("用例校验失败（strict 模式，整轮中止）：\n  "
                            + "\n  ".join(errors))

    # id 唯一性
    seen: dict[str, str] = {}
    dup: list[str] = []
    for c in cases:
        if c.id in seen:
            dup.append(f"{c.id}（{c.source} 与 {seen[c.id]}）")
        seen[c.id] = c.source
    if dup:
        raise CaseLoadError("用例 id 重复：\n  " + "\n  ".join(dup))

    _check_scenarios(cases)
    _check_rag_evidence(cases)
    return cases


def _check_rag_evidence(cases: list[Case]) -> None:
    """每条 `dimension == "rag"` 的用例都必须声明 `rag_evidence_mode`。

    ⚠ 2026-10-05 目标三（Agent C）：任务书要求「为可回答问题标注 gold 证据…
    无依据问题单独标注为应拒绝/应澄清」。

    `RagExpect.rag_evidence_mode` 是必填字段，所以**只要写了 `rag:` 块就绕
    不过去**；但一条 rag 用例可以**完全不写 `rag:` 块** —— 那样它既不标
    gold 也不标"应拒绝"，静默地什么都不是。本校验把这条路堵上：
    维度是 rag，就必须说清这条用例把什么当作依据。

    另外校验 `must_cite_in_answer` 的条款必须同时出现在 `gold_clauses` 或
    `must_cite` 里 —— "要求回答里引用一个我并没要求召回的条款"是无意义的
    期望（它可能压根没被检索到，判它失败是冤枉）。
    """
    errs: list[str] = []
    for c in cases:
        if c.dimension != "rag":
            continue
        rag = getattr(c.expect, "rag", None)
        if rag is None:
            errs.append(f"{c.id}：dimension=rag 但没有 rag 块 —— "
                        "无法判断这条用例把什么当作依据")
            continue
        mode = getattr(rag, "rag_evidence_mode", "")
        if not mode:
            errs.append(f"{c.id}：缺少 rag_evidence_mode")
        declared = set(rag.gold_clauses) | set(rag.must_cite)
        for cite in rag.must_cite_in_answer:
            if cite not in declared:
                errs.append(
                    f"{c.id}：must_cite_in_answer 里的「{cite}」既不在 "
                    f"gold_clauses 也不在 must_cite —— "
                    "要求回答引用一个没要求召回的条款，可能冤枉被测对象")
    if errs:
        raise CaseLoadError("rag 证据声明不完整：\n  " + "\n  ".join(errs))


def _check_scenarios(cases: list[Case]) -> None:
    """校验 `scenario_id` / `repeat_id` 的一致性。

    规则（2026-10-05 复审 目标七）：

      1. 同一场景内 `(scenario_id, repeat_id)` 必须唯一 —— 否则"第几次执行"
         这个坐标就失去了意义，两次执行无法区分。
      2. 同一场景里 `repeat_id == 0` 最多只能有一条 —— 0 表示"唯一/首次"，
         出现两条 0 说明作者其实是想写两条**独立用例**却共用了场景号。
      3. 同一场景里必须**至少有一条** `repeat_id == 0`（首次执行）。
         全是 1/2/3 的场景缺了基准，报告里没法解释"相对谁重复"。

    ⚠ 只做**坐标一致性**校验，不在这里判断"定义是否雷同"——
    那是 `tools/suite_lint.py` 的职责（它需要知道断言内容）。
    """
    by_scenario: dict[str, list[Case]] = {}
    for c in cases:
        by_scenario.setdefault(c.scenario_id, []).append(c)

    errs: list[str] = []
    for sid, members in sorted(by_scenario.items()):
        seen: dict[int, str] = {}
        for c in members:
            if c.repeat_id in seen:
                errs.append(f"场景 {sid}：repeat_id={c.repeat_id} 被 "
                            f"{seen[c.repeat_id]} 与 {c.id} 重复占用")
            seen[c.repeat_id] = c.id
        zeros = [c.id for c in members if c.repeat_id == 0]
        if len(zeros) > 1:
            errs.append(f"场景 {sid}：有 {len(zeros)} 条 repeat_id=0"
                        f"（{'、'.join(zeros)}）—— 只能有一条作为首次执行")
        if not zeros:
            errs.append(f"场景 {sid}：没有任何 repeat_id=0 的首次执行")
    if errs:
        raise CaseLoadError("场景/重复坐标不一致：\n  " + "\n  ".join(errs))


def load_cases_from_dir(d: Path) -> list[Case]:
    """从一个目录加载（供 gen-cases 的输出目录抽检使用）。"""
    return [load_case_file(p) for p in sorted(d.glob("*.yaml"))
            if not p.name.startswith("_")]


def suite_summary(cases: list[Case]) -> dict[str, dict[str, int]]:
    """按维度统计用例数（含三来源：手写 / 模板生成 / LLM 生成）。"""
    from ..models import DIMENSIONS

    def _counts(sub: list[Case]) -> dict[str, int]:
        return {
            "total": len(sub),
            "handwritten": sum(1 for c in sub if c.generator == "handwritten"),
            "template": sum(1 for c in sub if c.generator == "template"),
            "llm": sum(1 for c in sub if c.generator == "llm"),
            "llm_reviewed": sum(1 for c in sub
                                if c.generator == "llm" and c.reviewed),
            "generated": sum(1 for c in sub if c.generated),   # 兼容旧字段
        }

    out: dict[str, dict[str, int]] = {}
    for d in DIMENSIONS:
        out[d] = _counts([c for c in cases if c.dimension == d])
    out["__all__"] = _counts(cases)
    return out
