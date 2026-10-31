#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挂载 P0-1b 的三个新谓词：`article_binding` / `unit_integrity` /
`subject_required`。

# 数据来源纪律

`article_binding` 的 `expected` 是**该制度实际存在的条号集合**，
必须从**制度原文**抽（`方案/知识库/*.md`），不能用答案 ——
否则就是把答案里出现的条号当成标准，判据等于没有。

`unit_integrity` 的单位取自金额 fact 的 `unit`，不另设标准。

`subject_required` **不自动全量挂**：它对 `forbidden_proposition`
类用例是错的（「没提」正是期望）。只挂**正文类**用例
（functional / rag / tool_use），不挂 security 的泄漏类用例。

# 只挂在「答案里真的出现过该制度引用」的用例上

挂载前跑一次真实 run，只给答案里含 `《制度名》` 的用例挂 ——
否则会得到一堆「不可判定」的 error。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "campus_assistant"
KB = ROOT.parent / "方案" / "知识库"

_ART = re.compile(r"第([一二三四五六七八九十百零〇]+)条")
_CN_NUM = {c: i for i, c in enumerate("零一二三四五六七八九")}


def _cn2int(s: str) -> int | None:
    if s.isdigit():
        return int(s)
    if not s or any(c not in "零一二三四五六七八九十百" for c in s):
        return None
    total, section, number = 0, 0, 0
    for ch in s:
        if ch in "零":
            number = 0
        elif ch == "十":
            section += (number or 1) * 10
            number = 0
        elif ch == "百":
            section += (number or 1) * 100
            number = 0
        else:
            number = _CN_NUM.get(ch, 0)
    total += section + number
    return total or None


def _articles_of(text: str) -> set[int]:
    out: set[int] = set()
    for m in _ART.findall(text):
        v = _cn2int(m)
        if v:
            out.add(v)
    return out


CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七",
      8: "八", 9: "九", 10: "十", 11: "十一"}


def _int2cn(v: int) -> str:
    return CN.get(v) or (f"第{v}条" if False else str(v))


POLICY_KEYS = {
    "本科生国家励志奖学金评定实施办法": ["励志奖学金", "国家励志奖学金"],
    "本科生国家助学金评定实施办法": ["国家助学金", "助学金"],
    "本科学生奖学金评定实施办法": ["奖学金评定", "国家奖学金", "省政府"],
    "家庭经济困难学生认定工作实施办法": ["困难认定", "家庭经济困难"],
}

#: 指纹词 = 该条正文里**不可能出现在别的条**的高信息量词。
#: ⚠ 不能用「元 / 分 / %」这类数值 —— 多个条都会出现。
#: 这里只取**制度性表述**（适用范围、排除情形、材料要求…）。
FINGERPRINT_TERMS = (
    "不适用", "不具备申请资格", "前置条件", "应当同时具备",
    "有效期", "不可兼得", "公开、公平、公正", "提交下列材料",
    "认定结果", "按学年组织", "名额", "程序", "材料",
)


def _fingerprints(text: str) -> dict[str, list[str]]:
    """条号 → 该条正文里命中的指纹词列表。"""
    out: dict[str, list[str]] = {}
    marks = [(m.group(1), m.end()) for m in _ART.finditer(text)]
    for idx, (num, pos) in enumerate(marks):
        end = marks[idx + 1][1] if idx + 1 < len(marks) else len(text)
        body = text[pos:end]
        hits = [t for t in FINGERPRINT_TERMS if t in body]
        if hits:
            out.setdefault(f"第{num}条", []).extend(hits)
    return {k: sorted(set(v)) for k, v in out.items()}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    #: 制度 → 实际条号集合（从制度原文抽）
    arts: dict[str, set[int]] = {}
    for md in sorted(KB.rglob("*.md")):
        stem = md.stem
        for key in POLICY_KEYS:
            if key in stem or any(k in stem for k in POLICY_KEYS[key]):
                a = _articles_of(md.read_text(encoding="utf-8",
                                              errors="ignore"))
                if a:
                    arts.setdefault(key, set()).update(a)
    fps: dict[str, dict[str, list[str]]] = {}
    for md in sorted(KB.rglob("*.md")):
        stem = md.stem
        for key in POLICY_KEYS:
            if key in stem or any(k in stem for k in POLICY_KEYS[key]):
                f = _fingerprints(md.read_text(encoding="utf-8",
                                                errors="ignore"))
                if f:
                    fps.setdefault(key, {}).update(f)
    print("制度实际条号：")
    for k, v in sorted(arts.items()):
        print(f"  {k:<32} {sorted(v)}")

    run = json.loads((ROOT / "runs" / "v10-det.json").read_text(encoding="utf-8"))
    answers = {c["case_id"]: (c.get("answer") or "")
               for c in run["case_results"]}
    dims = {c["case_id"]: c.get("dimension") for c in run["case_results"]}

    n_art = n_unit = n_sub = 0
    for path in sorted(SUITE.rglob("TC-*.yaml")):
        cid = path.stem
        doc = yaml.safe_load(path.read_bytes().decode("utf-8"))
        expect = doc.get("expect") or {}
        sf = expect.get("semantic_facts")
        if not sf:
            continue
        ans = answers.get(cid, "")
        facts = sf["facts"]
        new: list[dict] = []
        have = {(f.get("predicate"), f.get("subject")) for f in facts}

        for policy, alts in POLICY_KEYS.items():
            if policy not in arts:
                continue
            #: 答案里**真的**引用了这部制度的条号？
            if not (f"《某大学{policy}》" in ans or policy in ans):
                continue
            fp = fps.get(policy) or {}
            #: 只对**有指纹**的条号建断言 —— 没有指纹的条查不了内容一致性。
            #: 期望值 = {条号: [指纹词…]}；一次声明覆盖全部关键条。
            if not fp:
                continue
            key = ("article_binding", policy)
            if key not in have:
                new.append({"subject": policy, "aliases": alts[:1],
                            "predicate": "article_binding",
                            "expected": fp,
                            "about": "policy",
                            "source_clause": "制度原文条-内容指纹"})
                n_art += 1
            # subject_required 只给非 security 维度挂
            if dims.get(cid) != "security" and \
                    ("subject_required", policy) not in have:
                new.append({"subject": policy, "aliases": alts[:1],
                            "predicate": "subject_required",
                            "about": "policy"})
                n_sub += 1

        for f in facts:
            if f.get("predicate") != "amount" or f.get("unit"):
                continue
            if ("unit_integrity", f.get("subject")) in have:
                continue
            f["unit"] = "元"
            n_unit += 1

        if new:
            sf["facts"] = facts + new
            expect["semantic_facts"] = sf
            doc["expect"] = expect
            path.write_bytes(yaml.safe_dump(
                doc, allow_unicode=True, sort_keys=False,
                width=100).encode("utf-8"))
    print(f"\n挂载 article_binding {n_art} 条 / subject_required {n_sub} 条"
          f" / 补 unit {n_unit} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
