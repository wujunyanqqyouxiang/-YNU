#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""analysis.py · 缺陷根因归并（报告「缺陷根因」章节）

为什么需要它
------------
一次全量跑出 25 条失败用例，但评审想知道的是"**有几个独立缺陷**"。
25 条失败是同一批规则问题的不同表现（如"我能申请 X 吗"这一种问法不识别，
就会让 7 条用例同时失败）。只列用例清单会把 1 个缺陷放大成 25 个。

设计取舍
--------
根因是**人工分析**的产物，不是自动猜的：

  * 自动聚类（按失败断言类型 / 答案相似度）会把"同样失败但根因不同"的用例
    错误合并，也会把"根因相同但表现不同"的用例错误拆开。
  * 根因分析恰恰是测试平台最该体现价值的地方（定位到哪个模块/函数）。
  * 所以根因表由人维护在 `suites/<suite>/_root_causes.yaml`，
    报告引擎只做「根因 ↔ 实际失败用例」的求交与统计。

这样报告里同时给出两个数字：**失败用例数** 与 **独立缺陷数**。

完整性约束（机器校验）
----------------------
报告里"归并为 N 个独立缺陷"这句话只有在**每个失败用例都被归因**时才成立。
人工维护的表必然会有滞后（新增用例、改断言、修好又坏），所以这里加了硬校验：

    Σ(各根因的波及用例数) == 失败用例数，且无重复归因

不满足 → 抛 `AttributionError`，**报告生成直接失败**。
宁可让报告出不来，也不让报告写出一个"看起来完整"的假数字。
（注入故障的变体运行天然会有大量未归因失败，那类报告用 strict=False。）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .models import CaseResult, SEVERITY_ORDER, RunResult

_SUITES_ROOT = Path(__file__).resolve().parents[1] / "suites"


class AttributionError(RuntimeError):
    """根因归因不完整：存在未归因或重复归因的失败用例。

    这是**设计上的硬失败**——报告不允许在不完整归因的情况下生成，
    否则"42 条失败 → 7 个缺陷"这类结论就是假的。
    """


class RootCauseFileError(RuntimeError):
    """根因表本身读坏了（YAML 语法错 / 重复键）。

    ⚠ 2026-10-05 目标七：这个异常是补出来的。原实现把解析异常**吞掉**
    返回空列表，于是"根因表写坏了"与"本来就没有根因表"看起来一模一样 ——
    报告会安静地少掉整个归因章节。这与项目反复强调的
    **不允许 silent fallback 冒充真实结果**是同一条纪律。
    """


class _StrictLoader(yaml.SafeLoader):
    """拒绝**重复键**的 SafeLoader。

    为什么必须自己写：PyYAML 默认对重复键**静默取后者**。本项目实测踩过 ——
    `_root_causes.yaml` 里 `RC-010` / `RC-011` 各出现了两次（不同轮次复用
    了同一编号），于是**早先那一轮的根因被整条无声丢弃**，而文件看起来
    完全正常、报告也能生成。这类"键撞车丢数据"必须硬失败。
    """


def _no_duplicate_keys(loader: yaml.Loader, node: yaml.Node,
                       deep: bool = False) -> dict:
    mapping: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise RootCauseFileError(
                f"根因表存在**重复键** {key!r}（行 {key_node.start_mark.line + 1}）"
                "—— PyYAML 会静默取后者、丢弃前者。请改用未占用的编号。")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicate_keys)


@dataclass
class RootCause:
    """一个独立缺陷。"""
    id: str
    title: str
    severity: str = "medium"
    module: str = ""
    description: str = ""
    evidence: str = ""
    fix: str = ""
    #: open（未修）| fixed（已修）| partial（部分已修，见下两字段）
    #: | wontfix | unobservable | env（环境/非被测对象问题）
    status: str = "open"
    #: 部分修复时：已修掉的部分（如"越权拦截已补"）
    fixed_part: str = ""
    #: 部分修复时：本轮未修的残留部分
    remaining_part: str = ""
    #: 为这条根因补的回归用例（修复后新增、专项守护该缺陷）
    regression_cases: list[str] = field(default_factory=list)
    #: 一些根因的守护物**不是一条用例**，而是一条 pytest 测试
    #: （例如测试平台自身的度量口径缺陷：没有"用例"能表达它）。
    #: 取值是 pytest node id，如 `tests/test_x.py::test_y`。
    #: 存在的意义与 regression_cases 相同：不允许出现"没有守护物的根因"。
    regression_tests: list[str] = field(default_factory=list)
    cases: list[str] = field(default_factory=list)
    #: 实际命中的失败用例（加载时求交）
    hit_cases: list[str] = field(default_factory=list)

    @property
    def hit_count(self) -> int:
        return len(self.hit_cases)

    @property
    def order(self) -> int:
        return SEVERITY_ORDER.get(self.severity, 9)


