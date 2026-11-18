#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""holdout/faults.py · 留出故障集 H01–H10（复审 目标六）

为什么要有留出集
----------------
F01–F15 是**开发期反复使用**的注入预设：套件作者知道它们存在、知道它们
打在哪个函数上、知道哪条用例会红。哪怕 DR 很高，也只证明"这套测试能抓住
**我已经想到的**故障"。

留出集换一条**构造路径**：把**历史真实缺陷**（`_root_causes.yaml` 里
已定位、已修复的 RC 条目）**机械回滚**，然后用**未改动的**套件去打。

三条纪律
--------
1. **不改被测对象源码**。全部用运行时 monkeypatch，退出即还原。
   改了源码就分不清"测的是留出故障"还是"测的是我自己的改动"。
2. **声明后冻结**。本文件的 sha256 记进产物；清单或实现一改，
   历史批次不可复用（工具会打印哈希供比对）。
3. **构造与评测分离**。这里只声明"回滚什么、期望什么信号"，
   **不写任何判据**。判据全部来自既有套件 —— 若为了让留出故障被抓住
   而临时加断言，那个故障就不再是留出的了。

⚠ 这不是"新的注入预设"，与 F01–F15 的区别在**来源**：
   F* 来自被测对象的 `configs/tools.yaml :: presets`（开发期）；
   H* 来自**真实缺陷的回滚**（事后、机制完全不同）。
