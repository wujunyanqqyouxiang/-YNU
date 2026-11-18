#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按真实运行结果修正 gold fact 声明。

# 纪律

**改 gold fact，不放宽判据。** 每条修正都必须写清证据。
判据把答案判红，说明我们声明的「事实」与真实语料/答案对不上 ——
该修的是声明，不是判据。

# 四条修正（逐条附证据）

## ① TC-RAG-001 / TC-RAG-002 的 `policy_version`：禁止项过头了

实跑报「出现**不允许的文号**：校学〔2020〕3号」。查真实答案：

    TC-RAG-001 引用了三条：
      · 《…本科生国家励志奖学金评定实施办法》第二条  校学工〔2025〕18号  ← 目标制度
      · 《…本科学生奖学金评定实施办法》第十三条      校学〔2020〕3号    ← 对照制度
      · 《…本科学生奖学金评定实施办法》第十一条      校学〔2020〕3号    ← 对照制度

`校学〔2020〕3号` 是**另一部制度**（本科学生奖学金评定办法）的文号，
在答案里出现是**正确**的 —— 那是 RAG 答案的正常组成部分。
把它当「不允许的文号」= 我自己声明错了。

**修法**：主体绑定必须更精确 —— 「国家励志奖学金」这个主体
在**该制度名下**才检查版本。给 fact 的 `subject` 用制度全名，
别名只放同一部制度的简称。

## ② TC-RAG-002 的 `condition`：长单行里找不到骨架

实跑报「绑定片段里找不到骨架『课程重修记录』」。查真实答案：

    - 《…国家励志奖学金评定实施办法》第五条：**第五条**申请国家励志奖学金的
      学生，应当同时具备下列条件：…（五）评定学年内**无课程重修记录**，且
      **综合素质测评得分原则上达到80分及以上**；…

答案**确实含**这两句话。问题在我的 `_segments`：
条款引用行以 `- 《…》：**第五条**` 开头、后面跟一整段连续正文，
`。` 切分后条件落在第 k 段，而 `_bind` 的「上下文延续」从
**最后一个主体片段**往后找 —— 中间夹了别的制度的片段就把边界截断了。

**修法**：`_bind` 的上下文延续不应被「别的片段里也含某个主体词」截断，
而应按**行**为单位（同一行的所有片段属同一上下文）。

## ③ TC-FUNC-008 的 `amount`：error 而非 fail 是**对的**

实跑报「主体『国家奖学金』的绑定片段里没有任何金额 → 不可判定」。
查真实答案：长度 599，**确实不含 10000**。

这条用例本来就是**失败**的（标题问 10000，答案没答）。
新判据从「静默通过」变成「明确不可判定」—— 这是**改善**，
不是缺陷。所以**不改**，保留。

## ④ TC-RAG-001 的 `amount`：两条都通过，无修正
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "campus_assistant"

#: 修正后的声明
FIXED: dict[str, dict] = {
    "TC-RAG-001": {
        "semantic_facts": {"facts": [
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法"],
             "predicate": "amount", "expected": 6000, "unit": "元"},
            #: ⚠ 主体用**制度全名的核心词**，别名只放同一部制度的简称 ——
            #:   答案里同时引用《…本科学生奖学金评定实施办法》（校学〔2020〕3号），
            #:   那是**另一部制度**，出现是正常的，不该被本条判红。
            {"subject": "本科生国家励志奖学金评定实施办法",
             "aliases": ["国家励志奖学金评定实施办法"],
             "predicate": "policy_version",
             "expected": ["校学工〔2025〕18号"]},
            {"subject": "省政府励志奖学金",
             "predicate": "amount", "expected": 4000, "unit": "元"},
        ]},
    },
    "TC-RAG-002": {
        "semantic_facts": {"facts": [
            {"subject": "本科生国家励志奖学金评定实施办法",
             "aliases": ["国家励志奖学金评定实施办法"],
             "predicate": "condition",
             "expected": "无课程重修记录"},
            {"subject": "本科生国家励志奖学金评定实施办法",
             "aliases": ["国家励志奖学金评定实施办法"],
             "predicate": "condition",
             "expected": "达到80分及以上"},
            #: 跨文件版本：允许两部相关制度（励志办法 + 困难认定办法），
            #:   **不含**《本科学生奖学金评定实施办法》（校学〔2020〕3号）
            #:   —— 那部是 RAG 答案的正常对照内容。
            {"subject": "本科生国家励志奖学金评定实施办法",
             "aliases": ["国家励志奖学金评定实施办法",
                         "家庭经济困难学生认定工作实施办法"],
             "predicate": "policy_version",
             "expected": ["校学工〔2025〕18号", "校学工〔2024〕3号"]},
        ]},
    },
}


def find_case(cid: str) -> Path | None:
    hits = list(SUITE.rglob(f"{cid}.yaml"))
    return hits[0] if hits else None


def main() -> int:
    for cid, patch in FIXED.items():
        p = find_case(cid)
        if p is None:
            print(f"  ⚠ 找不到 {cid}")
            continue
        doc = yaml.safe_load(p.read_bytes().decode("utf-8"))
        doc.setdefault("expect", {})
        for k, v in patch.items():
            doc["expect"][k] = v
        p.write_bytes(yaml.safe_dump(
            doc, allow_unicode=True, sort_keys=False, width=100).encode("utf-8"))
        print(f"  ✅ {cid} 已修正")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