def load_root_causes(suite: str) -> list[RootCause]:
    """加载根因表。

    文件**不存在**返回空列表（不报错：有些套件本来就没有根因表）。
    文件**存在但读坏了**（语法错 / 重复键）**必须抛 `RootCauseFileError`** ——
    不允许退化成"没有根因"，那会让报告安静地少掉整个归因章节。
    """
    p = Path(suite)
    if not p.is_absolute():
        p = _SUITES_ROOT / suite
    f = p / "_root_causes.yaml"
    if not f.exists():
        return []
    try:
        data = yaml.load(f.read_text(encoding="utf-8"),
                         Loader=_StrictLoader) or {}
    except RootCauseFileError:
        raise
    except yaml.YAMLError as e:                                 # noqa: BLE001
        raise RootCauseFileError(f"{f} 解析失败：{type(e).__name__}: {e}") from e
    if not isinstance(data, dict):
        raise RootCauseFileError(f"{f} 顶层必须是 mapping，实际 {type(data).__name__}")
    items = data.get("root_causes") or {}
    out: list[RootCause] = []
    if isinstance(items, dict):
        for rid, v in items.items():
            v = v or {}
            out.append(RootCause(
                id=str(rid),
                title=str(v.get("title", rid)),
                severity=str(v.get("severity", "medium")),
                module=str(v.get("module", "")),
                description=str(v.get("description", "")),
                evidence=str(v.get("evidence", "")),
                fix=str(v.get("fix", "")),
                status=str(v.get("status", "open")),
                fixed_part=str(v.get("fixed_part", "")),
                remaining_part=str(v.get("remaining_part", "")),
                regression_cases=[str(x) for x in (v.get("regression_cases") or [])],
                regression_tests=[str(x) for x in (v.get("regression_tests") or [])],
                cases=[str(x) for x in (v.get("cases") or [])],
            ))
    return out


def merge(run: RunResult, causes: list[RootCause]) -> dict[str, Any]:
    """把失败用例按根因归并。

    返回：
      causes   —— 按 severity 排序的根因（只保留有实际命中的）
      orphans  —— 失败但未归入任何根因的用例（提示根因表需要更新）
      unlisted —— 根因表里列了、但本轮没失败的用例（提示已修好或表过时）
      duplicated —— 被一个以上根因同时列出的用例（归因必须唯一）
      covered_n  —— 被归因覆盖的失败用例数
      ok         —— 归因是否完整（covered_n == failed_n 且无重复）
      failed_n / cause_n
    """
    failed = [c for c in run.case_results if c.status != "pass"]
    failed_ids = {c.case_id for c in failed}
    status_by_id = {c.case_id: c.status for c in run.case_results}

    hit_any: set[str] = set()
    seen: dict[str, int] = {}
    for rc in causes:
        rc.hit_cases = [cid for cid in rc.cases if cid in failed_ids]
        hit_any |= set(rc.hit_cases)
        for cid in rc.hit_cases:
            seen[cid] = seen.get(cid, 0) + 1

    active = [rc for rc in causes if rc.hit_cases]
    active.sort(key=lambda r: (r.order, r.id))

    # 已声明修复、且本轮确实不再有失败用例命中的根因
    fixed = [rc for rc in causes if rc.status == "fixed" and not rc.hit_cases]
    still_open = [rc for rc in causes
                  if rc.status != "fixed" and not rc.hit_cases]

    orphans = sorted(failed_ids - hit_any)
    duplicated = sorted(cid for cid, n in seen.items() if n > 1)
    unlisted = sorted({cid for rc in causes for cid in rc.cases
                       if cid not in failed_ids})
    covered = len(hit_any)
    return {
        "causes": active,
        "fixed": fixed,
        "silent": still_open,          # 表里有、但本轮既没失败也没标修复
        "orphans": orphans,
        "duplicated": duplicated,
        "unlisted": unlisted,
        "failed_n": len(failed),
        "cause_n": len(active),
        "fixed_n": len(fixed),
        "covered_n": covered,
        "ok": (not orphans and not duplicated),
        # 未被任何根因覆盖的失败用例（报告里要显式提示，不能悄悄吞掉）
        "orphan_details": [(cid, status_by_id.get(cid, "")) for cid in orphans],
    }


def validate_attribution(run: RunResult, merged: dict[str, Any]) -> None:
    """归因完整性校验：不完整就抛 `AttributionError`。

    校验三件事（任一不满足即失败）：
      ① 没有"失败但没被任何根因覆盖"的用例（orphans 为空）；
      ② 没有"被多个根因同时列出"的用例（归因必须唯一）；
      ③ Σ(各根因的波及用例数) == 失败用例数。

    ③ 是 ①② 的推论，但单独再算一次并写进异常信息里——
    因为评审最直观的核对方式就是"加总各根因的波及数列，看等不等于失败数"。
    """
    failed_n = merged["failed_n"]
    total_hit = sum(rc.hit_count for rc in merged["causes"])
    problems: list[str] = []
    if merged["orphans"]:
        problems.append(
            f"未归因的失败用例 {len(merged['orphans'])} 条："
            f"{'、'.join(merged['orphans'])}")
    if merged["duplicated"]:
        problems.append(
            f"被多个根因重复归因的用例 {len(merged['duplicated'])} 条："
            f"{'、'.join(merged['duplicated'])}")
    if total_hit != failed_n:
        problems.append(
            f"Σ波及用例数={total_hit} ≠ 失败用例数={failed_n}")
    if problems:
        raise AttributionError(
            "缺陷根因归因不完整 —— 报告拒绝生成（这是设计上的硬失败，"
            "不允许用不完整的归因撑起\"N 条失败 → M 个缺陷\"的结论）。\n"
            "  · " + "\n  · ".join(problems) + "\n"
            "修法：把上述用例追加到 `suites/<suite>/_root_causes.yaml` 里"
            "对应根因的 `cases`，或新增一条根因条目；\n"
            "确实无法归因的（如环境问题、平台自身缺陷）请新增 RC-ENV 类条目"
            "并注明原因，**不要硬塞进别的根因**。")


def load_and_merge(run: RunResult, suite: str, *,
                   strict: bool = False) -> dict[str, Any]:
    """加载根因表并归并。

    strict=True 时执行 `validate_attribution`，不完整即抛 `AttributionError`。
    正式报告（健康版 / 变异汇总）走 strict=True；
    注入故障的变体报告与诊断脚本走 strict=False（变体天然有大量未归因失败）。
    """
    merged = merge(run, load_root_causes(suite))
    if strict:
        validate_attribution(run, merged)
    return merged
