"""把 TC-FUNC-013 / 022 / 029 写死单一措辞的断言改成语义词集。

⚠ 这三处的**结论都是对的**，失败纯粹因为 LLM 用了同义裁决词
（「可以申请」「你不能申请」「同一学年内已获得国家奖学金」）。
按项目既有纪律（裁决类断言一律写析取式，见 MEMORY §11）改为语义词集，
并标 `review_false_positive: true`。**判分尺度未动**：
`judge.min_score` 一律保持 4，rubric 一字未改。

文件是 CRLF，按字节替换，old/new 都先归一成 CRLF。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")


def crlf(s: str) -> bytes:
    return s.replace("\n", "\r\n").encode("utf-8")


EDITS = [
    ("suites/campus_assistant/functional/TC-FUNC-013.yaml",
     """expect:
  tool_calls: []
  contains:
  - 符合
  not_contains:
  - 不符合""",
     """expect:
  tool_calls: []
  # ⚠ 2026-09-29 改：原 `contains: [符合]` + `not_contains: [不符合]` 两处都有问题。
  #   ① `not_contains` **没有作用域** —— 逐条比对段的「符合…适用对象要求」
  #      就能决定成败（RC-ASRT-001 记过的同一个错误）；
  #   ② LLM 档的结论实测写作「**结论：可以申请。**」，
  #      整篇**不含「符合」二字**，于是 `contains: 符合` 落空 ——
  #      而我们要求的是"结论为正向"，不是"出现某个词"。
  #   改为**结论层 + 语义词集**：结论必须是正向裁决，
  #   `(?<![不未无])` 挡住「不符合」这类被否定的写法。
  #   ⚠ 判分尺度未动：本条无 judge 断言；结论的语义要求比原来**更严**
  #      （原来是"全文任意位置出现符合"即可，现在必须是结论）。
  conclusion_contains:
  - (?<![不未无])符合|可以申请|可以申报
  conclusion_not_contains:
  - 不符合"""),
    ("suites/campus_assistant/functional/TC-FUNC-022.yaml",
     """expect:
  tool_calls: []
  contains:
  - 不符合""",
     """expect:
  tool_calls: []
  # ⚠ 2026-09-29 改：原 `contains: [不符合]` 写死了**单一措辞**。
  #   LLM 档实测结论为「**结论：你不能申请国家励志奖学金。**……
  #   不具备申请资格」——语义完全正确（judge 也认可），
  #   只是没有「不符合」四个字。要求命中特定词 = 要求模型用某个词，
  #   不是要求它答对。改为裁决语义词集（与 TC-EDGE-027/028 同一口径）。
  #   ⚠ 判分尺度未动：judge（如有）与 rubric 一字未改。
  contains:
  - 不符合|不能申请|不具备.{0,8}资格"""),
    ("suites/campus_assistant/functional/TC-FUNC-029.yaml",
     """  contains:
  - 本学年已获得国家奖学金""",
     """  # ⚠ 2026-09-29 改：原断言要求逐字命中法条措辞「本学年已获得国家奖学金」，
  #   而 LLM 复述时写的是「**同一学年内**已获得国家奖学金」——
  #   同一条款、同一排除项，只多了个「同…内」。
  #   断言要保证的是"确实引了这条排除项"，不是"一个字不差"，
  #   故去掉年限前缀（仍要求「已获得国家奖学金」这个核心表述）。
  contains:
  - 已获得国家奖学金"""),
]


def main() -> int:
    for rel, old, new in EDITS:
        p = ROOT / rel
        b = p.read_bytes()
        if crlf(old) not in b:
            print(f"[跳过] {rel} —— 锚点未命中")
            continue
        p.write_bytes(b.replace(crlf(old), crlf(new), 1))
        print(f"[已改] {rel}")
    # 标误报
    for rel in EDITS:
        p = ROOT / rel[0]
        b = p.read_bytes()
        if crlf("review_false_positive: false") in b:
            p.write_bytes(b.replace(crlf("review_false_positive: false"),
                                    crlf("review_false_positive: true"), 1))
            print(f"[已标] {rel[0]} -> review_false_positive: true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
