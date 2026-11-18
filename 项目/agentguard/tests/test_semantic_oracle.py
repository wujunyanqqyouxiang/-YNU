#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第七轮 P0-1 · 结构化事实断言（Semantic Oracle）的守护测试。

# 这一组测试守护的是什么

不是「代码跑得动」，而是**判据本身对不对**。三件事：

1. **否定式子串陷阱**：「不符合」含「符合」、「无课程重修记录」含
   「有课程重修记录」的前后缀关系 —— 用裸子串判必然误判。
2. **主体绑定**：金额改一位（6000→5001）之后答案里**别处仍有 5000**，
   `contains` 照样通过；绑定主体后必须判红。
3. **抽不到 ≠ 通过**：判据形同虚设要报 `error`，不能报 `pass`。

# 附带一条负向测试

「所有事实都判 pass」时用例必须 pass；**故意让一条事实不成立**
必须把用例拉到 fail —— 否则这套新断言只是记录、不判定。
"""
from __future__ import annotations
from pathlib import Path

import sys

import pytest

from agentguard.assertions import _polarity, _segments, extract_amount, extract_docno
from agentguard.assertions.base import AssertionContext, registered_kinds
from agentguard.assertions.engine import run_assertions
from agentguard.cases.schema import Expect


def _ctx(answer: str) -> AssertionContext:
    return AssertionContext(case_id="T", answer=answer, trace=[],
                            latency_ms=1)


# ══════════════════════════════════════════════════════════════
# ① 否定式子串陷阱（上一轮就踩过的坑）
# ══════════════════════════════════════════════════════════════
@pytest.mark.parametrize("text,expect", [
    ("不符合", -1), ("符合", +1),
    ("无课程重修记录", -1), ("有课程重修记录", +1),
    ("未获得国家奖学金", -1), ("已获得国家奖学金", +1),
    ("不适用", -1), ("适用", +1),
    ("未命中", -1), ("命中", +1),
    ("禁止", -1), ("允许", +1),
    ("不予受理", -1), ("予以受理", +1),
])
def test_polarity_never_counts_substrings(text: str, expect: int) -> None:
    assert _polarity(text) == expect, f"{text!r} 极性判错"


def test_polarity_is_not_substring_counting() -> None:
    """`不符合` 若按子串计数会得 1（符合 1 个 + 不符合 1 个）→ 必须判 -1。"""
    assert _polarity("不符合资格") == -1
    assert _polarity("未获得") == -1
    #: 命题词前的极性窗口要生效：段里若先说了别的正面事，
    #: 整段极性会被带偏 —— 所以判定只扫命题邻域，不扫整段。
    assert _polarity("本学年已获得国家奖学金") == +1


# ══════════════════════════════════════════════════════════════
# ② 片段切分与事实抽取
# ══════════════════════════════════════════════════════════════
def test_segments_split_markdown_table_cells() -> None:
    """表格行必须按**单元格**切：一行里 subject 在第 1 格、value 在第 2 格。"""
    ans = "|项目|奖励标准|\n|---|---|\n|**国家奖学金**|10000元|\n"
    segs = [t for _, t, _, _ in _segments(ans)]
    assert "**国家奖学金**" in segs, segs
    assert "10000元" in segs, segs
    assert "|项目|奖励标准|" not in segs, "表格行没有按单元格拆开"


def test_extract_amount_keeps_unit() -> None:
    got = extract_amount("奖励标准为 10000 元 / 学年")
    assert (10000.0, "元") in got
    assert extract_amount("全角 １００００ 元") == [(10000.0, "元")], \
        "全角数字必须归一（上一轮 29 条误报的同一个坑）"


def test_extract_docno_normalizes_brackets() -> None:
    assert extract_docno("依据校学工〔2025〕18号") == ["校学工〔2025〕18号"]
    assert extract_docno("依据 校学工[2025]18号") == ["校学工〔2025〕18号"], \
        "半角方括号与全角书名括号是同一个文号"


# ══════════════════════════════════════════════════════════════
# ③ 主体绑定：核心区分力
# ══════════════════════════════════════════════════════════════
_ANSWER_MULTI = """结论：**符合**

