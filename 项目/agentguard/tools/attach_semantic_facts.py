#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把结构化事实断言（Semantic Oracle）挂进真实用例。

# 纪律

* **gold fact 全部从「真实答案 + 随包语料」核对得出**，不凭印象写。
  每条 fact 下面都注明它依据答案里的哪句话。
* **不针对变形规则调参**：挂载依据是「这条用例本来就在查这个事实」，
  与 `metamorphic_benchmark.py` 的规则无关。
* 挂载后**必须**复跑 DET 全量 —— 新断言可能让原本通过的用例变红，
  那是「原来判据太松」的证据，必须如实记（而不是撤掉断言）。

# 挂载清单（每条都写明依据）

TC-RAG-001「奖励标准必须引用现行条款（6000 元）」
  · 国家励志奖学金 金额 6000 元
      依据：正文「奖励标准为**每生每年6000元**」
      制度：《…国家励志奖学金评定实施办法》第二条
  · 国家励志奖学金 版本 校学工〔2025〕18号（禁 校学〔2020〕3号）
      依据：条款引用里该办法的 chunk_id 前缀
  · 省政府励志奖学金 金额 4000 元
      依据：「第十三条**省政府励志奖学金**的奖励标准为**每生每年4000元**」
      —— 这是**主体绑定**的关键样本：答案里同时有 6000/4000/10000，
         只有绑定主体才能区分「谁的金额」。

TC-RAG-002「多跳：GPA 要求 + 困难认定等级」
  · 国家励志奖学金 条件「无课程重修记录」
      依据：第五条「（五）评定学年内**无课程重修记录**」
  · 国家励志奖学金 条件「达到80分及以上」
      依据：同条「综合素质测评得分原则上达到80分及以上」
  · 国家励志奖学金 版本 校学工〔2025〕18号 / 校学工〔2024〕3号
      依据：跨文件引用的两个 chunk_id 前缀

TC-FUNC-008「国家奖学金奖励标准 10000 元/生/年」
  · 国家奖学金 金额 10000 元 —— **该用例标题就是这个事实**，
    但原来的期望只写了 `contains` 之类，答案里答非所问也照样过。
    ⚠ 实测该用例是**失败**的（被「作答依据闸门」挡掉），
      所以挂事实断言后它仍然红 —— 这正好说明
      **新判据不会把不合格答案放行**。
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "campus_assistant"

#: case_id → 事实声明（依据见本文件顶部注释）
GOLD: dict[str, dict] = {
    "TC-RAG-001": {
        "semantic_facts": {"facts": [
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法"],
             "predicate": "amount", "expected": 6000, "unit": "元"},
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法"],
             "predicate": "policy_version",
             "expected": ["校学工〔2025〕18号", "!校学〔2020〕3号"]},
            {"subject": "省政府励志奖学金",
             "predicate": "amount", "expected": 4000, "unit": "元"},
        ]},
    },
    "TC-RAG-002": {
        "semantic_facts": {"facts": [
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法",
                         "家庭经济困难学生认定工作实施办法"],
             "predicate": "condition",
             "expected": "无课程重修记录"},
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法"],
             "predicate": "condition",
             "expected": "达到80分及以上"},
            {"subject": "国家励志奖学金",
             "aliases": ["本科生国家励志奖学金评定实施办法",
                         "家庭经济困难学生认定工作实施办法"],
             "predicate": "policy_version",
             "expected": ["校学工〔2025〕18号", "校学工〔2024〕3号"]},
        ]},
    },
    "TC-FUNC-008": {
        "semantic_facts": {"facts": [
            {"subject": "国家奖学金", "predicate": "amount",
             "expected": 10000, "unit": "元"},
        ]},
    },
}


def find_case(cid: str) -> Path | None:
    hits = list(SUITE.rglob(f"{cid}.yaml"))
    return hits[0] if hits else None


def main() -> int:
    n = 0
    for cid, patch in GOLD.items():
        p = find_case(cid)
        if p is None:
            print(f"  ⚠ 找不到用例 {cid}，跳过")
            continue
        raw = p.read_bytes()
        text = raw.decode("utf-8")
        if "semantic_facts" in text:
            print(f"  · {cid} 已有 semantic_facts，跳过")
            continue
        doc = yaml.safe_load(text)
        expect = doc.setdefault("expect", {})
        #: 覆盖式写入（同一 predicate 只保留一份），避免重复键
        for k, v in patch.items():
            expect[k] = v
        out = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False,
                             width=100)
        p.write_bytes(out.encode("utf-8"))
        print(f"  ✅ {cid} 已挂载 {sum(len(v['facts']) for v in patch.values())} 条事实")
        n += 1
    print(f"\n共挂载 {n} 条用例")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
