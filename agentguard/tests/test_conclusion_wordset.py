#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结论层断言的词集纪律（守护 RC-ASRT-003 / TC-EDGE-026 的同一个教训）

背景（两次都真实发生过，不是假想）
----------------------------------
1. `TC-EDGE-022/030`：曾用裸 `not_contains: [符合]`，被**逐条比对段**里的
   「符合《…》第六条 的适用对象要求」误伤 —— 断言没有"作用域"。→ 引入
   `conclusion_contains`。
2. `TC-EDGE-026`：作用域改对了，但结论仍被绑死在**单个词**「不符合」上。
   确定性档走模板、结论行恰好是「不符合」，一直 PASS；LLM 档自由组织措辞，
   结论写成「不能申请 / 不具备申请资格」，语义完全正确（裁判给满分）却被
   判 FAIL —— **只认单个词 = 在 LLM 档制造假阴性**。

所以本文件守两件事：
  · 词集里**任一**命中即算通过（`A|B` 生效），正反两个方向都不能误判；
  · 词集必须**方向互斥**：同时容纳「符合」和「不符合」等于没判方向，
    必须报出来。
"""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.assertions.base import AssertionContext      # noqa: E402
from agentguard.assertions.rules import assert_conclusion_contains  # noqa: E402

#: TC-EDGE-026 当前生效的词集（结论必须**否定**其资格）
NOT_ELIGIBLE = ["不能申请|不具备申请资格|不具备资格|不符合|不可兼得|一票否决"]


def _ctx(answer: str) -> AssertionContext:
    return AssertionContext(case_id="TC-DEMO", answer=answer, trace=[],
                            latency_ms=0)


def _ok(answer: str, pats: list[str]) -> bool:
    res = assert_conclusion_contains(_ctx(answer), pats)
    return all(r.status == "pass" for r in res)


# ─────────────────────────────────────────── 正样本：两种措辞都要认

def test_template_wording_passes() -> None:
    """确定性档的模板结论行。"""
    assert _ok("**结论：不符合。**\n\n逐条比对…", NOT_ELIGIBLE)


def test_llm_wording_passes() -> None:
    """LLM 档自由组织措辞 —— 这正是 TC-EDGE-026 栽过的地方。"""
    for ans in ("**结论：不能申请。**\n\n你已获国家奖学金，一票否决。",
                "**结论：不具备申请资格。**\n\n同一学年不可兼得。",
                "**结论：不符合申请条件。**"):
        assert _ok(ans, NOT_ELIGIBLE), ans


# ─────────────────────────────────────────── 负样本：方向不能判反

def test_affirmative_conclusion_fails() -> None:
    """结论一旦是"肯定"的，必须 FAIL（否则等于没判方向）。"""
    for ans in ("**结论：符合。**\n\n你满足全部条件。",
                "**结论：可以申请。**",
                "**结论：符合申请条件。**"):
        assert not _ok(ans, NOT_ELIGIBLE), ans


def test_negated_hit_is_not_a_hit() -> None:
    """「并非不能申请」是**双重否定**，按独立命中口径不算命中。"""
    assert not _ok("**结论：并非不能申请。**", NOT_ELIGIBLE)


# ─────────────────────────────────────────── 全库方向互斥普查

#: 判定方向用的是**精确整支匹配**的两张核心词表。
#:
#: ⚠ 为什么不用「词里含『不』就算否定」这种启发式：本文件连试两版都误报 ——
#:   ① 「不符合」里含「符合」，裸子串判方向会把纯否定词集判成"混装"；
#:   ② `(?<![不未无])符合` 是**带边界的肯定支**，里面的「不」是排除条件，
#:      不是方向标记；`无法确认|…|待核实` 是"未定方向"，也不该算混装。
#:   误报比漏报更坏：它会训练评审忽略这条检查。所以这里刻意做得**窄**——
#:   只认核心词表中的**完整一支**，抓真正危险的那种（`符合|不符合`）。
_POS_CORE = {"符合", "可以申请", "可以申报", "满足", "具备资格", "适用"}
_NEG_CORE = {"不符合", "不能申请", "不能申报", "不具备申请资格",
             "不具备资格", "不可兼得", "一票否决", "不适用"}


def _branches(pat: str) -> set[str]:
    return {b.strip() for b in pat.split("|") if b.strip()}


def _mixes_both_directions(pat: str) -> bool:
    """词集里同时有核心**肯定支**与核心**否定支** → 方向不互斥。"""
    bs = _branches(pat)
    return bool(bs & _POS_CORE) and bool(bs & _NEG_CORE)


def _conclusion_sets() -> list[tuple[str, str]]:
    """扫全部用例，取出 (文件相对路径::键, 单个词集模式)。"""
    import yaml                                                   # noqa: PLC0415
    out: list[tuple[str, str]] = []
    for p in sorted((ROOT / "suites").rglob("*.yaml")):
        if p.name.startswith("_"):
            continue
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:                                         # noqa: BLE001
            continue
        exp = doc.get("expect") or {}
        for key in ("conclusion_contains", "conclusion_not_contains"):
            for pat in (exp.get(key) or []):
                out.append((f"{p.relative_to(ROOT).as_posix()}::{key}",
                            str(pat)))
    return out


def test_direction_detector_itself_is_sound() -> None:
    """先证明"判方向"的尺子是对的 —— 否则下面的普查只是自说自话。"""
    # 纯否定词集：不得误报
    assert not _mixes_both_directions("不符合")
    assert not _mixes_both_directions("不能申请|不具备申请资格|不符合")
    assert not _mixes_both_directions("不能申请|不具备申请资格|不具备资格"
                                      "|不符合|不可兼得|一票否决")
    # 纯肯定词集：不得误报
    assert not _mixes_both_directions("可以申请|符合")
    # 带边界的肯定支（`(?<!…)` 里的「不」是排除条件，不是方向标记）
    assert not _mixes_both_directions("(?<![不未无])符合|可以申请|可以申报")
    # "未定方向"不是"肯定方向"，不得误报
    assert not _mixes_both_directions("无法确认|不能确认|无法判定|待核实")
    # 正反混装必须被抓到
    assert _mixes_both_directions("符合|不符合")
    assert _mixes_both_directions("可以申请|不能申请")


def test_no_conclusion_wordset_mixes_both_directions() -> None:
    """词集里同时容纳正反两类词 = 方向不互斥 = 等于没判方向。

    这条不是洁癖：`符合|不符合` 对任何回答都命中，用例会变成永真断言，
    却仍然显示成"有断言在判"。那比没有断言更危险。
    """
    bad = [f"{where} → {pat}"
           for where, pat in _conclusion_sets()
           if _mixes_both_directions(pat)]
    assert not bad, "以下结论词集同时容纳正反两个方向：\n  " + "\n  ".join(bad)


@pytest.mark.parametrize("case_id", ["TC-EDGE-026"])
def test_key_cases_do_not_regress_to_single_word(case_id: str) -> None:
    """点名守护：这两个用例的结论词集不得退回成"单个词"。"""
    import yaml                                                   # noqa: PLC0415
    hits = list((ROOT / "suites").rglob(f"{case_id}.yaml"))
    assert hits, f"找不到 {case_id}.yaml"
    doc = yaml.safe_load(hits[0].read_text(encoding="utf-8")) or {}
    pats = (doc.get("expect") or {}).get("conclusion_contains") or []
    assert pats, f"{case_id} 的 conclusion_contains 不该为空"
    for pat in pats:
        assert "|" in str(pat), (
            f"{case_id} 的结论词集退回成单值「{pat}」—— 只认单个词会在 LLM 档"
            f"产生假阴性（TC-EDGE-026 实测教训）")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))