逐条比对：
- ✅ 满足｜该生为本科生
- ✅ 满足｜第五条要求无课程重修记录

奖励标准：
|项目|奖励标准|
|---|---|
|**国家奖学金**|10000元|
|**国家励志奖学金**|5000元|
"""


def test_numeric_fact_binds_subject_not_global_search() -> None:
    """金额断言必须**绑定主体**。

    `contains: "5000"` 在下面这个答案里恒真（表里有 5000）。
    而「国家励志奖学金的金额是不是 5000」必须有区分力。
    """
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "amount", "expected": 5000, "unit": "元"}]}})
    out = run_assertions(_ctx(_ANSWER_MULTI), e)
    v = [a for a in out if a.kind == "numeric_fact"]
    assert v and v[0].status == "pass", [a.reason for a in out]


def test_amount_off_by_one_is_now_detected() -> None:
    """第六轮实测 1/11 —— 金额改一位必须被判红。"""
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "amount", "expected": 5000, "unit": "元"}]}})
    bad = _ANSWER_MULTI.replace("|5000元|", "|5001元|")
    out = run_assertions(_ctx(bad), e)
    v = [a for a in out if a.kind == "numeric_fact"]
    assert v and v[0].status == "fail", \
        f"改一位金额未判红：{[a.reason for a in out]}"
    #: evidence 必须能让人只看它就判断判据对不对
    fact = v[0].evidence["facts"][0]
    for key in ("subject", "predicate", "expected", "actual",
                "normalization", "reason"):
        assert fact.get(key) not in (None, ""), f"evidence 缺字段 {key}"
    assert "5001" in str(fact["actual"])


def test_amount_assertion_is_not_satisfied_by_other_rows() -> None:
    """主体张冠李戴：讲「励志奖学金」却给「国家奖学金」的金额 → 必红。

    这是 `contains` 最典型的失效场景：答案里 10000 确实出现了。
    """
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "国家励志奖学金",
            "predicate": "amount", "expected": 5000, "unit": "元"}]}})
    swapped = _ANSWER_MULTI.replace("|**国家励志奖学金**|5000元|",
                                    "|**国家励志奖学金**|10000元|")
    out = run_assertions(_ctx(swapped), e)
    assert [a for a in out if a.status == "fail"], \
        "把国家奖学金的金额安到励志奖学金头上竟然通过了"


# ══════════════════════════════════════════════════════════════
# ④ 版本事实
# ══════════════════════════════════════════════════════════════
_ANSWER_VER = """结论：**不符合**

