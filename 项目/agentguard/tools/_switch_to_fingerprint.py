#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""撤销宽泛的 `article_binding`，改成「条号 → 内容」绑定。

# 为什么第一条方案不行

第一版从语料抽出「该制度有哪些条号」，把整个集合当 `expected`。
实测语料里每部制度都写满了条文：

    励志办法 [1..22]、助学金办法 [1..24]、奖学金办法 [1..26]、
    困难认定 [1..24]

于是**任何条号都合法**，判据形同虚设（86 条挂载全是"永远通过"）。
这比没有判据更坏 —— 它会让人以为引用正确性已经被检查过了。

# 正确判据：内容绑定

制度原文中条号与内容是**一一对应**的：

    第五条 ** 申请国家励志奖学金的学生，应当同时具备下列条件：
    第六条 ** 研究生不适用本办法。
    第七条 ** 有下列情形之一的，不具备申请资格：

所以真实的引用正确性问的是：
**「答案说『第五条讲了 X』，语料里第五条是不是真讲了 X？」**

做法：
  1. 从语料建 `条号 → 关键词指纹`（该条正文里出现的高信息量词）；
  2. 断言声明 `subject`（制度）+ `expected`（该制度**关键条目的内容指纹**）；
  3. 判定：答案里每个 `《制度》第X条` 配对，其**紧邻内容**必须命中
     指纹 X；指纹不匹配 → 该条引用张冠李戴。

杀 `article_wrong`：把「第五条 要求无课程重修记录」改成「第四条 要求…」，
而第四条讲的是「申请与评审按学年组织」—— 指纹不匹配 → fail。

# 为什么这比"条号在集合内"强

条号集合法只查**存在性**；内容绑定查**一致性**。
后者能区分「引了这部制度的第三条」和「引了这部制度的第三条**但说的不是
第三条的内容**」—— 而后者正是 LLM 摘要最容易犯的错。
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "tools" / "attach_p01b_facts.py"
text = p.read_text(encoding="utf-8")

text = text.replace('''POLICY_KEYS = {
    "本科生国家励志奖学金评定实施办法": ["励志奖学金", "国家励志奖学金"],
    "本科生国家助学金评定实施办法": ["国家助学金", "助学金"],
    "本科学生奖学金评定实施办法": ["奖学金评定", "国家奖学金", "省政府"],
    "家庭经济困难学生认定工作实施办法": ["困难认定", "家庭经济困难"],
}''', '''POLICY_KEYS = {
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
    return {k: sorted(set(v)) for k, v in out.items()}''')

text = text.replace('''            want = sorted(arts[policy])
            key = ("article_binding", policy)
            if key not in have:
                new.append({"subject": policy, "aliases": alts[:1],
                            "predicate": "article_binding",
                            "expected": [f"第{_int2cn(v)}条" for v in want],
                            "about": "policy",
                            "source_clause": "语料条文枚举"})
                n_art += 1''',
'''            fp = fps.get(policy) or {}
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
                n_art += 1''')

text = text.replace('''    print("制度实际条号：")''',
'''    fps: dict[str, dict[str, list[str]]] = {}
    for md in sorted(KB.rglob("*.md")):
        stem = md.stem
        for key in POLICY_KEYS:
            if key in stem or any(k in stem for k in POLICY_KEYS[key]):
                f = _fingerprints(md.read_text(encoding="utf-8",
                                                errors="ignore"))
                if f:
                    fps.setdefault(key, {}).update(f)
    print("制度实际条号：")''')
p.write_text(text, encoding="utf-8")
print("已改为内容绑定")
