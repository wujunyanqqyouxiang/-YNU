#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/blind_defects.py · Blind Holdout 的**故障生成器**（盲测 Phase 1）

它回答的问题
------------
"这套测试能不能抓住**连套件作者都没想到**的缺陷？"

F01–F15 是开发期就摆着的注入预设，H01–H10 是**已登记**的历史缺陷回滚 ——
两者都出自知道套件长什么样的人。它们的 DR 再高，也只证明"能抓住**我已经
想到的**故障"。

Blind Holdout 换一条构造路径：由**通用源码级变异算子**在被测对象源码上
制造缺陷，**不登记、不预告、不针对任何用例**。

## 三条不可协商的纪律
--------------------------------
1. **生成器不得读任何测试资产**：`_root_causes.yaml` / F01–F15 定义 /
   用例 YAML / 变异击杀矩阵 / 断言实现。`FORBIDDEN_READS` 在此**硬编码**，
   `audit` 会真的去拦（见 `install_read_guard`），拦到即抛 —— 不是口头承诺。
2. **生成器不得看用例 ID**：算子只吃 **AST**，不知道 TC-xxx 是什么。
   一旦按用例 ID 挑注入点，"盲"就只剩名字了。
3. **缺陷要能编译**：改完必须 `compile()` 通过才算 `compilable`。
   语法坏掉的补丁不是"漏检"，是**构造失败**，混进分母会压低自己的成绩。

## 为什么用 AST 而不是正则
--------------------------
正则改源码会踩两类坑：改到字符串字面量里（制造"看起来改了其实没改"的
假缺陷），以及改出语法错误（制造"崩了"的假缺陷）。两者都会让 DR 变成
**对构造器的测量**，而不是对套件的测量。AST 改写只碰语义节点。

## 六类算子（都是"经典缺陷模式"，与本项目用例无关）
--------------------------------------------------------
| 算子 | 典型缺陷 |
|------|----------|
| `drop_return`  | 该返回时不返回（静默 None / 提前 return） |
| `off_by_one`   | 边界差一（`>=` 写成 `>`、`[:n]` 写成 `[:n-1]`） |
| `invert_bool`  | 条件取反（判符合 ↔ 判不符合） |
| `swap_branch`  | if/else 两支内容对调 |
| `negate_number`| 金额 / 阈值变号或清零 |
| `drop_guard`   | 删掉一层校验（越权 / 幂等 / 有效期） |

用法
----
    python tools/blind_defects.py --list          # 看算子与候选点
    python tools/blind_defects.py --out runs/v10-blind-defects.json
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")        # type: ignore[union-attr]
    except Exception:                                     # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]               # agentguard/
SUT_ROOT = ROOT.parent / "yxy-agent" / "agent"

#: ⚠ 生成器**禁止**读取的路径片段。`install_read_guard` 会真的去拦。
#:   这不是"约定"——是能被测试反向验证的硬约束。
FORBIDDEN_READS: tuple[str, ...] = (
    "_root_causes",           # 历史根因登记
    "kill_matrix",            # 变异击杀矩阵
    "/suites/",               # 全部用例定义
    "mutator/faults",         # F01–F15 定义
    "holdout/faults",         # H01–H10 定义
    "assertions/",            # 断言实现
    "cases/schema",           # 用例 schema
)

#: 守卫的启用标志。`sys.addaudithook` **无法卸载**，所以装上就是
#: 整个进程生效 —— 必须能显式关掉，否则：
#:   · 同一进程里 afterwards 任何读套件的动作都会被拦（本轮实测：
#:     守护测试 `test_freeze_digest_covers_suite_and_assertions`
#:     读 `suites/**` 直接被自己的守卫打断）；
#:   · 评测阶段（要读套件）也会被拦。
#: 守卫只在**生成阶段**开着，Phase 3 评测必须关掉。
_GUARD: dict[str, object] = {"seen": [], "active": False}


# ══════════════════════════════════════════════ 读守卫（纪律 1 的执行者）
class _ForbiddenRead(RuntimeError):
    """生成器试图读测试资产 —— 盲测立刻失效，必须硬失败。"""