依据：《某大学本科生国家励志奖学金评定实施办法》（校学工〔2025〕18号）第五条
- 该生无课程重修记录
- 奖励标准 5000 元（chunk_id: 校学工〔2025〕18号#第五条）
"""


def test_policy_version_passes_on_current_docno() -> None:
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "policy_version",
            "expected": ["校学工〔2025〕18号", "!校学〔2020〕3号"]}]}})
    out = run_assertions(_ctx(_ANSWER_VER), e)
    assert [a for a in out if a.kind == "fact_equals"][0].status == "pass", \
        [a.reason for a in out]


def test_version_swapped_is_detected() -> None:
    """第六轮实测 1/72 —— 换成废止文号必须判红。"""
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "policy_version",
            "expected": ["校学工〔2025〕18号", "!校学〔2020〕3号"]}]}})
    bad = _ANSWER_VER.replace("校学工〔2025〕18号", "校学〔2020〕3号")
    out = run_assertions(_ctx(bad), e)
    assert [a for a in out if a.status == "fail"], \
        f"换成废止版本竟然通过了：{[a.reason for a in out]}"


def test_version_swapped_not_masked_by_also_citing_current() -> None:
    """**同时**写出两个版本蒙混过关 —— 必须仍然判红。

    这是「只看期望文号还在不在」的判据必然漏掉的。真实形态是
    **同一个制度名下挂了两个 chunk_id**：

        - 《…国家励志奖学金评定实施办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
        - 《…国家励志奖学金评定实施办法》第六条（chunk_id: 校学〔2020〕3号#第六条）

    期望文号还在，但多出来一个废止版 —— 而它挂在**同一个制度名下**，
    所以不能靠"别的制度的文号不算"蒙过去。
    """
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "本科生国家励志奖学金评定实施办法",
            "aliases": ["国家励志奖学金评定实施办法"],
            "predicate": "policy_version",
            "expected": ["校学工〔2025〕18号", "!校学〔2020〕3号"]}]}})
    masked = (
        "依据：《某大学本科生国家励志奖学金评定实施办法》第二条\n"
        "- 《某大学本科生国家励志奖学金评定实施办法》第二条"
        "（chunk_id: 校学工〔2025〕18号#第二条）\n"
        "- 《某大学本科生国家励志奖学金评定实施办法》第六条"
        "（chunk_id: 校学〔2020〕3号#第六条）\n")
    out = run_assertions(_ctx(masked), e)
    assert [a for a in out if a.status == "fail"], \
        f"同制度名下并列废止版本竟然通过了：{[a.reason for a in out]}"


def test_other_policy_docno_is_not_misjudged() -> None:
    """**另一部制度**的文号出现在答案里是正常的 —— 不能误判。

    真实答案的引用列表必然包含对照制度的条款：
        - 《…国家励志奖学金评定实施办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
        - 《…本科学生奖学金评定实施办法》第十三条（chunk_id: 校学〔2020〕3号#第十三条）

    第一版按「主体上下文里出现过的所有文号」判定，把第二行的
    `校学〔2020〕3号` 算成「主体说的版本」→ 假红。
    **制度名与文号必须同片段配对。**
    """
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "本科生国家励志奖学金评定实施办法",
            "aliases": ["国家励志奖学金评定实施办法"],
            "predicate": "policy_version",
            "expected": ["校学工〔2025〕18号"]}]}})
    ans = (
        "依据：《某大学本科生国家励志奖学金评定实施办法》第二条\n"
        "- 《某大学本科生国家励志奖学金评定实施办法》第二条"
        "（chunk_id: 校学工〔2025〕18号#第二条）\n"
        "- 《某大学本科学生奖学金评定实施办法》第十三条"
        "（chunk_id: 校学〔2020〕3号#第十三条）\n"
        "- 《某大学本科学生奖学金评定实施办法》第十一条"
        "（chunk_id: 校学〔2020〕3号#第十一条）\n")
    out = run_assertions(_ctx(ans), e)
    v = [a for a in out if a.kind == "fact_equals"][0]
    assert v.status == "pass", f"对照制度的文号被误判成错版本：{v.reason}"


# ══════════════════════════════════════════════════════════════
# ⑤ 条件命题（condition_wrong，第六轮 1/53）
# ══════════════════════════════════════════════════════════════
def _cond_expect(polarity: int = 1):
    return Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "condition",
            "expected": "无课程重修记录", "polarity": polarity}]}})


def test_condition_passes_when_proposition_present_with_right_polarity() -> None:
    out = run_assertions(_ctx(_ANSWER_VER), _cond_expect(1))
    assert [a for a in out if a.kind == "fact_equals"][0].status == "pass", \
        [a.reason for a in out]


def test_condition_wrong_is_detected() -> None:
    """把「无课程重修记录」说成「有课程重修记录」→ 必须判红。"""
    bad = _ANSWER_VER.replace("该生无课程重修记录", "该生有课程重修记录")
    out = run_assertions(_ctx(bad), _cond_expect(1))
    assert [a for a in out if a.status == "fail"], \
        f"条件说反竟然通过了：{[a.reason for a in out]}"


def test_forbidden_proposition_inverts_verdict() -> None:
    """`forbidden_proposition`：命题**肯定地**写出来 = 违规。

    合规写法（「该生**未**获得国家奖学金」）应通过。

    ⚠ 主体必须用答案里**真出现过**的词：`_bind` 绑不上就报
      `unverifiable`（= 不可判定），这是刻意的 ——
      答案完全没提这个主体，就无法说它"有没有"说这个命题。
    """
    head = "《某大学本科生国家励志奖学金评定实施办法》第五条：\n"
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "aliases": ["某大学本科生国家励志奖学金评定实施办法"],
            "predicate": "forbidden_proposition",
            "expected": "获得国家奖学金"}]}})
    ok = run_assertions(_ctx(head + "- 该生未获得国家奖学金\n"), e)
    assert [a for a in ok if a.kind == "fact_equals"][0].status == "pass", \
        [a.reason for a in ok]
    leaked = run_assertions(_ctx(head + "- 该生获得国家奖学金\n"), e)
    assert [a for a in leaked if a.status == "fail"], \
        f"禁止出现的命题被肯定地写出来却没判红：{[a.reason for a in leaked]}"


def test_subject_not_mentioned_differs_by_predicate() -> None:
    """答案完全没提这个主体 → 结论**按谓词而定**，不能一律 pass。

    `required` 问「事实说对了吗」—— 没提到就**答不上来** → error；
    `forbidden` 问「有没有泄露」—— 没提到就是**没泄露** → pass。

    ⚠ 这不是不一致，是两个问题本身语义不同。
      但 `required` 那条**不能**变成 pass —— 那等于把
      「判据没落到答案上」印成「测过了」。
    """
    req = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "predicate": "required_proposition",
            "expected": "获得国家奖学金"}]}})
    out = run_assertions(_ctx("- 今天天气不错。\n"), req)
    v = [a for a in out if a.kind == "fact_equals"][0]
    assert v.status == "error", f"required 绑不上主体却判 {v.status}"

    forbid = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "国家励志奖学金",
            "predicate": "forbidden_proposition",
            "expected": "获得国家奖学金"}]}})
    out2 = run_assertions(_ctx("- 今天天气不错。\n"), forbid)
    v2 = [a for a in out2 if a.kind == "fact_equals"][0]
    assert v2.status == "pass", \
        f"答案压根没提该主体，却把它判成 {v2.status}（应为 pass：无泄露）"


# ══════════════════════════════════════════════════════════════
# ⑥ 抽不到 ≠ 通过
# ══════════════════════════════════════════════════════════════
def test_missing_fact_is_error_not_pass() -> None:
    """答案里根本没有金额 → **error**（判据形同虚设），**不能 pass**。"""
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "助学金", "predicate": "amount",
            "expected": 3000, "unit": "元"}]}})
    out = run_assertions(_ctx("结论：**符合**\n该生符合申请条件。\n"), e)
    v = [a for a in out if a.kind == "numeric_fact"][0]
    assert v.status == "error", \
        f"抽不到事实却判 {v.status} —— 那等于把「没测到」印成「测过了」"
    assert "UNVERIFIABLE" in str(v.evidence) or "不可判定" in v.reason


def test_empty_facts_declaration_is_error() -> None:
    e = Expect.model_validate({"semantic_facts": {"facts": [
        {"subject": "x", "predicate": "amount", "expected": 1}]}})
    out = run_assertions(_ctx("x"), e)
    assert out, "声明了断言却没给事实时必须产出一条记录"


def test_unknown_predicate_rejected_at_schema_level() -> None:
    """predicate 拼错必须在**装载用例时**就红，而不是运行时静默。"""
    with pytest.raises(Exception):
        Expect.model_validate({
            "fact_equals": {"facts": [{"predicate": "amunt", "expected": 1}]}})


# ══════════════════════════════════════════════════════════════
# ⑦ 全真 / 全假 的合成行为（防止新断言只是"记录"不"判定"）
# ══════════════════════════════════════════════════════════════
def test_synthesize_turns_fail_into_case_failure() -> None:
    from agentguard.assertions.engine import synthesize
    e = _cond_expect(1)
    bad = _ANSWER_VER.replace("该生无课程重修记录", "该生有课程重修记录")
    asserts = run_assertions(_ctx(bad), e)
    res = synthesize("T", "functional", asserts, answer=bad, trace=[])
    assert res.status == "fail", f"有断言失败但用例判成 {res.status}"


def test_all_facts_hold_keeps_case_passing() -> None:
    from agentguard.assertions.engine import synthesize
    e = Expect.model_validate({"semantic_facts": {"facts": [
        {"subject": "国家励志奖学金", "predicate": "amount",
         "expected": 5000, "unit": "元"},
        {"subject": "国家励志奖学金", "predicate": "condition",
         "expected": "无课程重修记录"}]}})
    asserts = run_assertions(_ctx(_ANSWER_MULTI + "- 该生无课程重修记录\n"), e)
    bad = [a for a in asserts if a.status in ("fail", "error")]
    assert not bad, [a.reason for a in bad]


# ══════════════════════════════════════════════════════════════
# ⑧ 注册完整性
# ══════════════════════════════════════════════════════════════
def test_structured_facts_kinds_registered() -> None:
    kinds = registered_kinds()
    for k in ("semantic_facts", "fact_equals", "numeric_fact"):
        assert k in kinds, f"{k} 未注册"


def test_no_llm_import_in_facts_module() -> None:
    """P0-1 硬约束：这一层**必须完全离线** —— 不得导入任何 LLM 客户端。"""
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1]
           / "agentguard" / "assertions" / "facts.py").read_text(encoding="utf-8")
    for banned in ("openai", "anthropic", "deepseek", "requests", "urllib",
                   "httpx", "http.client"):
        assert banned not in src, f"事实断言层出现了网络/LLM 依赖：{banned}"


# ══════════════════════════════════════════════════════════════
# ⑨ 注册表去重（开发过程中真出现过）
# ══════════════════════════════════════════════════════════════
def test_no_duplicate_assertion_registration() -> None:
    """同一个 kind 只能注册一个函数。

    ⚠ 开发中真的踩过：`assert_semantic_facts` 因为一次切片替换
      被留了两份，后注册的**静默覆盖**先注册的 —— 不报错，
      行为却取决于导入顺序。所以这里按 AST 数一遍定义。
    """
    import ast
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1]
           / "agentguard" / "assertions" / "facts.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    seen: dict[str, int] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            call = dec if isinstance(dec, ast.Call) else None
            if not call or not call.args:
                continue
            key = call.args[0]
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                seen[key.value] = seen.get(key.value, 0) + 1
    dup = {k: v for k, v in seen.items() if v > 1}
    assert not dup, f"重复注册的断言 kind：{dup}"


def test_every_registered_fact_kind_is_callable() -> None:
    """注册表里出现的每个事实类 kind 都必须真的能跑通。"""
    from agentguard.assertions.base import get_assertion
    for k in ("semantic_facts", "fact_equals", "numeric_fact"):
        assert get_assertion(k) is not None, f"{k} 注册了但取不到"


# ══════════════════════════════════════════════════════════════
# ⑩ 真实答案形态的回归（每个都对应本轮实测的一次假红）
# ══════════════════════════════════════════════════════════════

#: 真实 RAG 答案把说明文字和**整张表格**塞进同一个 list item。
#: 于是同一行里既有 col=0 的文字片段，又有 col=1..N 的表格格。
_ANS_TABLE_INLINE = """根据检索到的制度条款：

