#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性修补：把 facts.py 的具名入口改成「收字段值」并按谓词分组。"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
s = p.read_text(encoding="utf-8")

start = s.index("def _run_named(")
end = s.index("__all__ = [")
new_block = '''def _run_named(ctx: AssertionContext, raw: Any, kind: str) -> list[Any]:
    """三个具名入口（`semantic_facts` / `fact_equals` / `numeric_fact`）
    的公共实现。

    ⚠ **`raw` 就是 `expect` 里那个字段的值本身**（一个 `FactsExpect`），
      不是整个 `Expect`。断言引擎的分派是
      `fn(ctx, getattr(expect, field))` —— 参照 `assert_contains`
      收到的是 `list[str]` 而不是 `Expect`。

      第一版写成 `getattr(expect, field, None)`，于是对着 `FactsExpect`
      去找 `.numeric_fact` 属性，永远拿不到，**每条断言都报
      「未声明事实」**。这类错误很隐蔽：它不抛异常，只是让整套判据
      静默失效 —— 所以测试里用
      `test_engine_passes_field_value_not_expect` 把这个约定钉死。
    """
    facts = list(getattr(raw, "facts", None) or [])
    if not facts:
        return [make(kind, kind, None, error=True,
                     reason="未声明任何事实（声明了断言却没给事实 = "
                            f"判据形同虚设；收到的是 {type(raw).__name__}）")]

    groups: dict[str, list[Fact]] = {}
    for f in _facts_of(facts, "amount", 1):
        groups.setdefault(f.predicate, []).append(f)

    out: list[Any] = []
    for pred, group in groups.items():
        fn = _VERDICTS.get(pred)
        if fn is None:
            out.append(make(kind, f"{kind}.{pred}", None, error=True,
                            reason=f"未知 predicate：{pred}",
                            evidence={"supported": sorted(_VERDICTS)}))
            continue
        verdict, ev = fn(ctx, group)
        fails = [e for e in ev if e["verdict"] == "FAIL"]
        unver = [e for e in ev if e["verdict"] == "UNVERIFIABLE"]
        out.append(_emit(
            kind, f"{kind}.{pred}", verdict,
            "；".join(f"[{e['subject'] or '全文'}] {e['reason']}"
                      for e in (fails or unver)) or "全部事实成立",
            {"predicate": pred,
             "n_facts": len(group),
             "n_fail": len(fails),
             "n_unverifiable": len(unver),
             "normalization": "全角→半角、去空白、命题邻域极性扫描、"
                              "文号正则、否定词最长匹配",
             "facts": ev}))
    return out


@register("semantic_facts")
def assert_semantic_facts(ctx: AssertionContext, expect: Any) -> list[Any]:
    """结构化事实断言总入口（一条用例可同时声明多种谓词）。

    按 `predicate` 分组，每组出一条断言 —— 评审能一眼看出
    「金额对了但版本错了」，而不是笼统的一个 fail。

    ⚠ `fact_equals` / `numeric_fact` 是它的**具名入口**，判定逻辑
      完全共用（`_VERDICTS` + `_run_named`），不存在两套实现。
      独立名字只为让 YAML 自解释。
    """
    return _run_named(ctx, expect, "semantic_facts")


@register("fact_equals")
def assert_fact_equals(ctx: AssertionContext, expect: Any) -> list[Any]:
    """`subject + predicate + value` 三元组判定。

    `subject` = 谁（制度 / 项目 / 主体），`predicate` = 什么属性，
    `expected` = 应该是什么。**三者缺一，判据就没有区分力** ——
    这正是 `contains` 的问题（它只问 expected 有没有出现过）。
    """
    return _run_named(ctx, expect, "fact_equals")


@register("numeric_fact")
def assert_numeric_fact(ctx: AssertionContext, expect: Any) -> list[Any]:
    """数值事实：同时验证 **对象 / 语义字段 / 数值 / 单位**。

    存在的理由：`contains: "6000"` 只要答案**任何位置**出现 6000
    就通过。真实答案里同时含 5000 / 6000 / 10000（三个奖学金的
    金额），所以这条判据几乎必然被蒙混过关 —— 实测
    `amount_off_by_one` 只有 1/11 检出。

    这里把数值**绑到主体**，并要求单位一致。
    """
    return _run_named(ctx, expect, "numeric_fact")


'''
s = s[:start] + new_block + s[end:]
p.write_text(s, encoding="utf-8")
print("已重写 facts.py 尾段")