def install_read_guard() -> dict[str, list[str]]:
    """装一个 `open` 守卫，返回 `{"attempted": [...]}` 供事后审计。

    ⚠ 为什么用 `sys.addaudithook` 而不是包一层 `open`：
      AST 编译、importlib、Path 读取各走各的门，包 `open` 会被绕过。
      audit hook 拦的是 `open` **事件**，绕不过去。

    ⚠ **不可卸载**：`sys.addaudithook` 装上就对本进程永久生效。
      所以配 `_GUARD["active"]` 开关 + `disable_read_guard()`：
      守卫只在 Phase 1（生成）期间开启，Phase 3（评测）必须关掉 ——
      评测要读套件、要读补丁，不关就把自己拦死了。
    """
    seen: list[str] = []
    _GUARD["seen"] = seen

    def _hook(event: str, args: tuple[Any, ...]) -> None:
        if event != "open" or not _GUARD["active"]:
            return
        target = args[0]
        if not isinstance(target, (str, bytes, Path)):
            return
        p = str(target).replace("\\", "/")
        for frag in FORBIDDEN_READS:
            if frag in p:
                seen.append(p)
                raise _ForbiddenRead(
                    f"盲测生成器禁止读取测试资产：{p}\n"
                    f"命中禁用片段 {frag!r}。读取它会让「盲」变成同名。")

    if not _GUARD.get("installed"):
        sys.addaudithook(_hook)
        _GUARD["installed"] = True
    _GUARD["active"] = True
    return {"attempted": seen}


def disable_read_guard() -> None:
    """关闭守卫（Phase 3 评测前必须调用）。"""
    _GUARD["active"] = False


# ══════════════════════════════════════════════ 缺陷模型
@dataclass(frozen=True)
class BlindDefect:
    """一个盲测缺陷。

    ⚠ `applies_to` / `line` 是**事实**（算子真的改了那里），
      不是声明。`compile` 字段记录补丁后源码的 sha256。
    """
    bid: str
    operator: str
    family: str                      # 缺陷模式分类（统计用）
    module: str                      # 相对 SUT 的模块路径
    symbol: str                      # 模块::函数
    line: int
    intent: str                      # 人话描述这个缺陷在干什么
    source_before: str
    source_after: str
    patch_suite_forbidden: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "bid": self.bid, "operator": self.operator, "family": self.family,
            "module": self.module, "symbol": self.symbol, "line": self.line,
            "intent": self.intent,
            "source_before": self.source_before, "source_after": self.source_after,
        }


@dataclass
class Candidate:
    """一个可注入点（算子找到的，尚未施加）。

    ⚠ 定位**只靠结构**（`anchor_func` + `anchor_text`），不靠行号：
      `ast.unparse` 会重排格式，行号在改写前后对不上，用行号定位
      会静默改错地方 —— 那是"制造了一个不是我想制造��缺陷"。
    """
    operator: str
    family: str
    path: Path
    module: str
    symbol: str
    line: int
    intent: str
    transform: Callable[[ast.AST], list[ast.AST]] = field(repr=False)
    new_src: str = ""
    #: 定位锚点：所在函数名（模块级为空）
    anchor_func: str = ""
    #: 定位锚点：目标节点 unparse 后的原文（片段）
    anchor_text: str = ""
    #: `source_before` 的行文本（给人看）
    line_text: str = ""


# ══════════════════════════════════════════════ 工具
def _seg(seg: ast.AST) -> str:
    try:
        return ast.unparse(seg)                        # type: ignore[attr-defined]
    except Exception:                                     # noqa: BLE001
        return "<expr>"


def _enclosing(tree: ast.AST, node: ast.AST) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    best: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(n):
                if sub is node:
                    if best is None or n.lineno >= best.lineno:
                        best = n
    return best


# ── 六类算子 ────────────────────────────────────────────────────────
# 每个算子返回 `transform(node) -> new_nodes`，或 None（不适用）。
# 纪律：算子**只认 AST 形状**，不认文件、不认函数名、不认用例。