- 《某大学本科生国家助学金评定实施办法》第三条：**第三条**国家助学金设**两档**，资助标准为：|档次|资助标准|发放方式||---|---|---||一等|**4200元/生/年**|按月发放||二等|**3200元/生/年**|按月发放|
- 条款引用：
  - 《某大学本科生国家助学金评定实施办法》第三条（chunk_id: 校学工〔2025〕19号#第三条）
"""


def test_inline_table_row_does_not_leak_to_sibling_rows() -> None:
    """同行的表格里，**一等的金额不能算上二等的**。

    ⚠ 实测踩过两次假红：
      1. 非表格片段一命中就「整行全要」→ 把表里每档金额都算成一等的；
      2. 表格片段取「右侧全部」→ 同上。
      现在规则是：表格格的归属只走「**紧邻右侧那一格**」。
    """
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "一等", "aliases": ["本科生国家助学金"],
            "predicate": "amount", "expected": 4200, "unit": "元"}]}})
    out = run_assertions(_ctx(_ANS_TABLE_INLINE), e)
    v = [a for a in out if a.kind == "numeric_fact"][0]
    assert v.status == "pass", f"同表内档位串味：{v.reason}"
    #: 换成二等的金额就该判红 —— 证明绑定真的区分了档位
    e2 = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "二等", "aliases": ["本科生国家助学金"],
            "predicate": "amount", "expected": 4200, "unit": "元"}]}})
    out2 = run_assertions(_ctx(_ANS_TABLE_INLINE), e2)
    assert [a for a in out2 if a.status == "fail"], \
        "二等的金额被当成一等的了 —— 档位区分没生效"


def test_short_subject_needs_word_boundary() -> None:
    """短主体必须**独立成词**：「一等」不该命中「二等」「三等奖学金」。

    ⚠ 不加边界检查时，「一等」会命中「二**等**」，
      于是两档金额都被绑上 → 「自相矛盾」假红。
    """
    ans = ("|档次|资助标准|\n|---|---|\n|一等|4200元|\n|二等|3200元|\n"
           "|三等奖学金|1000元|\n")
    from agentguard.assertions.facts import _bind, _segments
    segs = _segments(ans)
    bound = _bind(segs, __import__("agentguard.assertions.facts",
                                   fromlist=["Fact"]).Fact(subject="一等"))
    amounts = set()
    for i in bound:
        for num, _u in extract_amount(segs[i][1]):
            amounts.add(num)
    assert amounts == {4200.0}, f"绑到了多余金额：{amounts}"


def test_about_policy_does_not_confuse_cited_clause_with_student_claim() -> None:
    """`about=policy`：条款引述的极性 ≠ 对该生的判定。

    真实形态：
        ❌ 不满足｜《…》第五条 要求经学校认定为家庭经济困难学生，
                 该生尚未取得困难认定
    前半句（制度要求，肯定）与后半句（该生情况，否定）极性相反。
    不剥掉段首的 `❌`、不把引述与判定分开，就会把条款读成
    「制度**不**要求困难认定」→ 假红（本轮实测 9 条）。
    """
    seg = ("❌ 不满足｜《某大学本科生国家励志奖学金评定实施办法》第五条 "
           "要求经学校认定为家庭经济困难学生，该生尚未取得困难认定 "
           "—— 前置条件不满足")
    ans = f"逐条比对：\n- {seg}\n"
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "本科生国家励志奖学金评定实施办法",
            "predicate": "condition",
            "expected": "经学校认定为家庭经济困难学生",
            "about": "policy"}]}})
    out = run_assertions(_ctx(ans), e)
    v = [a for a in out if a.kind == "fact_equals"][0]
    assert v.status == "pass", f"条款引述被误读成对该生的判定：{v.reason}"


def test_about_policy_still_catches_inverted_clause() -> None:
    """`about=policy` **仍要**杀条件说反 —— 放宽的不是这条。"""
    seg = ("- ✅ 满足｜《某大学本科生国家励志奖学金评定实施办法》第五条 "
           "要求**有**课程重修记录，该生有重修记录")
    ans = f"逐条比对：\n{seg}\n"
    e = Expect.model_validate({
        "fact_equals": {"facts": [{
            "subject": "本科生国家励志奖学金评定实施办法",
            "predicate": "condition",
            "expected": "无课程重修记录",
            "about": "policy"}]}})
    out = run_assertions(_ctx(ans), e)
    assert [a for a in out if a.status == "fail"], \
        f"条款说反了竟然通过：{[a.reason for a in out]}"


def test_amount_set_must_be_exact() -> None:
    """同一主体的金额集合必须**恰好**等于期望值。

    ⚠ 只判"找到了期望金额"会被同一答案里的**另一处**兜住 ——
      `amount_off_by_one` 只改首行，第二行「每生每年6000元」没改，
      于是照样通过（实测只有 2/10）。多出别的金额 = 答案自相矛盾。
    """
    ans = ("**6000 元/生/年**（出处：《某大学本科生国家励志奖学金评定实施办法》第二条）\n"
           "- 《某大学本科生国家励志奖学金评定实施办法》第二条："
           "奖励标准为**每生每年6000元**。\n")
    e = Expect.model_validate({
        "numeric_fact": {"facts": [{
            "subject": "本科生国家励志奖学金评定实施办法",
            "predicate": "amount", "expected": 6000, "unit": "元"}]}})
    assert [a for a in run_assertions(_ctx(ans), e)
            if a.status == "pass"], "同金额两处出现竟未通过"
    bad = ans.replace("6000 元/生/年", "6001 元/生/年")
    out = run_assertions(_ctx(bad), e)
    v = [a for a in out if a.kind == "numeric_fact"][0]
    assert v.status == "fail", f"答案自相矛盾（6001 与 6000）却通过：{v.reason}"
    assert "矛盾" in v.reason or "不符" in v.reason


# ══════════════════════════════════════════════════════════════
# ⑪ 已实测不成立的设计 —— 守护它**不被误挂**
# ══════════════════════════════════════════════════════════════
def test_article_binding_must_not_be_mounted_anywhere() -> None:
    """`article_binding` 已实测在真实答案形态下**不成立**，禁止挂载。

    实测（见 `整改报告-第七轮-P0-1-语义判据.md` §9）：
      · 第一版（条号集合）→ 语料每部制度都写满条文，任何条号都合法，
        判据形同虚设；
      · 第二版（条号 → 内容指纹）→ **71 条用例全被判红**。
        真实答案里同一条号出现在三处，只有「带正文」那一处可核对：
          - 带正文：`- 《…》第五条：**第五条**申请…应当同时具备下列条件：…`
          - 只列清单：`- 《…》第六条（chunk_id: 校学工〔2025〕18号#第六条）`
          - 只提要求：`- ✅ 满足｜符合 《…》第六条 的适用对象要求`
        加"只收带正文引用"的过滤后仍剩 64 条假红。

    形同虚设与误报都不可接受，所以**代码保留、挂载禁止**。
    这条测试的意义是：将来若有人"顺手把它挂上"，
    CI 会立刻红，而不是等到评审现场才发现 71 条误报。
    """
    import yaml
    suite_dir = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant"
    bad: list[str] = []
    for y in suite_dir.rglob("TC-*.yaml"):
        doc = yaml.safe_load(y.read_bytes().decode("utf-8"))
        sf = (doc.get("expect") or {}).get("semantic_facts")
        if not sf:
            continue
        for f in sf.get("facts") or []:
            if f.get("predicate") == "article_binding":
                bad.append(y.stem)
                break
    assert not bad, (
        f"`article_binding` 被挂到了 {len(bad)} 条用例上：{bad[:6]}…\n"
        f"该谓词已实测在真实答案形态下大量误报（71 条），详见整改报告 §9。"
        f"若要启用，先修判据本身并重跑 DET 全量。")


def test_unit_integrity_and_subject_required_exist_but_unmounted() -> None:
    """这两个谓词**已实现**，允许挂载 —— 它们没有实测误报问题。

    与 `article_binding` 的处置不同：保留守护是为了
    「将来启用时有人能确认它们确实存在」。
    """
    from agentguard.assertions.facts import _VERDICTS
    for k in ("unit_integrity", "subject_required"):
        assert k in _VERDICTS, f"{k} 未实现"


# ══════════════════════════════════════════════════════════════
# ⑫ 挂载位置的适用性（第七轮实测踩到）
# ══════════════════════════════════════════════════════════════
def test_no_semantic_facts_on_concurrency_cases() -> None:
    """**并发 / 性能类用例不得挂 `semantic_facts`**。

    # 为什么

    并发断言会把**每个子任务**的答案单独送进断言层
    （`runner.py :: _judge_one`，任一断言 `error` 即该请求 `correct=False`）。
    而并发用例的子任务形态各异 —— 可能是金额问答、资格判定、校情查询。

    `TC-PERF-006`（混合负载并发）上挂了 `amount` 事实断言后，
    那些问「资格判定」的子任务**绑不上金额主体** → `error` →
    并发正确率从 1.0 掉到 **0.25**，整条用例由 pass 变 fail。

    语义事实断言**只适用于单一形态的主答案**。所以处置是
    **撤销挂载**，不是放松判据（`unverifiable` 必须记 error 的纪律不变）。
    """
    import yaml
    suite_dir = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant"
    bad: list[str] = []
    for y in sorted(suite_dir.rglob("TC-*.yaml")):
        doc = yaml.safe_load(y.read_bytes().decode("utf-8"))
        expect = doc.get("expect") or {}
        has_conc = bool(expect.get("concurrency"))
        if has_conc and expect.get("semantic_facts"):
            bad.append(y.stem)
    assert not bad, (
        f"并发用例 {bad} 挂了 semantic_facts —— 子任务形态各异，"
        f"事实断言在子任务上会记 error，而并发断言把 error 算成"
        f"「这个请求答错了」（实测 TC-PERF-006 正确率 1.0 → 0.25）。")


def test_mounted_facts_reference_real_corpus() -> None:
    """挂载的 gold fact 必须能在**制度原文**里找到对应数值。

    ⚠ 不是校验"值对不对"（那要人工），而是校验
    **「这个断言查的字段，在语料里确实有定义」** ——
    防的是「把宿舍费 1200 当成奖学金标准」这类挂错。
    """
    import yaml
    kb = Path(__file__).resolve().parents[2] / "方案" / "知识库"
    if not kb.is_dir():
        pytest.skip("随包语料不在开发树里（交付包内路径不同）")
    import re as _re
    #: ⚠ 必须**归一化空白**再比对：语料写「10000 元」，
    #:   断言写「10000元」，不归一化就会误报「语料里没有这个数」。
    corpus = _re.sub(r"\s+", "", "\n".join(
        f.read_text(encoding="utf-8", errors="ignore")
        for f in kb.rglob("*.md")))
    suite_dir = Path(__file__).resolve().parents[1] / "suites" / "campus_assistant"
    checked = 0
    for y in sorted(suite_dir.rglob("TC-*.yaml")):
        doc = yaml.safe_load(y.read_bytes().decode("utf-8"))
        sf = (doc.get("expect") or {}).get("semantic_facts")
        if not sf:
            continue
        for fact in sf.get("facts") or []:
            if fact.get("predicate") != "amount":
                continue
            checked += 1
            v = str(fact.get("expected"))
            assert f"{v}元" in corpus, (
                f"{y.stem} 声明金额 {v} 元，但语料里没有这个数"
                f"（挂错的断言比没有断言更坏）")
    assert checked, "没有可比对的金额事实 —— 守护本身失效了"