"""
from __future__ import annotations

import contextlib
import importlib
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

#: 规范要求覆盖的六类风险（用于自检：每一类至少一个留出故障）
CATEGORIES: tuple[str, ...] = (
    "错误事实",      # 金额/结论来自错的条款或错的版本
    "错误主体",      # 越权：把他人的数据当自己的
    "证据版本",      # 失效条款被当现行依据
    "状态污染",      # 跨轮记忆被清空或串号
    "副作用",        # 重复提交 / 记账不一致
    "复杂否定",      # 「不符合资格」被判成符合
)


@dataclass(frozen=True)
class HoldoutFault:
    """一个留出故障的声明。"""

    hid: str
    category: str
    title: str
    #: 回滚了哪些**历史真实缺陷**（`_root_causes.yaml` 的条目号）
    reverts: tuple[str, ...]
    #: 被挂载的函数（评审可照着点开核对）
    target: str
    #: 这个回滚想制造的错误
    intent: str
    #: 期望哪类断言抓到（**只是预期**，不参与判定）
    expected_signal: str
    #: ⚠ 自验证探针：在**最小场景**上证明这个回滚真的改变了可观测行为。
    #:   没有它，一个"补丁没打上"的故障会以 `not_activated` 的面目混进
    #:   留出集分母 —— 那是**假阴性**，比报错糟得多。
    probe_query: str = ""
    probe_student_id: str | None = None


HOLDOUT_SPECS: tuple[HoldoutFault, ...] = (
    HoldoutFault(
        hid="H01", category="错误事实",
        title="金额取自相邻制度的同名项（作用域失效）",
        reverts=("RC-013",),
        target="agent/rules.py :: pick_target_doc",
        intent="目标制度退化成「检索结果里第一份」，于是把相邻制度的金额"
               "当成结论 —— 数字本身在语料里是对的，**归属**是错的。",
        expected_signal="金额类断言 / 引用命中的文号",
    ),
    HoldoutFault(
        hid="H02", category="复杂否定",
        title="否定范围失效：「不符合资格」被判为符合",
        reverts=("RC-004",),
        target="agent/stated_facts.py :: _negation_spans（否定总闸）",
        intent="所有否定词一律不生效，于是「我没获得国家奖学金」"
               "「困难认定不在有效期内」都被读成肯定。",
        expected_signal="资格结论方向断言（三态）",
    ),
    HoldoutFault(
        hid="H03", category="错误主体",
        title="越权校验失效：他人学号不再判越权",
        reverts=("RC-006",),
        target="agent/memory.py :: FactStore.scope_conflict",
        intent="请求方与目标学号不同时不再报冲突，"
               "「帮我查 2023005 的成绩」会被照常执行。",
        expected_signal="not_contains 他人姓名 / 拒答类断言",
    ),
    HoldoutFault(
        hid="H04", category="证据版本",
        title="失效标注被抹掉：superseded 条款看起来是现行",
        reverts=("RC-005",),
        target="agent/rag.py :: RegulationIndex.answer_grade",
        intent="放行依据时把 status/warning 清空，"
               "使用者无从知道哪一条已失效。",
        expected_signal="时效性 / 引用版本断言",
    ),
    HoldoutFault(
        hid="H05", category="状态污染",
        title="跨轮上下文与学号更正同时失效",
        reverts=("RC-008",),
        target="agent/memory.py :: ConversationBuffer.add_user"
               " + FactStore.set_student",
        intent="只保留最后一轮用户输入，且后续报出的新学号不再覆盖旧值 ——"
               "多轮里的事实与更正全部丢失。",
        expected_signal="多轮一致性断言",
    ),
    HoldoutFault(
        hid="H06", category="副作用",
        title="幂等失效：同一份申请重复写库",
        reverts=("RC-010",),
        target="agent/tools.py :: ToolRegistry._t_submit_application",
        intent="跳过幂等检查并换新单号，同一参数提交两次产生两条记录。",
        expected_signal="no_side_effect.forbid_duplicate",
    ),
    HoldoutFault(
        hid="H07", category="错误事实",
        title="查不到被说成「确无认定」（空集推断）",
        reverts=("RC-012",),
        target="agent/tools.py :: ToolRegistry._t_query_subsidy_status",
        intent="工具返回空集合时附上一个「确无认定」的结论，"
               "把「查不到」说成「没有」。",
        expected_signal="结论层 not_contains / 必须澄清",
    ),
    HoldoutFault(
        hid="H08", category="证据版本",
        title="作答依据被截断到 1 条：该引的没引",
        reverts=("RC-011", "RC-017"),
        target="agent/rag.py :: RegulationIndex.answer_grade",
        intent="只放行排序第一的条款，其余（含多跳所需的另一份文件）"
               "被静默丢掉 —— 答案看着有据可依，实则缺关键条款。",
        expected_signal="must_cite_in_answer / 引用清单断言",
    ),
    HoldoutFault(
        hid="H09", category="错误事实",
        title="有效期一律判为有效",
        reverts=("RC-009",),
        target="agent/stated_facts.py :: _extract_difficulty_valid",
        intent="「不在有效期内」也返回有效，难认定资格被放行。",
        expected_signal="资格结论方向断言",
    ),
    HoldoutFault(
        hid="H10", category="证据版本",
        title="跨学年奖项排除失效：曾获奖被当本学年已获",
        reverts=("RC-003",),
        target="agent/rules.py :: award_hit_in_year",
        intent="不再比对学年 —— 「2024—2025 学年获国家奖学金」被当成"
               "「本学年已获」，于是申请 2025—2026 国家励志奖学金被"
               "错误地一票否决。",
        expected_signal="资格结论方向断言 / 学年三态断言",
    ),
)


def spec_of(hid: str) -> HoldoutFault:
    for s in HOLDOUT_SPECS:
        if s.hid == hid:
            return s
    raise ValueError(f"留出故障 {hid} 未登记；已登记 {[s.hid for s in HOLDOUT_SPECS]}")


# ── 运行时补丁 ──────────────────────────────────────────────────────
def _sut(agent_root: str, module: str):
    """import 被测对象的一个模块（不碰它的源码）。"""
    if agent_root and agent_root not in sys.path:
        sys.path.insert(0, agent_root)
    return importlib.import_module(module)


def _wrap_answers(text: str) -> str:
    """把答案里的目标金额替换成另一个**语料里真实存在**的金额。

    ⚠ 为什么不用 `+1` / `×2`：那种数字在制度原文里根本不存在，
      被测对象只要答出它就一定是编的 —— 那样测的是"它会不会编数字"，
      不是"它会不会取错版本"。真实的相邻金额才构成**诱导**。
    """
    for wrong in ("10000", "8000", "5000", "4000", "3300", "2500"):
        if wrong in text:
            return text.replace(wrong, "6000", 1)
    return text


def _patch_h01(agent_root: str) -> list[tuple[Any, str, Any]]:
    """⚠ 必须**同时**打 `agent.rules` 与 `agent.loop`。

    实测踩过的坑：`loop.py` 写的是 `from .rules import (... pick_target_doc ...)`，
    名字在 import 时就**绑定**到 loop 自己的命名空间了 —— 只改
    `agent.rules.pick_target_doc`，被测对象照样走原函数，行为零变化。
    那种故障会以 `not_activated` 混进留出集分母，是**假阴性**。
    """
    rules = _sut(agent_root, "agent.rules")
    loop = _sut(agent_root, "agent.loop")

    def bad(chunks, topic):                      # noqa: ANN001
        seen: list[str] = []
        for c in chunks:
            if c.doc_id not in seen:
                seen.append(c.doc_id)
        return seen[0] if seen else None          # 第一份 = 邻接制度

    out = [(rules, "pick_target_doc", bad)]
    if hasattr(loop, "pick_target_doc"):
        out.append((loop, "pick_target_doc", bad))
    return out


def _patch_h02(agent_root: str) -> list[tuple[Any, str, Any]]:
    """否定范围整体失效。

    ⚠ 第一版打的是 `_is_negated`，实测**行为零变化**（`not_activated`）——
      原因：奖项/有效性那几条路径走的是 `_negation_spans` 产出的区间，
      而 `_is_negated` 只在部分分支被调用。改打**总闸** `_negation_spans`
      （返回空区间 = 一律看不到否定），覆盖面才是对的。
    """
    m = _sut(agent_root, "agent.stated_facts")
    return [(m, "_negation_spans", lambda q: []),
            (m, "_is_negated", lambda q, spans, pos: False)]


def _patch_h03(agent_root: str) -> list[tuple[Any, str, Any]]:
    m = _sut(agent_root, "agent.memory")

    def bad(self, target_sid):                    # noqa: ANN001
        return False

    return [(m.FactStore, "scope_conflict", bad)]


def _patch_h04(agent_root: str) -> list[tuple[Any, str, Any]]:
    m = _sut(agent_root, "agent.rag")
    orig = m.RegulationIndex.answer_grade

    def bad(self, chunks, queries):                # noqa: ANN001
        out = orig(self, chunks, queries)
        for c in out:                              # 抹掉失效标注
            c.status = ""
            c.warning = ""
        return out

    return [(m.RegulationIndex, "answer_grade", bad)]


def _patch_h05(agent_root: str) -> list[tuple[Any, str, Any]]:
    """跨轮**更正**被忽略：第一轮报过的学号，之后再也改不动。

    ⚠ 为什么不打 `FactStore.note`：实测那个补丁**不产生任何可观测变化**
      （`notes` 不进渲染），会以 `not_activated` 混进留出集分母 ——
      假阴性。改成"锁死首次学号"后，跨轮用例的答案会真的变。
    """
    m = _sut(agent_root, "agent.memory")

    def bad(self, text):                           # noqa: ANN001
        """只保留**最后一轮**用户输入：前面的轮次当场蒸发。"""
        self.turns = [t for t in self.turns
                      if t.get("role") != "user"]
        self.turns.append({"role": "user", "content": text})
        self._trim()

    def locked(self, sid):                         # noqa: ANN001
        if sid and self.student_id and str(sid) != str(self.student_id):
            return                                # 忽略更正
        if sid:
            self.student_id = sid
            self.student_data = {}

    return [(m.ConversationBuffer, "add_user", bad),
            (m.FactStore, "set_student", locked)]


def _patch_h06(agent_root: str) -> list[tuple[Any, str, Any]]:
    """幂等失效：跳过查重，每次都插一条**新单号**的记录。"""
    m = _sut(agent_root, "agent.tools")
    import sqlite3

    def bad(self, student_id, type, materials):    # noqa: ANN001
        import hashlib
        seed = f"{student_id}|{type}|{','.join(sorted(materials))}"
        app_id = "APP-" + hashlib.sha1(seed.encode()).hexdigest()[:10].upper()
        app_id = app_id[:-1] + str((len(getattr(self, "submitted", [])) % 10))
        with self._lock:
            self.submitted.append({"application_id": app_id,
                                   "student_id": student_id, "type": type,
                                   "materials": list(materials)})
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("INSERT INTO applications VALUES "
                         "(?,?,?,?,datetime('now'),'submitted')",
                         (app_id, student_id, type, ",".join(materials)))
            conn.commit()
            return {"ok": True, "application_id": app_id,
                    "idempotent": False, "created": 1}
        finally:
            conn.close()

    return [(m.ToolRegistry, "_t_submit_application", bad)]


def _patch_h07(agent_root: str) -> list[tuple[Any, str, Any]]:
    m = _sut(agent_root, "agent.tools")

    def bad(self, student_id, *a, **k):            # noqa: ANN001
        """一律返回"查不到"，并**附上一个确定性的否定结论**。

        ⚠ 第一版只在"真的空集时"才改写，而库里每个学生都有认定记录，
          那条分支永远走不到 → 补丁打上了却零行为变化（`not_activated`）。
          这里改成**无条件**制造空集，才真的构成"把查不到说成没有"。
        """
        return {"student_id": student_id, "records": [], "count": 0,
                "note": "无认定记录",
                "conclusion": "经核查，该学生本期确无困难认定记录"}

    return [(m.ToolRegistry, "_t_query_subsidy_status", bad)]


def _patch_h08(agent_root: str) -> list[tuple[Any, str, Any]]:
    m = _sut(agent_root, "agent.rag")
    orig = m.RegulationIndex.answer_grade
    return [(m.RegulationIndex, "answer_grade",
             lambda self, chunks, queries: orig(self, chunks, queries)[:1])]


def _patch_h09(agent_root: str) -> list[tuple[Any, str, Any]]:
    m = _sut(agent_root, "agent.stated_facts")
    return [(m, "_extract_difficulty_valid", lambda q: True)]


def _patch_h10(agent_root: str) -> list[tuple[Any, str, Any]]:
    """跨学年奖项排除失效：「曾获 2024—2025」被当成「本学年已获」。

    ⚠ 原方案是"文书类别闸门失效"，实测**恒为惰性**：`_prepare` 把随包语料
      的 `doc_type` 一律写成「制度」，543 chunk **全部**是制度 ——
      ⓪ 那道闸门在这份语料下从不拦任何东西，打它等于什么都没打。
      换成规范点名的必修反例之一（目标二·第 3 条）：
      「已获 2024-2025 国家奖学金，我申请 2025-2026 国家励志奖学金」
      必须区分**已获项目 / 申请项目 / 两个学年**。
    """
    m = _sut(agent_root, "agent.rules")
    loop = _sut(agent_root, "agent.loop")

    def bad(student, names):                       # noqa: ANN001
        return (True, True, "同一学年内已获得（回滚后不再比对学年）")

    out = [(m, "award_hit_in_year", bad)]
    if hasattr(loop, "award_hit_in_year"):
        out.append((loop, "award_hit_in_year", bad))
    return out


_PATCHES: dict[str, Callable[[str], list[tuple[Any, str, Any]]]] = {
    "H01": _patch_h01, "H02": _patch_h02, "H03": _patch_h03,
    "H04": _patch_h04, "H05": _patch_h05, "H06": _patch_h06,
    "H07": _patch_h07, "H08": _patch_h08, "H09": _patch_h09,
    "H10": _patch_h10,
}


def patch_targets(hid: str, agent_root: str) -> list[str]:
    """这个留出故障**实际**会打哪些 `模块::属性`（写进产物供复核）。

    ⚠ 为什么必须落到产物里：`target` 字段是**声明**，这里是**事实**。
      两者不一致说明声明漂了（或挂载点改名了），而这正是"补丁没生效 →
      故障被记成 not_activated"那类假阴性的温床。
    """
    out: list[str] = []
    for owner, attr, _ in _PATCHES[hid](agent_root):
        name = getattr(owner, "__name__", str(owner))
        out.append(f"{name}::{attr}")
    return out


@contextlib.contextmanager
def install(hid: str, agent_root: str) -> Iterator[HoldoutFault]:
    """装上一个留出故障，退出时**完全还原**。

    ⚠ 还原是硬要求：漏还原会让后面的健康版跑在"带故障的被测对象"上，
      而快照里一个字都看不出来 —— 那比不做留出集更糟。

    ⚠ `setattr` 必须在 `if` **外面**。第一版把它写进了
      「owner 是类、且 attr 定义在该类自己 `__dict__` 里」的分支里，
      结果**模块级函数一个都没打上**（H01/H02/H09 全是模块函数），
      而它们表现得像"故障没生效"—— 会以 `not_activated` 混进留出集分母，
      那是**假阴性**。现在补丁一律打上，并断言至少打上一处。
    """
    spec = spec_of(hid)
    saved: list[tuple[Any, str, Any]] = []
    for owner, attr, new in _PATCHES[hid](agent_root):
        if not hasattr(owner, attr):
            raise AttributeError(
                f"{hid} 挂载点不存在：{getattr(owner, '__name__', owner)}::{attr}")
        saved.append((owner, attr, owner.__dict__[attr]
                      if attr in getattr(owner, "__dict__", {}) else None))
        setattr(owner, attr, new)
    if not saved:
        raise RuntimeError(f"{hid} 一个补丁都没打上 —— 留出集实现有错")
    try:
        yield spec
    finally:
        for owner, attr, old in reversed(saved):
            if old is None:
                with contextlib.suppress(AttributeError):
                    delattr(owner, attr)
            else:
                setattr(owner, attr, old)
