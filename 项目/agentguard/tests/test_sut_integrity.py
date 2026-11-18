#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""被测对象（SUT）静态完整性守卫。

为什么要有这个文件
------------------
2026-10-05 实测到一个致命缺陷：`agent/loop.py` 的 `_handle_turn` 里
`return self._flow_regulation(...)` 的**调用点还在**，而 `_flow_regulation`
的方法定义被一次错误的区间替换整段删掉了。后果是：

* 所有 `regulation_fact` 意图的问句（"国家励志奖学金多少钱一年？"）
  一律回「处理过程中发生内部错误」，被外层 try/except 兜底吞掉；
* 单测 / 冒烟**没抓住**，因为最外层把异常吞成了普通回答文本，
  而确定性档下裁判断言是 `skipped`。

更糟的是：`_compose_gap` 的 docstring 里当时写着
「已在 `tests/test_smoke.py` 补了反射断言，不许再出现第二次」——
而**那个文件、那条断言从来就不存在**。一句自我保证式的注释给了虚假的安全感。

这个文件把那条保证**真的建起来**，并且做成**比原来更强**的版本：
不是只盯 `_compose_gap` 一个名字，而是对整个 SUT 的每个类做
「`self.<name>` 被读取 / 调用，但从未定义也从未赋值」的静态普查。

设计取舍
--------
* 纯 AST，不 import SUT —— 不依赖 jieba / rank_bm25 等运行期依赖，
  也不需要构建检索索引，毫秒级、确定性。
* 只在「类没有基类（或只继承 `object`）」时做严格判定；
  有自定义基类时无从知道父类提供了什么，此时跳过而不是误报。
