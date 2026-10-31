#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重建 amount 类 gold fact：主体必须**具体到奖项**，不是到制度。

# 为什么必须改（本轮实测 4 条假红）

第一版自动挂载按「取该制度文件里出现的第一个金额」生成 fact：

    励志办法文件 → `[5000, 6000]` → 取第一个 → expected=5000
    实际答案     → 「国家励志奖学金 6000 元」 → 判 fail

而实测真实语料：

    01-励志办法   金额 = [5000, 6000]
    02-助学金办法 金额 = [1500, 2500, 3200, 4200]
    05-奖学金办法 金额 = [500, 1000, 1500, 3000, 4000, 5000, 6000, 8000, 10000]

**没有任何一部制度只有一个金额** —— 一部制度里不同奖项各有标准。
所以「主体 = 制度」这个粒度对金额事实**根本不成立**。

# 正确粒度：主体 = 具体奖项

从语料的「奖励标准为 N 元」句式抽出 (奖项名, 金额) 对：

    《…励志办法》 国家励志奖学金的奖励标准为每生每年 6000 元  → (国家励志奖学金, 6000)
    《…奖学金办法》省政府励志奖学金的奖励标准为每生每年 4000 元 → (省政府励志奖学金, 4000)
    《…奖学金办法》国家奖学金 … 10000 元                       → (国家奖学金, 10000)

这样 `_bind` 才能把金额绑到**那个奖项**上 ——
也正是「主体绑定」这一层存在的意义。

# 一条都不确定时**不挂**

抽不出确定的 (奖项, 金额) 对就不挂。宁可少挂，
不能挂一个错的 —— 挂错会假红，而假红会让人怀疑判据本身。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "campus_assistant"
KB = ROOT.parent / "方案" / "知识库"

#: 「<奖项名>…奖励标准为…<数字>元」与「奖励标准为…<数字>元」
_PAIR = re.compile(
    r"([^，。；\n]{2,18}?)"
    r"(?:的)?奖励标准为[^。；\n]{0,16}?(\d{3,6})\s*元")
#: 表格行：`|项目|奖励标准|` / `|**国家奖学金**|10000元|`
_ROW = re.compile(r"\|\s*\*{0,2}([^*|\n]{2,16})\*{0,2}\s*\|\s*\*{0,2}(\d{3,6})\s*元")

#: 奖项名 → (制度关键词, **答案里实际出现的短名**)
#:
#: ⚠ 主体必须是**答案里真会出现的那个形态**。真实答案写的是
#:   「一等|**4200元/生/年**|按月发放」而不是「国家助学金一等」——
#:   前者只在表格里出现。用长名当主体 → `_bind` 绑不上 →
#:   「没有任何金额」→ error（实测 TC-RAG-018）。
#:   所以 subject 取**短名**，长名进 aliases。
AWARD2POLICY: dict[str, tuple[str, str]] = {
    "国家励志奖学金": ("本科生国家励志奖学金", "国家励志奖学金"),
    "国家奖学金": ("本科学生奖学金", "国家奖学金"),
    "省政府奖学金": ("本科学生奖学金", "省政府奖学金"),
    "省政府励志奖学金": ("本科学生奖学金", "省政府励志奖学金"),
    "国家助学金一等": ("本科生国家助学金", "一等"),
    "国家助学金二等": ("本科生国家助学金", "二等"),
    "校级一等": ("本科学生奖学金", "校级一等"),
    "校级二等": ("本科学生奖学金", "校级二等"),
    "校级三等": ("本科学生奖学金", "校级三等"),
    "特等奖学金": ("本科学生奖学金", "特等奖学金"),
    "一等奖学金": ("本科学生奖学金", "一等奖学金"),
    "二等奖学金": ("本科学生奖学金", "二等奖学金"),
    "三等奖学金": ("本科学生奖学金", "三等奖学金"),
    "学习进步奖": ("本科学生奖学金", "学习进步奖"),
    "优秀学生干部奖": ("本科学生奖学金", "优秀学生干部奖"),
}


def _subject_of(award: str) -> tuple[str, list[str]]:
    """→ (subject, aliases)。登记外的奖项用「短名 + 制度关键词」。"""
    hit = AWARD2POLICY.get(award)
    if hit:
        pol, short = hit
        return short, [pol, award] if award != short else [pol]
    pol = next((v[0] for v in AWARD2POLICY.values()
                if award in v[0]), "")
    return award, ([pol] if pol else [])


#: 只认这些"奖项"形态。语料里还有「住宿费（四人间一类）1200 元」
#: 「空调租赁 300 元」这类**非金额事实** —— 挂上去会把宿舍费用
#: 当成奖学金标准。宁可少挂，不能挂错。
_AWARD_RE = re.compile(r"(奖学金|助学金|奖学金标准|资助标准|奖学金等第)")


def _is_award(name: str) -> bool:
    return bool(_AWARD_RE.search(name)) and len(name) <= 16


def scan_awards() -> dict[str, tuple[int, str]]:
    """(奖项名) → (金额, 所属制度核心词)。抽不到就不收。"""
    out: dict[str, tuple[int, str]] = {}
    for md in sorted(KB.rglob("*.md")):
        text = md.read_text(encoding="utf-8", errors="ignore")
        for m in _PAIR.finditer(text):
            name = m.group(1).strip("：《》（）() ")
            if not name or not _is_award(name):
                continue
            try:
                amt = int(m.group(2))
            except ValueError:
                continue
            out.setdefault(name, (amt, md.stem))
        for m in _ROW.findall(text):
            name = m[0].strip("《》（）() *")
            try:
                amt = int(m[1])
            except ValueError:
                continue
            if _is_award(name):
                out.setdefault(name, (amt, md.stem))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    awards = scan_awards()
    print("语料里的（奖项, 金额）对：")
    for k, (v, src) in sorted(awards.items()):
        print(f"  {k:<18} {v:>6} 元   ← {src[:36]}")

    # ① 删掉所有现有的 amount 类 fact（粒度错了）
    removed = 0
    files: dict[str, dict] = {}
    for path in sorted(SUITE.rglob("TC-*.yaml")):
        doc = yaml.safe_load(path.read_bytes().decode("utf-8"))
        sf = (doc.get("expect") or {}).get("semantic_facts")
        if not sf:
            continue
        keep = [f for f in sf["facts"] if f.get("predicate") != "amount"]
        if len(keep) != len(sf["facts"]):
            removed += len(sf["facts"]) - len(keep)
            sf["facts"] = keep
            files[str(path)] = doc

    # ② 按「问句点名了哪个奖项」重新挂
    added = 0
    for path_str, doc in files.items():
        path = Path(path_str)
        doc.setdefault("expect", {})
        q = " ".join(str(s) for s in (doc.get("session") or []))
        sf = doc["expect"].get("semantic_facts") or {"facts": []}
        for award, (amt, src) in awards.items():
            if award not in q:
                continue
            subject, aliases = _subject_of(award)
            fact = {"subject": subject,
                    "aliases": aliases,
                    "predicate": "amount",
                    "expected": amt, "unit": "元",
                    "source_clause": src}
            if fact not in sf["facts"]:
                sf["facts"].append(fact)
                added += 1
        doc["expect"]["semantic_facts"] = sf
        path.write_bytes(yaml.safe_dump(
            doc, allow_unicode=True, sort_keys=False, width=100).encode("utf-8"))

    print(f"\n移除旧 amount fact {removed} 条，按奖项粒度重挂 {added} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
