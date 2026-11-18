#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""删掉重复注册的 `assert_semantic_facts`（第 944–956 行）。

为什么会有重复：`_fix_facts_entry.py` 按 `s.index(...)` 切片替换时，
起点落在 `_run_named` **之前**，于是它前面那一份 `assert_semantic_facts`
被保留了下来；后注册的覆盖先注册的，且它调用的 `_run_named`
签名已变 → 全部断言 error。

这类重复不会报错，只会让**行为取决于导入顺序**。
所以除了删，还要加一条测试：注册表里每个 kind 只能有一个函数。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
lines = p.read_text(encoding="utf-8").splitlines(keepends=True)

hits = [i for i, l in enumerate(lines)
        if l.startswith("def assert_semantic_facts(")]
assert len(hits) == 2, f"预期有 2 处定义，实际 {len(hits)}: {hits}"
# 删第二个定义及其上方的 @register 装饰器
start = hits[1]
if lines[start - 1].startswith("@register("):
    start -= 1
end = start
while end < len(lines) and not (lines[end].startswith("@register(")
                               or lines[end].startswith("def ")):
    end += 1
del lines[start:end]
p.write_text("".join(lines), encoding="utf-8")
print(f"已删除第 {start + 1}–{end} 行的重复定义")