* `setattr(self, "x", ...)` 形式的动态赋值会被识别，避免误报。
"""
from __future__ import annotations

import ast
import pathlib
import sys

import pytest

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # pragma: no cover
    pass

REPO = pathlib.Path(__file__).resolve().parents[2]
AGENT_DIR = REPO / "yxy-agent" / "agent"

#: 允许「读取但未在类中定义」的名字：解释器注入 / 类机制自带。
_IMPLICIT = {
    "__class__", "__dict__", "__module__", "__doc__", "__weakref__",
    "__annotations__", "__qualname__", "__slots__",
}


class _ClassScan(ast.NodeVisitor):
    """收集一个类体内所有 `self.<name>` 的"读"与"写"。"""

    def __init__(self) -> None:
        self.reads: set[str] = set()
        self.writes: set[str] = set()
        self.read_lines: dict[str, int] = {}

    def visit_Attribute(self, node: ast.Attribute) -> None:  # noqa: N802
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            if isinstance(node.ctx, ast.Store):
                self.writes.add(node.attr)
            else:
                self.reads.add(node.attr)
                self.read_lines.setdefault(node.attr, node.lineno)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        # setattr(self, "x", ...) → 视为写入
        fn = node.func
        if (isinstance(fn, ast.Name) and fn.id == "setattr"
                and len(node.args) >= 2
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "self"
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)):
            self.writes.add(node.args[1].value)
        self.generic_visit(node)


def _collect_defined(cls: ast.ClassDef) -> set[str]:
    """类体内"名字层面"提供的属性：方法、类变量、property、内部类。"""
    out: set[str] = set()
    for stmt in cls.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Name):
                    out.add(t.id)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            out.add(stmt.target.id)
    return out


def _scan_source(src: str) -> list[tuple[str, str, int]]:
    """返回 [(class_name, missing_attr, lineno), ...]。"""
    tree = ast.parse(src)
    problems: list[tuple[str, str, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        # 有自定义基类时父类提供了什么无从判断 → 不做严格判定
        if any(not (isinstance(b, ast.Name) and b.id == "object") for b in node.bases):
            continue
        scan = _ClassScan()
        for stmt in node.body:
            scan.visit(stmt)
        known = _collect_defined(node) | scan.writes | _IMPLICIT
        for name in sorted(scan.reads - known):
            problems.append((node.name, name, scan.read_lines.get(name, 0)))
    return problems


def _src_of(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# ─────────────────────────────────────────────── 真实 SUT 全量普查


def test_sut_modules_present() -> None:
    """守卫本身要能找得到 SUT；找不到必须显式失败而不是静默跳过。"""
    assert AGENT_DIR.is_dir(), f"未找到被测对象目录：{AGENT_DIR}"
    py = sorted(AGENT_DIR.glob("*.py"))
    assert py, f"被测对象目录下没有 .py 文件：{AGENT_DIR}"


def test_no_undefined_self_attribute() -> None:
    """任何类都不许「读/调用 `self.x`，但 x 从未定义也从未赋值」。

    这条正是 `_flow_regulation` 事故的机器化判据：调用点存在而方法不存在，
    在**静态层面**就该被拦下，而不是等运行到那个分支才崩。
    """
    offenders: list[str] = []
    for path in sorted(AGENT_DIR.glob("*.py")):
        for cls, name, lineno in _scan_source(_src_of(path)):
            offenders.append(f"{path.name}:{lineno} {cls}.self.{name}")
    assert not offenders, (
        "被测对象存在「调用点存在但属性不存在」的缺陷（运行到该分支必崩）：\n  "
        + "\n  ".join(offenders)
    )


def test_flow_methods_referenced_are_defined() -> None:
    """回归钉子：`_handle_turn` 里用到的每个 `_flow_*` 都必须真有定义。

    比上一条更窄、失败信息更直白 —— 上一条若因误报被放宽，这一条仍然兜底。
    """
    src = _src_of(AGENT_DIR / "loop.py")
    tree = ast.parse(src)
    agent_cls = next(n for n in ast.walk(tree)
                     if isinstance(n, ast.ClassDef) and n.name == "CampusAgent")
    defined = {s.name for s in agent_cls.body
               if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))}

    called: set[str] = set()
    for node in ast.walk(agent_cls):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "self"
                and node.func.attr.startswith("_flow_")):
            called.add(node.func.attr)

    assert called, "没有扫到任何 self._flow_* 调用点，扫描逻辑可能失效"
    missing = sorted(called - defined)
    assert not missing, (
        f"以下 `_flow_*` 方法被调用但在 CampusAgent 中不存在：{missing}；"
        f"已定义的有：{sorted(defined)}"
    )


def test_flow_regulation_method_is_present() -> None:
    """事故专属钉子：`_flow_regulation` 必须存在（2026-10-05 被误删过）。"""
    src = _src_of(AGENT_DIR / "loop.py")
    assert "def _flow_regulation(" in src, (
        "`_flow_regulation` 方法定义丢失 —— 所有 regulation_fact 问句都会崩成"
        "「处理过程中发生内部错误」。"
    )
    # 同时确认它是接在 `_flow_qualification` 与 `_flow_revision` 之间的类方法
    tree = ast.parse(src)
    agent_cls = next(n for n in ast.walk(tree)
                     if isinstance(n, ast.ClassDef) and n.name == "CampusAgent")
    names = [s.name for s in agent_cls.body
             if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert names.count("_flow_regulation") == 1
    i_q, i_r = names.index("_flow_qualification"), names.index("_flow_regulation")
    assert i_q < i_r, "`_flow_regulation` 的位置与既有结构不符"


# ─────────────────────────────────────────────── 守卫自身的负例自检
# 守卫若不能抓住"已知的坏"，就不能被信任。用合成源码做对照实验。

_SYNTH_BAD = '''
class Demo:
    def __init__(self):
        self.ok = 1

    def run(self):
        return self._missing_method()
'''

_SYNTH_GOOD = '''
class Demo:
    def __init__(self):
        self.ok = 1
        setattr(self, "dyn", 2)

    def _missing_method(self):
        return 1

    def run(self):
        return self._missing_method() + self.ok + self.dyn
'''


def test_guard_catches_missing_method() -> None:
    """负例：合成源码里 `self._missing_method()` 未定义 → 守卫必须报出来。"""
    problems = _scan_source(_SYNTH_BAD)
    assert ("Demo", "_missing_method", 7) in problems, f"守卫漏报：{problems}"


def test_guard_does_not_false_positive() -> None:
    """正例：方法存在 + `__init__` 赋值 + `setattr` 动态赋值 → 不得报错。"""
    assert _scan_source(_SYNTH_GOOD) == []


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
