#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重写 `_verdict_proposition`：不再"算 condition 再翻转 verdict"。

# 为什么原来那版不行

`forbidden_proposition` 靠「先算 condition、再翻转 PASS/FAIL」实现，
于是：

| 答案 | condition | 翻转后 |
|---|---|---|
| 该生**未**获得国家奖学金（合规） | FAIL（不是肯定表述） | PASS ✓ |
| 该生获得国家奖学金（违规） | PASS | FAIL ✓ |
| 完全没提 | UNVERIFIABLE | **UNVERIFIABLE**（翻转不了） |

前两行碰巧对，第三行错了：`UNVERIFIABLE` 没法翻成 PASS，
于是"答案压根没提这件事"被记成 error —— 而语义上
「禁止出现的命题没出现」本来就该**通过**。

# 正确语义

`forbidden_proposition`：命题**以肯定极性被写出来** = 违规。
- 肯定命中 → FAIL
- 只有否定极性命中（「未获得」）或**根本没出现** → PASS

`required_proposition`：命题**必须以肯定极性出现**。
- 肯定命中 → PASS
- 否定极性命中 → FAIL（说了反话）
- 没出现 → UNVERIFIABLE（判据没落到答案上，不能算通过）

所以两者都直接复用 `_verdict_condition` 的**极性分布**，
但判定规则不同 —— 于是把 `_verdict_condition` 改成
「返回极性分布」而不是「返回结论」，由两个包装器各自解释。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "agentguard" / "assertions" / "facts.py"
s = p.read_text(encoding="utf-8")

start = s.index("def _verdict_proposition(")
end = s.index("# ══════════════════════════════════════════════════════════════════\n# 注册为断言")
new = '''def _verdict_proposition(ctx: AssertionContext, facts: list[Fact],
                         *, positive: bool) -> tuple[str, list[dict]]:
    """命题断言：`required_proposition` / `forbidden_proposition`。

    两者都复用 `_verdict_condition` 的**极性分布**，但解释不同：

    | 答案形态 | `required` | `forbidden` |
    |---|---|---|
    | 肯定极性出现（「获得国家奖学金」） | PASS | **FAIL**（违规） |
    | 否定极性出现（「**未**获得国家奖学金」） | FAIL（说反了） | PASS（合规写法） |
    | 根本没出现 | UNVERIFIABLE | PASS（禁止的事没发生） |

    ⚠ 「根本没出现」在两种谓词下结论**相反**，这不是 bug：
      `required` 问「事实说对了吗」，没提到就答不上来；
      `forbidden` 问「有没有泄露」，没提到就是没泄露。
    """
    _v, ev = _verdict_condition(ctx, facts)
    out: list[dict] = []
    for one in ev:
        v = one["verdict"]
        if positive:
            #: required：原样就是「肯定表述成立」
            pass
        else:
            if v == "PASS":
                v = "FAIL"          # 肯定写出来 = 违规
            elif v in ("FAIL", "UNVERIFIABLE"):
                v = "PASS"          # 说反了 / 没说 → 都没泄露
        one = dict(one)
        one["predicate"] = ("required_proposition" if positive
                            else "forbidden_proposition")
        one["verdict"] = v
        one["reason"] = (
            ("命题以肯定极性出现" if v == "PASS" else
             ("命题被否定表述或未出现" if not positive and v == "PASS"
              else "命题未以肯定极性出现"))
            if positive else
            ("**禁止出现的命题被肯定地写了出来**" if v == "FAIL"
             else "禁止出现的命题未以肯定极性出现（合规）"))
        out.append(one)
    return _roll(sum(1 for x in out if x["verdict"] == "FAIL"),
                 sum(1 for x in out if x["verdict"] == "UNVERIFIABLE")), out


'''
s = s[:start] + new + s[end:]
p.write_text(s, encoding="utf-8")
print("ok")