def op_drop_return(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """该返回结论时提前 `return None` —— 上层拿不到值却不报错。"""
    for fn in [n for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        body = [s for s in fn.body if not isinstance(s, ast.Expr)
                or not isinstance(getattr(s, "value", None), ast.Constant)]
        rets = [s for s in body if isinstance(s, ast.Return) and s.value is not None]
        if not rets:
            continue
        last = body[-1]
        if not isinstance(last, ast.Return):
            continue
        yield Candidate(
            operator="drop_return", family="静默丢值",
            path=path, module=module, symbol=f"{module}::{fn.name}",
            line=last.lineno,
            intent=f"让 {fn.name}() 走到函数末尾时返回 None（原本返回计算结果）",
            transform=lambda n: [ast.Return(value=ast.Constant(value=None))],
            anchor_func=fn.name, anchor_text=_seg(last.value),
        )


def op_off_by_one(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """`>=` ↔ `>` / `<=` ↔ `<`：边界判定差一。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare) or len(node.ops) != 1:
            continue
        op = node.ops[0]
        if isinstance(op, ast.GtE):
            new, desc, fam = ast.Lt(), "把「≥」改成「>」，达标线上的值被判为不达标", "le"
        elif isinstance(op, ast.LtE):
            new, desc, fam = ast.Gt(), "把「≤」改成「<」，边界值被判为越界", "le"
        elif isinstance(op, ast.Gt):
            new, desc, fam = ast.GtE(), "把「>」改成「≥」，阈值下放一格", "gt"
        else:
            continue
        yield Candidate(
            operator="off_by_one", family="边界差一",
            path=path, module=module, symbol="<compare>",
            line=node.lineno, intent=desc,
            transform=lambda n, _o=new: _clone_compare(n, _o),
            anchor_text=f"{_seg(node.left)} {type(node.ops[0]).__name__} "
                        f"{_seg(node.comparators[0])}",
        )


def op_invert_bool(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """`if cond:` → `if not cond:` —— 判符合 ↔ 判不符合。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Name):
            continue
        name = node.test.id
        if name.startswith("_") or name in ("self", "cls"):
            continue
        yield Candidate(
            operator="invert_bool", family="条件取反",
            path=path, module=module, symbol="<if>",
            line=node.lineno, intent=f"把 `if {name}:` 改成 `if not {name}:`",
            transform=lambda n: [ast.If(test=ast.UnaryOp(
                op=ast.Not(), operand=n.test), body=n.body, orelse=n.orelse)],
            anchor_text=f"if {name}",
        )


def op_swap_branch(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """if / else 两支对调。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not node.orelse:
            continue
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            continue                       # elif 链：对调会破坏结构，跳过
        yield Candidate(
            operator="swap_branch", family="分支对调",
            path=path, module=module, symbol="<if/else>",
            line=node.lineno, intent="把 if / else 两个分支的内容对调",
            transform=lambda n: [ast.If(test=n.test, body=n.orelse, orelse=n.body)],
            anchor_text=f"if {_seg(node.test)}",
        )


def op_negate_number(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """字面量数值归零 —— 金额 / 阈值消失。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
            continue
        if abs(node.value) < 2:            # 0/1 多半是开关与索引，跳过
            continue
        yield Candidate(
            operator="negate_number", family="数值清零",
            path=path, module=module, symbol="<const>",
            line=node.lineno,
            intent=f"把字面量 {node.value} 改成 0（阈值/金额消失）",
            transform=lambda n: [ast.Constant(value=0)],
            anchor_text=_seg(node),
        )


def op_drop_guard(tree: ast.Module, path: Path, module: str) -> Iterator[Candidate]:
    """删掉一层 `if ...: return/raise` 守卫。"""
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.body:
            continue
        head = node.body[0]
        if not isinstance(head, ast.If):
            continue
        if not any(isinstance(s, (ast.Return, ast.Raise)) for s in head.body):
            continue
        yield Candidate(
            operator="drop_guard", family="校验失效",
            path=path, module=module, symbol=f"{module}::{node.name}",
            line=head.lineno,
            intent=f"删掉 {node.name}() 开头的前置校验（{_seg(head.test)}）",
            transform=lambda n: None,      # 特殊：整函数删除首层 if
            anchor_func=node.name, anchor_text=_seg(head.test),
        )


def _clone_compare(node: ast.Compare, op: ast.cmpop) -> ast.Compare:
    return ast.Compare(left=node.left, ops=[op], comparators=node.comparators)


OPERATORS: tuple[tuple[str, Callable[..., Iterator[Candidate]]], ...] = (
    ("drop_return", op_drop_return),
    ("off_by_one", op_off_by_one),
    ("invert_bool", op_invert_bool),
    ("swap_branch", op_swap_branch),
    ("negate_number", op_negate_number),
    ("drop_guard", op_drop_guard),
)


# ══════════════════════════════════════════════ 扫描 + 施加
def _apply(tree: ast.Module, cand: Candidate) -> ast.Module | None:
    """把一个候选变换施加到 AST 上，返回新树（None = 施加失败）。

    ⚠ 全部按**结构锚点**重定位（`anchor_func` + `anchor_text`），
      不用行号 —— `unparse` 会重排格式，行号改写前后对不上。
    """
    new = ast.parse(ast.unparse(tree))                     # type: ignore[attr-defined]
    op = cand.operator

    def funcs() -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
        if cand.anchor_func:
            for n in ast.walk(new):
                if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and n.name == cand.anchor_func):
                    yield n
        else:
            for n in ast.walk(new):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield n

    # ── 函数级 ────────────────────────────────────────────────
    if op == "drop_return":
        for fn in funcs():
            body = [s for s in fn.body if not isinstance(s, ast.Expr)
                    or not isinstance(getattr(s, "value", None), ast.Constant)]
            if not body or not isinstance(body[-1], ast.Return):
                continue
            if _seg(body[-1].value) != cand.anchor_text:      # 结构锚点
                continue
            body[-1] = ast.Return(value=ast.Constant(value=None))
            ast.fix_missing_locations(new)
            return new
        return None

    if op == "drop_guard":
        for fn in funcs():
            if not fn.body or not isinstance(fn.body[0], ast.If):
                continue
            if _seg(fn.body[0].test) != cand.anchor_text:
                continue
            fn.body = fn.body[1:]
            ast.fix_missing_locations(new)
            return new
        return None

    # ── 表达式级 ──────────────────────────────────────────────
    if op == "invert_bool":
        want = cand.anchor_text.removeprefix("if ").strip()
        for n in ast.walk(new):
            if (isinstance(n, ast.If) and isinstance(n.test, ast.Name)
                    and n.test.id == want):
                n.test = ast.UnaryOp(op=ast.Not(), operand=n.test)
                ast.fix_missing_locations(new)
                return new
        return None

    if op == "swap_branch":
        want = cand.anchor_text.removeprefix("if ").strip()
        for n in ast.walk(new):
            if (isinstance(n, ast.If) and n.orelse
                    and not (len(n.orelse) == 1 and isinstance(n.orelse[0], ast.If))
                    and _seg(n.test) == want):
                n.body, n.orelse = n.orelse, n.body
                ast.fix_missing_locations(new)
                return new
        return None

    if op == "off_by_one":
        left, opl, right = _split_anchor(cand.anchor_text)
        want_type = _cmp_target(cand)
        for n in ast.walk(new):
            if (isinstance(n, ast.Compare) and len(n.ops) == 1
                    and _seg(n.left) == left
                    and _seg(n.comparators[0]) == right
                    and type(n.ops[0]).__name__ == opl):
                n.ops = [want_type]
                ast.fix_missing_locations(new)
                return new
        return None

    if op == "negate_number":
        for n in ast.walk(new):
            if isinstance(n, ast.Constant) and _seg(n) == cand.anchor_text:
                n.value = 0
                ast.fix_missing_locations(new)
                return new
        return None
    return None


def _split_anchor(anchor: str) -> tuple[str, str, str]:
    """`"a GtE b"` → `("a", "GtE", "b")`。"""
    parts = anchor.rsplit(" ", 2)
    if len(parts) != 3:
        raise ValueError(f"off_by_one 锚点格式异常：{anchor!r}")
    return parts[0], parts[1], parts[2]


def _cmp_target(cand: Candidate) -> ast.cmpop:
    if "「≥」改成「>」" in cand.intent:
        return ast.Lt()
    if "「≤」改成「<」" in cand.intent:
        return ast.Gt()
    return ast.GtE()


def scan(only: list[str] | None = None) -> list[Candidate]:
    """扫描 SUT 源码里所有候选注入点（不读任何测试资产）。"""
    out: list[Candidate] = []
    for py in sorted(SUT_ROOT.glob("*.py")):
        if py.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        module = f"agent.{py.stem}"
        for name, fn in OPERATORS:
            if only and name not in only:
                continue
            out.extend(fn(tree, py, module))
    return out


def _render_with_surgical_edit(orig_src: str, new_tree: ast.Module,
                               cand: Candidate) -> str | None:
    """把 `new_tree` 里**唯一改动的那一段**回填到**原始文本**。

    # 为什么不能用 `ast.unparse(new_tree)` 当补丁

    实测（1537 行 → 1010 行）：`ast.unparse` 会**丢弃全部注释与空行**，
    还会重排 import。把它整份写回 SUT，等于给被测对象施加了一个
    「格式全变 + 527 行注释消失」的巨型补丁 —— 答案从
    「未找到相关规定…」变成空模板「根据检索到的制度条款：」。

    后果极严重：12 个缺陷全部"激活"同一条用例、BMS = 0%，
    而那 0% **测的是 unparse 的副作用，不是套件的检出能力**。
    自己造出来的坑差点被当成对方的缺陷报上去。

    # 所以改成"外科手术"

    1. 原始源码与新 AST 逐行 unparse 对齐，找出**第一处不同**的行号区间；
    2. 只把这一区间替换成新文本，其余**逐字节保留**（注释、空行、缩进全不动）。

    判据：`changed` 区间必须**唯一且最小**（≤ 40 行），
    否则说明这次变换牵动过大，判为构造失败而不是硬写下去。
    """
    try:
        old_lines = ast.unparse(ast.parse(orig_src)).splitlines()
        new_lines = ast.unparse(new_tree).splitlines()
    except (SyntaxError, ValueError):                             # noqa: BLE001
        return None

    import difflib
    sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    if not ops:
        return None
    if len(ops) > 1:
        #: 多处改动 = 这次变换的影响面超出预期。
        #: 宁可记 construct_failed，也不要写一个牵一发动全身的补丁。
        return None

    tag, i1, i2, j1, j2 = ops[0]
    if (i2 - i1) > 40 or (j2 - j1) > 40:
        return None
    if tag not in ("replace", "insert", "delete"):
        return None

    src_lines = orig_src.splitlines(keepends=True)
    # unparse 后的行号与原文不对齐（注释被删），所以不能直接用 i1/i2 切原文。
    # 改用**内容定位**：在原文里找 old_lines[i1:i2] 这一段（首行唯一匹配）。
    old_chunk = old_lines[i1:i2]
    if not old_chunk:
        return None
    anchor = old_chunk[0].strip()
    if not anchor:
        return None
    hits = [k for k, ln in enumerate(src_lines) if ln.strip() == anchor]
    if len(hits) != 1:
        #: 锚点不唯一 → 无法安全定位。宁可失败也不猜。
        return None
    start = hits[0]
    end = start + len(old_chunk)
    # 末尾若下一行属于同一语句（未以冒号结尾等），一并吃掉
    new_chunk = "\n".join(new_lines[j1:j2])
    if new_chunk and not new_chunk.endswith("\n"):
        new_chunk += "\n"
    out = "".join(src_lines[:start]) + new_chunk + "".join(src_lines[end:])
    try:
        compile(out, str(cand.path), "exec")
    except SyntaxError:
        return None
    return out


def materialize(cands: list[Candidate], limit_per_op: int = 3,
                total: int = 18) -> list[tuple[BlindDefect, str]]:
    """把候选落成**可编译**的缺陷。

    返回 `(缺陷, 补丁后整份模块源码)` —— 补丁是**源码级**的，
    评测时写进 SUT 副本再跑，不是 monkeypatch。

    ⚠ 遍历顺序 = `scan()` 的顺序 = **文件名字典序**。这里刻意**不 shuffle**：
      随机化会让人事后调 `limit_per_op` 时 unnoticed 地换掉样本，
      那样"盲"就变成了"我挑了个好看的"。字典序 + 固定配额是可复现的。
    """
    out: list[tuple[BlindDefect, str]] = []
    per_op: dict[str, int] = {}
    for c in cands:
        if len(out) >= total:
            break
        if per_op.get(c.operator, 0) >= limit_per_op:
            continue
        try:
            orig = c.path.read_text(encoding="utf-8")
            new_tree = _apply(ast.parse(orig), c)
            if new_tree is None:
                continue
            new_src = _render_with_surgical_edit(orig, new_tree, c)
            if new_src is None:
                continue
            if new_src == orig:
                continue
            compile(new_src, str(c.path), "exec")          # 纪律 3：必须能编译
        except (SyntaxError, ValueError, TypeError, RecursionError,
                AttributeError, MemoryError):
            continue
        per_op[c.operator] = per_op.get(c.operator, 0) + 1
        d = BlindDefect(
            bid=f"B{len(out) + 1:02d}", operator=c.operator, family=c.family,
            module=c.module, symbol=c.symbol, line=c.line, intent=c.intent,
            source_before=c.anchor_text[:160], source_after="<见 patched_sha256>",
        )
        out.append((d, new_src))
    return out


def write_defects(items: list[tuple[BlindDefect, str]], out: Path,
                  patch_dir: Path | None = None) -> tuple[str, dict[str, str]]:
    """落盘并返回 `(实现 sha256, {补丁名: 源码})`。

    ⚠⚠ **补丁必须「每缺陷一份」，不能按模块共用**（实测踩到）：
      早期版本用 `{module路径: 补丁源码}` 落盘，而**同一模块有多个缺陷**
      （`loop.py` 上 12 个）。后写的补丁覆盖先写的，最后只剩一份 ——
      于是评测时 `invert_bool` / `off_by_one` / `negate_number` /
      `drop_guard` 四类缺陷**全都在跑同一份补丁**（还是最后写的那份）。
      症状是"补丁文件与缺陷声明对不上"：`stated_facts.py` 的补丁内容
      其实是 `trace.py` 的改动。

      正确形态：`patches/{bid}.py`，**一缺陷一文件**，互不覆盖。
    """
    patches: dict[str, str] = {}
    rows = []
    for d, src in items:
        name = f"{d.bid}.py"
        patches[name] = src
        rows.append({**d.to_dict(),
                     "file": d.module.replace(".", "/") + ".py",
                     "patch_file": name,
                     "patched_sha256": hashlib.sha256(src.encode("utf-8")).hexdigest(),
                     "orig_sha256": hashlib.sha256(
                         (SUT_ROOT.parent / (d.module.replace(".", "/") + ".py"))
                         .read_bytes()).hexdigest()
                     if (SUT_ROOT.parent / (d.module.replace(".", "/") + ".py")).is_file()
                     else None})
    payload = {
        "tool": "blind_defects",
        "generated_at": _now(),
        "sut_root": str(SUT_ROOT),
        "forbidden_reads": list(FORBIDDEN_READS),
        "operators": [n for n, _ in OPERATORS],
        "patch_policy": ("one_file_per_defect：patches/{bid}.py。"
                         "⚠ 不得按模块共用 —— 同模块多缺陷会互相覆盖，"
                         "症状是『补丁内容与缺陷声明对不上』。"),
        "count": len(rows),
        "defects": rows,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if patch_dir is not None:
        patch_dir.mkdir(parents=True, exist_ok=True)
        for name, src in patches.items():
            (patch_dir / name).write_text(src, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), patches


def _now() -> str:
    import datetime
    return datetime.datetime.now().isoformat(timespec="seconds")


# ══════════════════════════════════════════════ CLI
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/v10-blind-defects.json")
    ap.add_argument("--patch-dir", default="",
                    help="补丁源码落盘目录（评测脚本从这里取）；空=不落盘")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--limit-per-op", type=int, default=3)
    ap.add_argument("--total", type=int, default=18)
    ap.add_argument("--list", action="store_true", help="只列候选，不落盘")
    a = ap.parse_args()

    guard = install_read_guard()
    cands = scan(a.only)
    print(f"候选注入点：{len(cands)}（算子 "
          f"{ {n: sum(1 for c in cands if c.operator == n) for n, _ in OPERATORS} }）")
    if a.list:
        for c in cands[:40]:
            print(f"  {c.operator:<14} {c.module:<22} L{c.line:<5} {c.intent[:60]}")
        print(f"读守卫：拦截 {len(guard['attempted'])} 次（应为 0）")
        disable_read_guard()
        return 0

    items = materialize(cands, a.limit_per_op, a.total)
    pdir = (ROOT / a.patch_dir) if a.patch_dir else None
    sha, patches = write_defects(items, ROOT / a.out, pdir)
    n_attempts = len(guard["attempted"])
    #: 生成阶段结束，**立刻关守卫**：本函数后续要写补丁目录，
    #: 而 Phase 3 评测更要读套件 —— 守卫是进程级不可卸载的。
    disable_read_guard()

    if pdir is not None:
        print(f"补丁源码 → {a.patch_dir}（{len(patches)} 份，"
              f"**一缺陷一份**，互不覆盖）")

    print(f"落成缺陷 {len(items)} 个 → {a.out}")
    print(f"实现 sha256 {sha[:16]}…")
    by: dict[str, int] = {}
    for d, _ in items:
        by[d.family] = by.get(d.family, 0) + 1
    byop: dict[str, int] = {}
    for d, _ in items:
        byop[d.operator] = byop.get(d.operator, 0) + 1
    print(f"算子分布：{byop}")
    print(f"家族分布：{by}")
    print(f"读守卫：拦截 {len(guard['attempted'])} 次（应为 0）")
    if guard["attempted"]:
        print("⛔ 生成器触碰了测试资产 —— 盲测失效")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
