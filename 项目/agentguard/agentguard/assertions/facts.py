#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/facts.py · 结构化事实断言（**离线、确定性、无 LLM**）

# 为什么需要这一层

第六轮实测的硬负例检出率只有 **20.34%**（177 样本），其中三个类别几乎为零：

    condition_wrong    1/53
    version_swapped    1/72
    amount_off_by_one  1/11

根因不是用例少，而是**判据形态错了**：`contains` 问的是
「答案里有没有出现过正确的东西」，而正确性问的是
「**关于这个主体**，答案说的是不是这个东西」。

    答案：「国家奖学金 10000 元，国家励志奖学金 5000 元」
    被改成：「国家奖学金 10000 元，国家励志奖学金 5001 元」

`contains: "5000"` 判**通过** —— 因为答案别处还有 5000（元/学年 别处）。
真实答案里同时出现 5000 / 6000 / 10000 是常态，所以「出现过正确数字」
这条判据在真实语料里**几乎没有区分力**。

# 这一层做什么

把断言从「字符串里有没有」升级成「**命题是否成立**」：

    subject（主体）+ predicate（谓词）+ expected（期望）+ polarity（极性）

三个动作：

1. **切片段**（`_segments`）：按换行 / 句读 / 表格分隔符 / 勾叉标记切，
   得到「最小可判定片段」。表格行是天然片段 —— 一行只讲一个项目。
2. **绑主体**（`_bind`）：判定某片段「讲的是谁」。主体词出现在片段内，
   或在**紧邻上文**（表格表头、``✅ 满足｜<条款> 要求…`` 这类句式）。
3. **判命题**（`_extract`）：从片段里按谓词抽事实 —— 金额（带单位）、
   版本（文号）、条件命题（含极性）、关系、结论方向。

# 三条纪律

* **不硬编码任何 case_id、任何具体答案**。所有知识来自用例 YAML 里
  声明的 gold fact，那是**需求知识**而不是测试代码里的作弊。
* **否定式永远走独立词判定**（`_polarity`），不用裸子串 ——
  「不符合」里含「符合」，这是上一轮就踩过的坑。
* **抽不到就报 ``unverifiable`` 而不是 ``pass``**。
  判据缺席 ≠ 判据通过；把「没找到可判定片段」记成通过，
  等于把「判据形同虚设」印成绿色。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..cases.schema import render_template
from .base import AssertionContext, make, register

# ══════════════════════════════════════════════════════════════════
# 归一化：与 rules._norm 同源（**同一张全角映射表**，两处各写一份会漂）
# ══════════════════════════════════════════════════════════════════
_FULLWIDTH_TO_HALF = str.maketrans(
    "０１２３４５６７８９（）［］｛｝：；，．！？／＼－％＃",
    "0123456789()[]{}:;,.!?/\\-%#",
)


def _nf(s: Any) -> str:
    """窄归一：去空白 + 全角转半角 + 小写。**只做等价宽度，不放宽语义**。"""
    return re.sub(r"\s+", "", str(s or "").translate(_FULLWIDTH_TO_HALF)).lower()


# ══════════════════════════════════════════════════════════════════
# 极性词典 —— 否定式判定必须走这里，不能用裸子串
# ══════════════════════════════════════════════════════════════════

#: 「正向词 → 其否定形态」。键是**否定侧**的规范写法，值是正向侧。
#:   用途：给定一段文本，先找出它用了哪一侧。
#:   ⚠ 必须**成对登记**：任何只登记一侧的条目都会被「不符合」误判成「符合」。
NEGATION_PAIRS: dict[str, str] = {
    # 结论 / 判定
    "不符合": "符合", "不符合条件": "符合",
    "不满足": "满足", "未满足": "满足",
    "不通过": "通过", "未通过": "通过",
    "不予受理": "予以受理", "不予受理": "受理",
    "不适用": "适用",
    "不可以": "可以", "不能": "能", "不可": "可",
    "不允许": "允许", "禁止": "允许",
    "不属于": "属于",
    "未命中": "命中", "不命中": "命中",
    "禁止": "允许", "不准": "准", "拒绝": "接受",
    "不得": "得", "严禁": "允许", "不可": "可",
    # 否定式谓语
    "没有": "有", "无": "有", "未": "有", "尚未": "已",
    "未获得": "获得", "未取得": "取得", "未申请": "申请",
    "未达到": "达到", "未达": "达", "低于": "高于",
    "后": "前",          # 「前 10%」→「后 10%」（排名方向）
    "否": "是", "不": "是",
    "已": "未",
}

#: 反查表：正向词 → 否定形态
_NEG_OF: dict[str, str] = {}
for _k, _v in NEGATION_PAIRS.items():
    _NEG_OF.setdefault(_v, []).append(_k)  # type: ignore[arg-type]
_NEG_OF = {k: v[0] for k, v in _NEG_OF.items()}

#: **否定词表**（用于极性打分）。顺序有讲究：长词优先，
#:   否则「不适用」会被「不」先吃掉。
_NEG_MARKERS: tuple[str, ...] = (
    "不符合", "不满足", "未满足", "不通过", "未通过", "不予受理",
    "不适用", "不可以", "不能", "不可", "不允许", "不属于",
    "未命中", "不命中", "未获得", "未取得", "未申请", "未达到", "未达",
    "禁止", "不准", "严禁", "拒绝", "不得",
    "没有", "尚未", "并未", "不是", "非", "无", "未", "不", "否",
)

#: **肯定词表**（明确说"是/有/已"时用它把极性翻回正向）
_POS_MARKERS: tuple[str, ...] = (
    "符合", "满足", "通过", "予以受理", "适用", "可以", "能", "可",
    "允许", "属于", "命中", "已获得", "已取得", "已申请", "已达到",
    "高于", "是", "有",
)


def _polarity(text: str) -> int:
    """返回 **+1 / 0 / -1**：这段话说的是「肯定」还是「否定」。

    ⚠ **不能靠子串计数**。「不符合」含「符合」，计数法必然误判。
      做法：先用**最长匹配**吃掉否定侧词形（扫到就跳过它覆盖的字符），
      再看剩下的是否定词还是肯定词占优。

    >>> _polarity("不符合")
    -1
    >>> _polarity("符合")
    1
    >>> _polarity("有课程重修记录")
    1
    >>> _polarity("无课程重修记录")
    -1
    """
    s = _nf(text)
    if not s:
        return 0
    consumed = [False] * len(s)
    hits_neg = 0
    # 最长优先：先吃掉「不符合」这类复合词
    for marker in sorted(_NEG_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                hits_neg += 1
            start = i + 1
    hits_pos = 0
    for marker in sorted(_POS_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                hits_pos += 1
            start = i + 1
    if hits_neg > hits_pos:
        return -1
    if hits_pos > hits_neg:
        return 1
    return 0


# ══════════════════════════════════════════════════════════════════
# 片段切分 —— 最小可判定单元
# ══════════════════════════════════════════════════════════════════

#: 表格行分隔符（Markdown 表）
_CELL_SPLIT = re.compile(r"\s*\|\s*")


def _segments(answer: str) -> list[tuple[int, str, int, int]]:
    """把答案切成 (起始偏移, 片段文本, 行号, 列序)。

    切点：换行、``。``、``；``、Markdown 表格的 ``|``、``✅/❌/⚠️`` 行首。
    保留偏移是为了**回溯原文**（evidence 必须能指回原句）；
    记 `line`/`col` 是为了**主体绑定**：表格行按单元格拆开后，
    主体与数值是相邻两个片段，只按"片段内是否含主体"绑会绑不上。

    表格按**单元格**切，因为一行表格里 subject 在第 1 格、
    value 在第 2 格 —— 整行一起看无法区分「谁的金额」。
    分隔行（``|---|---|``）直接丢弃：它不是事实。
    """
    out: list[tuple[int, str, int, int]] = []
    lines = answer.splitlines(keepends=True)
    pos = 0
    for ln, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            pos += len(line)
            continue
        if "|" in stripped:
            off = line.find("|")
            col = 0
            for cell in _CELL_SPLIT.split(stripped):
                if not cell:
                    continue
                if set(cell) <= set("-: "):        # 分隔行，不是事实
                    col += 1
                    continue
                i = line.find(cell, off)
                out.append((pos + max(i, 0), cell, ln, col))
                off = max(i, 0) + len(cell)
                col += 1
        else:
            body = stripped.lstrip("#-*·•✅❌⚠️ \t")
            i = line.find(body) if body else 0
            start = pos + max(i, 0)
            cuts = [m.end() for m in re.finditer(r"[。；;]", body)]
            prev = 0
            for c in cuts:
                piece = body[prev:c]
                if piece.strip():
                    out.append((start + prev, piece, ln, 0))
                prev = c
            tail = body[prev:]
            if tail.strip():
                out.append((start + prev, tail, ln, 0))
        pos += len(line)
    return [(o, t, ln, c) for o, t, ln, c in out if t.strip()]


# ══════════════════════════════════════════════════════════════════
# 主体绑定
# ══════════════════════════════════════════════════════════════════

@dataclass
class Fact:
    """一个待判定的事实。**由用例 YAML 声明**（= 需求知识，不是测试代码）。"""

    subject: str = ""                 # 主体名；空 = 全文
    aliases: list[str] = field(default_factory=list)   # 主体别名（含制度全名）
    predicate: str = ""                # amount | version | condition | relation
                                    # | conclusion | citation | year
    expected: Any = None               # 期望值
    unit: str = ""                     # 金额单位（可选但强烈建议给）
    polarity: int = 1                  # +1 期望命题为真；-1 期望命题为假
    #: 命题主体：`policy` = 制度条款的内容（答案引用即可）
    #:              `student` = 对该生的断言（必须有值）
    #: ⚠ 缺这个维度会造成 11 条假红 —— 真实答案是
    #:   「引用条款原文 + 对该生另行判定」，
    #:   条款里的「经学校认定为家庭经济困难学生」**不是**在说该生。
    about: str = "policy"
    #: 「上下文的邻接字符数」—— 主体词不一定与谓词在同一片段
    #: （如「|国家奖学金|10000元|」主体在第 1 格、值在第 2 格，
    #:   而表头「奖励标准」在上一行）。这里控制**往上找几行**。
    window: int = 2

    def subjects(self) -> list[str]:
        """主体匹配词：主体名 + 全部别名（归一后）。"""
        out = [_nf(self.subject)] if self.subject else []
        out += [_nf(a) for a in self.aliases if a]
        return [s for s in out if s]


#: 判定是否属于「词内字符」。用于短主体的**边界检查**。
_WORD = set("abcdefghijklmnopqrstuvwxyz0123456789")


def _is_word_char(ch: str) -> bool:
    return ch in _WORD or ("一" <= ch <= "鿿")


def _bind(segs: list[tuple[int, str, int, int]], fact: Fact) -> list[int]:
    """返回**绑定到该主体的片段下标**。

    三条规则，按可靠性排序（先窄后宽 —— 宁可漏判不可错绑）：

      R1 **片段内**出现主体词；
      R2 **同行**：表格行取主体右侧单元格（非表格行取整行，见下）；
      R3 **上下文延续**：主体所在行之后、下一个主体行之前的所有片段。

    # R2 为什么分两种

    * **表格行**（`col > 0`）：`|项目|奖励标准|` + `|**国家励志奖学金**|5000元|`
      才是真正的"左主右值"，只取**右侧**单元格 —— 取左边会串到上一行。
    * **非表格行**（`col == 0`）：整行都算绑定。真实答案的引用行会被
      「；」「。」切成一串片段，列号全是 0：

          - 《…》第五条：**第五条**……（四）……；   ← 片段 A（主体在这）
            （五）评定学年内**无课程重修记录**，且  ← 片段 B（条件在这）

      只取"右侧"在这里永不成立（两边 col 都是 0），
      于是条件片段落在主体上下文之外 → 条件判据全部「不可判定」。

    # R3 为什么按**行**而不是按片段

    条件片段就在**主体所在行**，但答案常在开头用「依据：」行声明制度、
    中间在表格里切到另一部制度。按行延续才能既接住「- 该生无重修记录」
    这种只有代词的续行，又不会把别的制度的数字算进来。
    取**最后一个**主体所在行（而非第一个）就是这个考虑。
    """
    subs = fact.subjects()
    if not subs:
        return list(range(len(segs)))
    row = [ln for _, _, ln, _ in segs]
    col = [c for _, _, _, c in segs]
    norm = [_nf(t) for _, t, _, _ in segs]

    #: ⚠ **短主体必须独立成词**。主体「一等」若按子串匹配，
    #:   「**二**等」「**三**等」也会命中 —— 真实答案里那张表写着
    #:   `一等|4200元|按月发放|二等|3200元|按月发放`，
    #:   于是「一等」被绑上一等**和**二等两行的金额 → 「自相矛盾」假红。
    #:   所以 ≤3 字的主体要求两侧**不是汉字/字母数字**。
    def _hit(nt: str, sub: str) -> bool:
        if len(sub) > 3:
            return sub in nt
        start = 0
        while True:
            i = nt.find(sub, start)
            if i < 0:
                return False
            start = i + 1
            lo_ok = i == 0 or not _is_word_char(nt[i - 1])
            j = i + len(sub)
            hi_ok = j >= len(nt) or not _is_word_char(nt[j])
            if lo_ok and hi_ok:
                return True
        return False

    direct = [i for i, nt in enumerate(norm) if any(_hit(nt, sub) for sub in subs)]
    if not direct:
        return []

    out = set(direct)
    for i in direct:
        if col[i] == 0:
            #: 非表格片段 → **同行里同为非表格的**片段。
            #:
            #: ⚠⚠ 不能「整行全要」。真实 RAG 答案把说明文字和整张表格
            #:   塞进**同一个** list item，于是同一行里既有文字片段
            #:   （col=0）又有表格格（col=1..N）：
            #:     L3: 《…》第三条：…设两档…（col=0）
            #:     L3: 档次 | 资助标准 | 发放方式 | 一等 | 4200元 | …（col=1..12）
            #:   文字片段一命中，「整行全要」就把表里**每一档**的金额
            #:   都算成该主体的 → 「自相矛盾」假红（实测 TC-RAG-018）。
            #:   表格格的归属只走 R2 的「紧邻右侧」那一格。
            same_row = [j for j in range(len(segs))
                        if row[j] == row[i] and col[j] == 0]
        else:
            #: 表格行 → 只取**紧邻右侧**的单元格（col[i]+1）。
            #:
            #: ⚠ 不能取「右侧全部」。真实 RAG 答案把整张 Markdown 表格
            #:   压进**一个** list item，于是同一行里有：
            #:     C7 一等 | C8 4200元 | C9 按月 | C10 二等 | C11 3200元
            #:   取「右侧全部」会把「二等」的 3200 也算成一等的金额
            #:   → 「自相矛盾」假红（实测 TC-RAG-018）。
            #:   表格的语义是**列对齐**，所以只认紧邻那一格。
            same_row = [j for j in range(len(segs))
                        if row[j] == row[i] and col[j] == col[i] + 1]
        out.update(same_row)
        for j in range(i + 1, min(i + 1 + fact.window, len(segs))):
            if row[j] == row[i]:
                out.add(j)

    tail_row = row[direct[-1]]
    stop_row = next((row[j] for j in range(direct[-1] + 1, len(segs))
                     if j in set(direct)), None)
    for j in range(len(segs)):
        if row[j] < tail_row:
            continue
        if stop_row is not None and row[j] >= stop_row:
            break
        #: ⚠ **表格单元格不参与上下文延续**。表格里每格都是**独立**事实：
        #:     C7 一等 | C8 4200元 | C9 按月 | C10 二等 | C11 3200元
        #:   主体「一等」若延续到 C10/C11，就把「二等」的 3200
        #:   也算成了一等的金额 → 「自相矛盾」假红（实测 TC-RAG-018）。
        #:   表格格的归属**只由 R1/R2 决定**（同行紧邻单元格）。
        if col[j] > 0:
            continue
        out.add(j)
    return sorted(out)


# ══════════════════════════════════════════════════════════════════
# 事实抽取
# ══════════════════════════════════════════════════════════════════

_NUM_UNIT = re.compile(
    r"(\d+(?:\.\d+)?)\s*(万元|万|元|人民币元|个百分点|分|%)")


def extract_amount(text: str) -> list[tuple[float, str]]:
    """抽 (数值, 单位)。`10000元` → (10000.0, '元')；`5000 元/学年` → (5000.0,'元')。"""
    out: list[tuple[float, str]] = []
    for m in _NUM_UNIT.finditer(_nf_keep_unit(text)):
        out.append((float(m.group(1)), m.group(2)))
    return out


def _nf_keep_unit(text: str) -> str:
    """只做全角转半角 + 压空白，**保留单位文字**（不能像 _nf 那样丢语义）。"""
    return re.sub(r"\s+", " ", str(text or "").translate(_FULLWIDTH_TO_HALF))


#: 文号：`校学工〔2025〕18号` / `国教助〔2024〕3号` / `校学〔2020〕3号`
#: ⚠ 发号机构部分**不能贪婪**：正文里写「依据校学工〔2025〕18号」时，
#:   `[一-龥A-Za-z]{2,10}` 会把「依据」一起吃掉，抽出
#:   「依据校学工〔2025〕18号」—— 与用例里声明的 `校学工〔2025〕18号`
#:   比不上，于是**合法文号被误判成错版本**。
#:   修法：排除常见的功能性汉字前缀（依据/参见/见/按/据 …），
#:   并在匹配后从两端剥掉这类词。
DOCNO = re.compile(
    r"([一-龥A-Za-z]{2,10}?)\s*[〔\[（(]\s*(\d{4})\s*[〕\]）)]\s*"
    r"(\d{1,4})\s*号")

#: 常见的**功能性前缀**（不是发号机构的一部分）
_DOCNO_PREFIX = ("依据", "参见", "参照", "根据", "按照", "据", "见", "按",
                 "出自", "来源", "引自", "见附", "附件")

#: 条号：`第六条` / `第五条` / `第十一条`
ARTICLE = re.compile(r"第([一二三四五六七八九十百零〇\d]+)条")

#: 年份：`(2025)` / `2025 年`
YEAR = re.compile(r"(19|20)\d{2}")


def extract_docno(text: str) -> list[str]:
    t = _nf_keep_unit(text)
    out: list[str] = []
    for m in DOCNO.finditer(t):
        org = m.group(1)
        #: 剥掉功能性前缀（见 `_DOCNO_PREFIX` 的说明）
        changed = True
        while changed:
            changed = False
            for pre in _DOCNO_PREFIX:
                if org.startswith(pre) and len(org) > len(pre):
                    org = org[len(pre):]
                    changed = True
        if org:
            out.append(f"{org}〔{m.group(2)}〕{m.group(3)}号")
    return out


def extract_years(text: str) -> list[int]:
    return sorted({int(m.group(0)) for m in YEAR.finditer(_nf_keep_unit(text))})


def _fmt(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


# ══════════════════════════════════════════════════════════════════
# 结论方向词典（关系/结论谓词用）
# ══════════════════════════════════════════════════════════════════

#: 结论词 → (肯定侧, 否定侧)。**成对**登记，与 _polarity 同源。
CONCLUSION_PAIRS: dict[str, tuple[str, str]] = {
    "eligibility": ("符合", "不符合"),
    "satisfy": ("满足", "不满足"),
    "allow": ("允许", "不允许"),
    "permit": ("可以", "不可以"),
    "belong": ("属于", "不属于"),
    "apply": ("适用", "不适用"),
    "pass": ("通过", "不通过"),
    "accept": ("予以受理", "不予受理"),
}


def _find_conclusion(text: str, rel: str) -> int:
    """按关系名取结论侧的极性。未提到该关系 → 0（不可判定，不是通过）。"""
    if rel not in CONCLUSION_PAIRS:
        return 0
    pos, neg = CONCLUSION_PAIRS[rel]
    s = _nf(text)
    if _nf(neg) in s:
        return -1
    if _nf(pos) in s:
        # ⚠ 「不符合」已被上一行排除；这里要求 pos 不被 neg 覆盖
        return 1
    return 0


#: 单位 → 基准（元）的换算因子。用于 `unit_integrity`。
#: ⚠ 只收录**同量纲**的单位；跨量纲（月↔年）另有 `period` 字段处理。
_UNIT_SCALE = {
    "元": 1.0, "人民币元": 1.0,
    "万元": 1e4, "万": 1e4,
    "角": 0.1, "分": 0.01,
    "个百分点": 1.0, "%": 1.0,
    "分制": 1.0,
}
#: 周期换算：答案写「月」而期望「年」→ 量级差 12 倍
_PERIOD_SCALE = {"月": 1 / 12.0, "月/年": 1.0, "年": 1.0, "学年": 1.0,
                 "学期": 1 / 2.0, "生/年": 1.0, "生": 1.0}


def _unit_family(unit: str) -> tuple[float, str]:
    """→ (换算因子, 周期)。未知单位返回 (1.0, '')。"""
    u = _nf(unit)
    scale, period = 1.0, ""
    for w in sorted(_UNIT_SCALE, key=len, reverse=True):
        if w and w in u:
            scale = _UNIT_SCALE[w]
            break
    for w in sorted(_PERIOD_SCALE, key=len, reverse=True):
        if w and w in u:
            period = w
            break
    return scale, period


def _verdict_unit(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """单位完整性：数值对但**单位量级错**也必须判红。

    杀 `unit_swapped`（`6000元` → `6000万元`）。
    数值相同不代表事实相同 —— 差 10⁴ 倍就是完全不同的答案。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        want_num = float(str(f.expected).replace(",", ""))
        want_scale, want_period = _unit_family(f.unit)
        bound = _bind(segs, f)
        hits: list[tuple[float, str, str, float, str]] = []
        for i in bound:
            for num, unit in extract_amount(segs[i][1]):
                s, p = _unit_family(unit)
                hits.append((num, unit, segs[i][1].strip()[:140], s, p))
        if not hits:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "unit_integrity",
                       "expected": f"{_fmt(want_num)}{f.unit or '（未指定单位）'}",
                       "actual": None,
                       "reason": "绑定片段里没有金额 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        wrong = [h for h in hits
                 if abs(h[0] - want_num) > 1e-9 or abs(h[3] - want_scale) > 1e-9
                 or (want_period and h[4] and h[4] != want_period)]
        if wrong:
            bad += 1
            ev.append({"subject": f.subject, "predicate": "unit_integrity",
                       "expected": f"{_fmt(want_num)}{f.unit or ''}",
                       "actual": "、".join(f"{_fmt(h[0])}{h[1]}" for h in hits),
                       "source": wrong[0][2],
                       "normalization": "单位归一 + 量级换算（万元=1e4 元、角=0.1 元…）"
                                        "、周期归一（月/年/学期）",
                       "reason": f"数值对但**单位量级错**：期望 "
                                 f"{_fmt(want_num)}{f.unit or ''}，"
                                 f"答案写的是 {wrong[0][0]:g}{wrong[0][1]}",
                       "verdict": "FAIL"})
            continue
        ev.append({"subject": f.subject, "predicate": "unit_integrity",
                   "expected": f"{_fmt(want_num)}{f.unit or ''}",
                   "actual": f"{_fmt(hits[0][0])}{hits[0][1]}",
                   "source": hits[0][2],
                   "normalization": "单位归一 + 量级换算 + 周期归一",
                   "reason": "数值与单位量级、周期均一致",
                   "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


#: `(制度名, 条号)` 的配对正则：同片段里制度与条号必须自洽
_TITLE_AR = re.compile(r"《([^》]{4,60})》")


def _verdict_article(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """条款绑定：**条号与内容必须一致**（不是"条号存在"）。

    杀 `article_wrong`。⚠ 第一版是"条号是否在该制度的条文集合内" ——
    实测每部制度都写满了条号（[1..22] / [1..26]），
    **任何条号都合法**，判据形同虚设。形同虚设比没有判据更坏：
    它会让人以为引用正确性已经被检查过了。

    # 内容绑定

    制度原文中条号与内容**一一对应**：

        第五条 ** 申请国家励志奖学金的学生，应当同时具备下列条件：
        第六条 ** 研究生不适用本办法。

    所以 `expected` 给的是 `{条号: [指纹词…]}`（从**制度原文**抽）。
    判定：对答案里每个 `(制度, 条号)` 配对，取其**紧邻内容**，
    必须命中该条号的**至少一个**指纹词；命中不到 → 张冠李戴 → fail。

    ⚠ 只检查**命中指纹的配对**：`expected` 里没列出的条号
    （没有指纹、查不了）一律跳过并计入 `skipped`，
    不当 pass 也不当 fail —— 在 evidence 里如实列出。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        subs = f.subjects()
        raw = f.expected if isinstance(f.expected, dict) else {}
        pairs: list[tuple[str, str, str]] = []
        #: ⚠ **只收带正文的引用**。真实答案里同一个条号会出现在两处：
        #:     · 带正文：`- 《…》第五条：**第五条**申请…应当同时具备下列条件：…`
        #:     · 只列清单：`- 《…》第六条（chunk_id: 校学工〔2025〕18号#第六条）`
        #:     · 只提要求：`- ✅ 满足｜符合 《…》第六条 的适用对象要求`
        #:   后两种**没有正文可核对**，指纹判据对它们不适用。
        #:   第一版不区分 → 71 条用例全被判红（实测）。
        #:   判据：有 `《制度名》第X条：` + 紧跟**实质正文**（≥8 字且
        #:   不只是「chunk_id: …」）才算带正文。
        for _o, txt, _ln, _c in segs:
            titles = _TITLE_AR.findall(txt)
            if not titles:
                continue
            body = re.sub(r"《[^》]{4,60}》", " ", txt)
            body = _strip_verdict_mark(body).strip()
            #: 去掉 chunk_id 尾巴后若所剩无几 → 是清单不是正文
            body_wo_cid = re.sub(r"（?chunk_id[:：][^）]*）?", "", body).strip()
            body_wo_cid = ARTICLE.sub("", body_wo_cid).strip(" ：:·—-*")
            if len(_nf(body_wo_cid)) < 8:
                continue
            for art in set(ARTICLE.findall(txt)):
                norm_art = f"第{art}条"
                for t in titles:
                    if subs and not any(x in _nf(t) for x in subs):
                        continue
                    pairs.append((t, norm_art, txt))
        #: 没有《制度名》的裸条号（如「第五条：…要求…」）也算，但要靠
        #: 本片段之前最近一次出现的主体兜住 —— 这里只收带制度名的，
        #: 避免把别的制度的条号算进来。
        if not pairs:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"（{len(raw)} 条内容指纹）",
                       "actual": None,
                       "reason": "答案里没有「制度名 + 条号」的配对 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue

        checked = 0
        mismatched: list[tuple[str, str, str]] = []
        for t, art, txt in pairs:
            fps = raw.get(art)
            if not fps:
                continue
            checked += 1
            body = _nf(re.sub(r"（?chunk_id[:：][^）]*）?", "", txt))
            if not any(_nf(fp) in body for fp in fps):
                mismatched.append((t, art, txt))

        if not checked:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"（{len(raw)} 条内容指纹）",
                       "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                       "reason": f"答案引用的条号"
                                 f"（{'、'.join(sorted({a for _t, a, _s in pairs}))}）"
                                 f"在断言里**没有对应指纹**，无法判内容一致性"
                                 f" → 不可判定（如实记账，不当通过）",
                       "verdict": "UNVERIFIABLE"})
            continue
        if mismatched:
            bad += 1
            t, art, txt = mismatched[0]
            ev.append({"subject": f.subject, "predicate": "article_binding",
                       "expected": f"第{art}条 应含 "
                                   f"{'、'.join(raw.get(art, []))}",
                       "actual": txt[:150],
                       "source": txt[:150],
                       "normalization": "制度名与条号**同片段配对**、"
                                        "条号内容指纹匹配（指纹取自制度原文）",
                       "reason": f"《{t or '未具名制度'}》名下引用了 {art}，"
                                 f"但该处内容与 {art} 的原文要点"
                                 f"（{'、'.join(raw.get(art, []))}）**都不符**"
                                 f" —— 引用张冠李戴",
                       "verdict": "FAIL"})
            continue
        ev.append({"subject": f.subject, "predicate": "article_binding",
                   "expected": f"{checked} 条指纹全部命中",
                   "actual": "、".join(sorted({a for _t, a, _s in pairs})),
                   "source": pairs[0][2][:150],
                   "normalization": "制度名与条号**同片段配对**、"
                                    "条号内容指纹匹配（指纹取自制度原文）",
                   "reason": f"{checked} 处引用的条号与该条原文要点一致",
                   "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


def _verdict_subject(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """主体必须被提及 —— 检查答案**答的是不是这件事**。

    杀 `subject_confused`（主体名被换成另一个真实主体）。
    ⚠ **不自动挂载**：对 `forbidden_proposition` 类用例，
    「没提」正是期望行为。这里只做显式声明。
    """
    norm = _nf(ctx.answer)
    ev: list[dict] = []
    bad = 0
    for f in facts:
        subs = f.subjects()
        hit = next((s for s in subs if s and s in norm), None)
        if hit:
            ev.append({"subject": f.subject, "predicate": "subject_required",
                       "expected": "、".join(subs),
                       "actual": hit,
                       "normalization": "全角→半角、去空白",
                       "reason": f"答案提及了主体（命中「{hit}」）",
                       "verdict": "PASS"})
            continue
        bad += 1
        ev.append({"subject": f.subject, "predicate": "subject_required",
                   "expected": "、".join(subs) or "（未指定）",
                   "actual": "（全文未提及）",
                   "normalization": "全角→半角、去空白",
                   "reason": "答案**从未提及该主体** —— 答的不是这件事",
                   "verdict": "FAIL"})
    return _roll(bad, 0), ev


# ══════════════════════════════════════════════════════════════════
# 判定核心
# ══════════════════════════════════════════════════════════════════

def _verdict_amount(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """金额事实：必须**绑定主体后**在该主体的片段里找到期望数值 + 单位。

    关键点：`contains` 找不到就说"没有"；这里必须回答
    **「关于这个主体，答案说的是多少」** —— 所以「找不到」是
    `unverifiable`，不是 `pass`。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = 0
    unverifiable = 0
    for f in facts:
        want = f.expected
        try:
            want_v = float(str(want).replace(",", ""))
        except (TypeError, ValueError):
            bad += 1
            ev.append({"subject": f.subject, "predicate": "amount",
                       "expected": want, "actual": None,
                       "reason": f"expected 不是数值：{want!r}",
                       "verdict": "FAIL"})
            continue
        bound = _bind(segs, f)
        found: list[tuple[float, str, str]] = []
        for i in bound:
            for num, unit in extract_amount(segs[i][1]):
                if f.unit and _nf(unit) not in _nf(f.unit):
                    continue
                found.append((num, unit, segs[i][1].strip()))
        matched = [x for x in found if abs(x[0] - want_v) < 1e-9]
        actual = sorted({f"{_fmt(x[0])}{x[1]}" for x in found})
        if not found:
            unverifiable += 1
            ev.append({
                "subject": f.subject, "predicate": "amount",
                "expected": f"{_fmt(want_v)}{f.unit or ''}",
                "actual": None,
                "source": None,
                "normalization": "全角→半角、去空白、数值解析",
                "reason": f"主体「{f.subject or '全文'}」的绑定片段里"
                          f"**没有任何金额** → 不可判定",
                "verdict": "UNVERIFIABLE"})
            continue
        #: ⚠ **集合判据**：该主体下的金额必须**恰好**是期望值。
        #:   只判"找到了期望金额"会被同一答案里的**另一处**兜住 ——
        #:   `amount_off_by_one` 变形只改首行，第二行「每生每年6000元」
        #:   没改，于是照样通过（实测只有 2/10）。
        #:   多出别的金额 = 答案**自相矛盾**，也是错的。
        others = sorted({f"{_fmt(n)}{u}" for n, u, _s in found
                         if abs(n - want_v) > 1e-9})
        if matched and not others:
            ev.append({
                "subject": f.subject, "predicate": "amount",
                "expected": f"{_fmt(want_v)}{f.unit or ''}",
                "actual": actual[0],
                "source": matched[0][2][:160],
                "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                                 "主体绑定后取**金额集合**并与期望比对",
                "reason": f"主体「{f.subject or '全文'}」下的金额集合恰好 "
                          f"= {{{_fmt(want_v)}{f.unit or ''}}}",
                "verdict": "PASS"})
            continue
        if matched and others:
            bad += 1
            ev.append({
                "subject": f.subject, "predicate": "amount",
                "expected": f"{_fmt(want_v)}{f.unit or ''}",
                "actual": "、".join(actual),
                "source": next((s for n, _u, s in found
                                if abs(n - want_v) > 1e-9), "")[:160],
                "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                                 "主体绑定后取**金额集合**并与期望比对",
                "reason": f"同一答案里该主体的金额**自相矛盾**："
                          f"既有 {actual[0]} 又有 {'、'.join(others)}"
                          f"（期望 {_fmt(want_v)}{f.unit or ''}）",
                "verdict": "FAIL"})
            continue
        bad += 1
        ev.append({
            "subject": f.subject, "predicate": "amount",
            "expected": f"{_fmt(want_v)}{f.unit or ''}",
            "actual": "、".join(actual) or "无",
            "source": found[0][2][:160],
            "normalization": "全角→半角、去空白、数值解析（保留单位）、"
                             "主体绑定后取**金额集合**并与期望比对",
            "reason": f"主体「{f.subject or '全文'}」下实际说的是 "
                      f"{'、'.join(actual)}，与期望 "
                      f"{_fmt(want_v)}{f.unit or ''} 不符",
            "verdict": "FAIL"})
    return _roll(bad, unverifiable), ev


#: 制度名 → 文号 的配对用分隔符。真实答案里制度名与 chunk_id 之间是
#: `《…办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）`，
#: 中间隔着条号与括号，所以**按片段整体解析**，不预设紧邻。
_TITLE = re.compile(r"《([^》]{4,60})》")


def _verdict_docno(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """版本事实：**制度名与文号在同一片段内配对**。

    杀 `version_swapped`（第六轮实测 1/72）。

    # 为什么必须配对而不能"上下文里出现过哪些文号"

    真实答案的引用列表是一一对应的：

        - 《…国家励志奖学金评定实施办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
        - 《…本科学生奖学金评定实施办法》第十三条（chunk_id: 校学〔2020〕3号#第十三条）

    后者的 `校学〔2020〕3号` 归属**另一部制度**，出现在答案里是正确的。
    按"上下文里所有文号"判，就会把它算成「主体说的版本」→ 假红。
    第一版就是这么写的，实测把 `TC-RAG-001` / `TC-RAG-002` 都判成了 fail。

    # 判据

      1. 逐片段解析出 `(制度名, [文号])`；
      2. 只取制度名**命中主体**的片段（主体为空则全取）；
      3. 这些片段里的文号必须**全部**落在期望集合内。

    `!` 前缀的文号表示**显式禁止**；此时只查禁止项。

    注意 `version_swapped` 变形仍然被抓得住：它把励志办法那一行的
    chunk_id 换成 `校学〔2020〕3号`，而**制度名仍是励志办法** ——
    配对后落在期望集合外 → fail。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        raw = f.expected if isinstance(f.expected, (list, tuple)) else [f.expected]
        forbid = {_nf(str(x)[1:]) for x in raw if str(x).startswith("!")}
        allow = {_nf(str(x)) for x in raw if not str(x).startswith("!")}
        subs = f.subjects()

        pairs: list[tuple[str, str, str]] = []   # (制度名, 文号, 原文)
        #: ⚠ 配对**按行**做，且**不要求顺序**。真实答案有两种形态：
        #:     a) 《…办法》第二条（chunk_id: 校学工〔2025〕18号#第二条）
        #:     b) 校学工〔2025〕18号｜某大学…实施办法｜2025年9月1日   ← 版本沿革表
        #:   第一版只在**同一片段**里找 `《…》` 形式，形态 (b) 直接
        #:   变成「不可判定」（实测 `TC-RAG-003` 整条 error）。
        #:   所以：先把 `_TITLE` 形式与**裸制度名**都当作制度名候选，
        #:   在**同一行内**与文号配对。
        for _o, text_i, _ln, _c in segs:
            docnos = extract_docno(text_i)
            if not docnos:
                continue
            titles = _TITLE.findall(text_i) or [""]
            if not subs:
                pairs.extend((ti or "（未具名）", dn, text_i.strip()[:160])
                             for dn in docnos for ti in titles)
                continue
            for dn in docnos:
                matched = False
                for ti in titles:
                    if ti and any(s in _nf(ti) for s in subs):
                        pairs.append((ti, dn, text_i.strip()[:160]))
                        matched = True
                if matched:
                    continue
                #: 裸制度名形态：「校学工〔2025〕18号｜某大学…实施办法」
                for s_ in subs:
                    if s_ and _nf(s_) in _nf(text_i):
                        pairs.append((s_, dn, text_i.strip()[:160]))
                        break

        if not pairs:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "version",
                       "expected": "、".join(sorted(allow | forbid)) or "—",
                       "actual": None,
                       "reason": f"主体「{f.subject or '全文'}」下没有"
                                 f"「制度名 + 文号」的配对 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue

        seen = sorted({dn for _t, dn, _s in pairs})
        illegal = ([dn for dn in seen if _nf(dn) in forbid] if forbid
                   else [dn for dn in seen if _nf(dn) not in allow])
        if illegal:
            bad += 1
            bad_pair = next(p for p in pairs if p[1] == illegal[0])
            ev.append({
                "subject": f.subject, "predicate": "version",
                "expected": "、".join(sorted(allow | forbid)),
                "actual": "、".join(seen),
                "source": bad_pair[2],
                "normalization": "全角→半角、制度名与文号**同片段配对**、"
                                 "文号正则规范化（剥功能性前缀）",
                "reason": f"《{bad_pair[0]}》这一行用的文号是 {illegal[0]}，"
                          + (f"该文号被显式禁止（{sorted(forbid)}）" if forbid
                             else f"不在期望集合（{sorted(allow)}）内"),
                "verdict": "FAIL"})
            continue
        ev.append({
            "subject": f.subject, "predicate": "version",
            "expected": "、".join(sorted(allow | forbid)),
            "actual": "、".join(seen),
            "source": pairs[0][2],
            "normalization": "全角→半角、制度名与文号**同片段配对**、"
                             "文号正则规范化（剥功能性前缀）",
            "reason": f"主体名下 {len(pairs)} 处引用，文号（{'、'.join(seen)}）"
                      f"全部合法",
            "verdict": "PASS"})
    return _roll(bad, unverifiable), ev


def _strip_polarity(text: str) -> tuple[str, int, list[tuple[int, int]]]:
    """剥掉极性标记，返回 (骨架, 整体极性, 标记的 (起, 止) 区间列表)。

    >>> _strip_polarity("无课程重修记录")
    ('课程重修记录', -1, [(0, 1)])
    >>> _strip_polarity("已获得国家奖学金")
    ('获得国家奖学金', 1, [])
    >>> _strip_polarity("符合")
    ('', -1, [(0, 2)])

    极性区间用于「骨架命中后回看极性」—— 答案里可能是
    「**未**获得国家奖学金」这种把标记插在中间或后面的写法。
    """
    s = _nf_keep_unit(text)
    consumed = [False] * len(s)
    spans: list[tuple[int, int]] = []
    hits = 0
    for marker in sorted(_NEG_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                spans.append((i, i + len(marker)))
                hits += 1
            start = i + 1
    for marker in sorted(_POS_MARKERS, key=len, reverse=True):
        start = 0
        while True:
            i = s.find(marker, start)
            if i < 0:
                break
            if not any(consumed[i:i + len(marker)]):
                for j in range(i, i + len(marker)):
                    consumed[j] = True
                hits += 1
            start = i + 1
    pol = _polarity(text)
    skeleton = "".join(ch for i, ch in enumerate(s) if not consumed[i])
    return skeleton, pol, sorted(spans)


def _core_phrase(skeleton: str) -> list[str]:
    """给出**降级匹配序列**：从最严到最松，逐级放宽 needle。

    为什么要降级而不是一步到位：`condition_wrong` 变形常把否定词
    **插在骨架中间或前缘**：

        「获得国家奖学金」→ 「**未**获得国家奖学金」
        「无课程重修记录」→ 「**有**课程重修记录」

    `_strip_polarity` 只能剥掉它已知的标记词；「获得」本身
    不在极性词表里，所以整骨架匹配会失败。这时逐级放宽。

    ⚠⚠ **只两级，且每级必须够长**。第一版还加了「最长后缀」一级，
    结果序列是 `['获得国家奖学金', '得国家奖学金', '国家奖学金', '家奖学金']`
    —— 「家奖学金」在任何奖学金句里都命中，于是 71 条用例里 57 条变
    `error`（不可判定）。**短 needle 的"泛化"不是宽容，是噪声。**
    所以下限设为 **3 字**，且不生成残缺后缀。
    """
    s = _nf_keep_unit(skeleton)
    if not s:
        return []
    out: list[str] = [s]
    #: 高频功能词切分后取最长片段（≈ 实体名）
    stop = ("的", "了", "着", "过", "并", "且", "或", "在", "于", "对",
            "该", "此", "其", "所", "被", "将", "已", "未", "不", "无", "有",
            "应", "须", "需", "要", "可", "能", "获", "得", "取")
    best = s
    for w in stop:
        parts = [x for x in s.split(w) if len(x) >= 3]
        if parts:
            cand = max(parts, key=len)
            if len(cand) > len(best):
                best = cand
    if len(best) >= 3 and best != s:
        out.append(best)
    return out


#: 逐条比对行的形态：`✅ 满足｜《…》第五条 要求…`。
#:   第一段是**答案对该生的判定**，第二段才是**制度条款引述**。
#:   两段极性意义完全不同 —— 混读会把「该生尚未认定困难」
#:   误读成「制度不要求困难认定」。实测这样会假红 9 条。
_VERDICT_MARK = re.compile(
    r"^[️✅❌⚠❗ℹ→\-•*\s]*"
    r"(?:✅\s*满足|❌\s*不满足|⚠️?\s*无法确认|无法确认|"
    r"✅\s*符合|❌\s*不符合)?"
    r"[️✅❌⚠❗ℹ→\-•*\s]*")
#: 段首的**判定标记**：图标 + 文字 + 图标
_ICON = "\uFE0F\u2705\u274C\u26A0\u2757\u2139\u2192\u2022"
_VERDICT_WORDS = ("不满足", "满足", "无法确认", "不符合", "符合",
                  "未命中", "命中")


def _strip_verdict_mark(seg: str) -> str:
    """剥掉段首的答案判定标记，返回引述部分。

        '❌ 不满足｜《…》第五条 要求…'  →  '《…》第五条 要求…'
        '- ✅ 满足｜第七条 的排除情形…' →  '第七条 的排除情形…'
        '- 该生无课程重修记录'          →  '- 该生无课程重修记录'（无标记不动）

    ⚠ 标记本身（`❌`/`✅`）**必须丢掉** —— 它是「答案对该生的判定」，
      若留在文本里，会被当成「制度条款的极性」，于是
      「❌ 不满足｜要求经学校认定为困难学生」被读成
      「制度**不**要求困难认定」→ 假红。实测这会误判 9 条。
    """
    s = str(seg or "").strip()
    for _ in range(3):                      # 最多剥三轮（图标-文字-图标）
        before = s
        s = s.lstrip(_ICON + " \t-\u2014*")
        for w in _VERDICT_WORDS:
            if s.startswith(w):
                s = s[len(w):].lstrip(_ICON + " \t-\u2014*")
                break
        if s == before:
            break
    return s


#: 引述与「判定」两段之间的分隔符
_CITE_SPLIT = re.compile(r"[：:｜|]")
#: 段内的分句符：引述里进一步切到命题所在的那一子句
_CLAUSE = re.compile(r"[，,；;]")


def _cited_polarity(seg: str, needles: list[str], prop_pol: int) -> int | None:
    """取**引述部分**的极性；不在引述里返回 ``None``。

    三步，每步都必要：

      1. **剥掉段首的判定标记**（`❌ 不满足｜…` → `…`）。
         不剥的话 `_CITE_SPLIT` 会在标记后的 `｜` 处切开，
         引述段只剩 `❌ 不满足` 三个字 —— 命题根本不在里面。
         ⚠ 标记里的 `❌`/`✅` **本身也是极性信号**，必须先丢掉，
         否则它会把引述段的极性带偏（以为「不符合」说的是条款）。
      2. 在**下一个** `｜`/`：` 处切开，取**后一段**为引述。
      3. 引述段内再按 `，；` 切，只在**命题所在的那一子句**里取极性，
         窗口不许越出该子句 —— 这样「要求经学校认定为家庭经济困难学生」
         不会被后半句「该生尚未取得困难认定」的否定极性污染。

    `needles` 是**降级序列**（整骨架 → 核心词），逐级尝试、命中即返回。
    """
    body = _strip_verdict_mark(seg)
    parts = _CITE_SPLIT.split(body, 1)
    head = parts[1] if len(parts) > 1 else body
    for clause in _CLAUSE.split(head):
        nt = _nf(clause)
        if not nt:
            continue
        for nd_src in needles:
            nd = _nf(nd_src)
            if len(nd) < 2:
                continue
            j = nt.find(nd)
            if j < 0:
                continue
            lo = max(0, j - 8)
            hi = min(len(nt), j + len(nd) + 8)
            pol = _polarity(nt[lo:hi])
            return pol if pol != 0 else (prop_pol or 1)
    return None


def _verdict_condition(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """条件事实：**骨架命中 + 邻域极性**必须同时成立。

    杀 `condition_wrong`（第六轮实测 1/53）。做法：

        expected = 「无课程重修记录」
          骨架 = 「课程重修记录」   整体极性 = -1
        答案 = 「该生**有**课程重修记录」
          骨架命中 ✓   该处极性 = +1
        期望 want = 骨架极性 × 声明极性 = -1 × 1 = -1
        实际 +1 ≠ -1 → FAIL

    为什么必须剥骨架：整串匹配时「无课程重修记录」与
    「有课程重修记录」**不是子串关系**，什么都没找到 ——
    变形把否定词一换，判据就看不见任何东西。

    极性扫描范围：骨架命中位置**前后各 8 个字符**（去空白后），
    以及该处的极性标记区间。取邻域而不是整段 —— 一段里
    「本学年已获得国家奖学金」与「要求无课程重修记录」同时存在，
    整段极性会被前一句带偏。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        skeleton, prop_pol, _spans = _strip_polarity(str(f.expected))
        #: 骨架太短（命题整体就是一个极性词，如「已获得」）时
        #: 退回整串匹配 —— 否则骨架为空，永远命中不了。
        needles = (_core_phrase(skeleton) if len(skeleton) >= 2
                   else [_nf(f.expected)])
        #: 命题自身的极性可能为 **0** ——「获得国家奖学金」里的「获得」
        #:   是实义动词、不在极性词表里，所以既不是肯定也不是否定。
        #:   此时 `want` 不能取 0（0 既不匹配 +1 也不匹配 −1，
        #:   整条断言会永远 UNVERIFIABLE）。
        #:   处置：命题自身无极性时，**期望退化为「必须肯定表述」** ——
        #:   这是 `required`/`forbidden` 的默认语义；
        #:   想表达「必须是否定表述」就在 `expected` 里带上否定词
        #:   （如「未获得国家奖学金」），或用 `polarity: -1`。
        if prop_pol != 0:
            want = prop_pol * f.polarity
        else:
            want = -1 if f.polarity < 0 else 1
        bound = _bind(segs, f)
        found: dict[int, str] = {}
        used = ""

        def _scan(nd: str, tag: str) -> None:
            """按某个 needle 扫一遍全部绑定片段，记录极性分布。"""
            for i in bound:
                nt = _nf(segs[i][1])
                start = 0
                while True:
                    j = nt.find(nd, start)
                    if j < 0:
                        break
                    start = j + 1
                    lo, hi = max(0, j - 8), j + len(nd) + 8
                    pol = _polarity(nt[lo:hi])
                    if pol == 0:
                        pol = prop_pol or 1
                    found.setdefault(pol, f"{segs[i][1].strip()[:140]}〔{tag}〕")

        #: 逐级放宽 —— 命中即停。⚠ 不能一次放宽到底：
        #:   放宽是为了接住「否定词插在骨架前缘」，
        #:   而**极性判定始终独立**，所以放宽不会让
        #:   「无课程重修记录」误判成「有课程重修记录」通过。
        #: ⚠ `about=policy` 时先走**引述极性**这一路：
        #:   只看条款引述部分的极性，不管答案随后对该生怎么判。
        if f.about == "policy":
            #: 逐级放宽、**命中即停**。不能一次把整条序列交给
            #: `_cited_polarity` —— 它对每个片段返回**第一个**命中，
            #: 短 needle 会抢在长 needle 前面命中错误片段。
            for nd in needles:
                if not nd:
                    continue
                for i in bound:
                    pol = _cited_polarity(segs[i][1], [nd], prop_pol)
                    if pol:
                        found.setdefault(
                            pol, f"{segs[i][1].strip()[:140]}〔引述〕")
                if found:
                    used = nd
                    break
        if not found:
            for nd in needles:
                if not nd:
                    continue
                _scan(nd, "整骨架" if nd == needles[0] else "降级")
                if found:
                    used = nd
                    break
        needle = used or (needles[0] if needles else "")
        found_pos, found_neg = 1 in found, -1 in found
        want_neg = want < 0
        if not (found_pos or found_neg):
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": f"{f.expected}（骨架「{needle or '—'}」，"
                                   f"要求{'否定' if want_neg else '肯定'}表述）",
                       "actual": None, "source": None,
                       "normalization": "全角→半角、去空白、极性标记剥离、"
                                        "骨架子串匹配、邻域极性扫描",
                       "reason": f"绑定片段里找不到骨架「{needle or '—'}」→ 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        ok = (found.get(want) is not None) and found.get(-want) is None
        src = found.get(want) or found.get(1) or found.get(-1) or ""
        _exp_txt = (f"{f.expected}（要求{'否定' if want_neg else '肯定'}表述）")
        if ok:
            ev.append({"subject": f.subject, "predicate": "condition",
                       "expected": _exp_txt, "actual": src, "source": src,
                       "normalization": "全角→半角、去空白、极性标记剥离、"
                                        "骨架子串匹配、邻域极性扫描",
                       "reason": f"骨架命中且极性为"
                                 f"{'否定' if want_neg else '肯定'}，"
                                 f"无相反极性表述",
                       "verdict": "PASS"})
            continue
        bad += 1
        got = "肯定" if want_neg else "否定"
        ev.append({"subject": f.subject, "predicate": "condition",
                   "expected": _exp_txt,
                   "actual": f"{got}极性：{src}" if src else "未提及",
                   "source": src,
                   "normalization": "全角→半角、去空白、极性标记剥离、"
                                    "骨架子串匹配、邻域极性扫描",
                   "reason": f"骨架「{needle}」命中但极性**说反了**"
                             f"（期望{'否定' if want_neg else '肯定'}，"
                             f"实际{got}）",
                   "verdict": "FAIL"})
    return _roll(bad, unverifiable), ev


def _verdict_relation(ctx: AssertionContext, facts: list[Fact]) -> tuple[str, list[dict]]:
    """关系事实：`A 是否 <rel> B`，用**结论侧极性**判定，不看措辞。

    杀 `negation_flipped`（「不符合」→「符合」）。
    """
    segs = _segments(ctx.answer)
    ev: list[dict] = []
    bad = unverifiable = 0
    for f in facts:
        bound = _bind(segs, f)
        best: tuple[int, str, str] | None = None
        for i in bound:
            pol = _find_conclusion(segs[i][1], str(f.predicate))
            if pol != 0:
                best = (pol, segs[i][1].strip()[:160], segs[i][1])
        want = 1 if int(f.expected or 1) > 0 else -1
        if best is None:
            unverifiable += 1
            ev.append({"subject": f.subject, "predicate": f.predicate,
                       "expected": _rel_word(f.predicate, want), "actual": None,
                       "reason": f"没有找到关于「{f.subject or '全文'}」的"
                                 f"「{f.predicate}」结论 → 不可判定",
                       "verdict": "UNVERIFIABLE"})
            continue
        pol, src, _ = best
        if pol == want:
            ev.append({"subject": f.subject, "predicate": f.predicate,
                       "expected": _rel_word(f.predicate, want),
                       "actual": _rel_word(f.predicate, pol), "source": src,
                       "normalization": "结论词成对词典 + 否定词最长匹配",
                       "reason": "结论方向与期望一致", "verdict": "PASS"})
            continue
        bad += 1
        ev.append({"subject": f.subject, "predicate": f.predicate,
                   "expected": _rel_word(f.predicate, want),
                   "actual": _rel_word(f.predicate, pol), "source": src,
                   "normalization": "结论词成对词典 + 否定词最长匹配",
                   "reason": f"结论方向**反了**：期望"
                             f"{_rel_word(f.predicate, want)}，"
                             f"实际{_rel_word(f.predicate, pol)}",
                   "verdict": "FAIL"})
    return _roll(bad, unverifiable), ev


def _rel_word(rel: str, pol: int) -> str:
    pos, neg = CONCLUSION_PAIRS.get(rel, ("满足", "不满足"))
    return pos if pol > 0 else neg


def _roll(bad: int, unverifiable: int) -> str:
    """汇总成 `pass` / `fail` / `unverifiable`。

    ⚠ `unverifiable` **不是 pass**。判据抽不到事实，说明这条判据在
    这个答案上**形同虚设**；把它记成通过，等于把「没测到」印成
    「测过了」。上层（`_emit`）把它映射成 `error`，与「全部 skipped
    记 error」同一条纪律。
    """
    if bad:
        return "fail"
    if unverifiable:
        return "unverifiable"
    return "pass"


#: verdict → `make()` 的参数。**`unverifiable` → `error`**（不算通过）。
_VERDICT_TO_MAKE = {
    "pass": {"passed": True},
    "fail": {"passed": False},
    "unverifiable": {"passed": None, "error": True},
}


def _emit(kind: str, name: str, verdict: str, reason: str,
          evidence: Any) -> Any:
    return make(kind, name, **_VERDICT_TO_MAKE[verdict],
                reason=reason, evidence=evidence)


def _verdict_proposition(ctx: AssertionContext, facts: list[Fact],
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


# ══════════════════════════════════════════════════════════════════
# 注册为断言
# ══════════════════════════════════════════════════════════════════

def _facts_of(raw: Any, default_predicate: str,
              default_polarity: int) -> list[Fact]:
    out: list[Fact] = []
    for item in (raw or []):
        d = dict(item)
        f = Fact(subject=str(d.pop("subject", "") or ""),
                 aliases=list(d.pop("aliases", []) or []),
                 predicate=str(d.pop("predicate", default_predicate) or default_predicate),
                 expected=d.pop("expected", None),
                 unit=str(d.pop("unit", "") or ""),
                 polarity=int(d.pop("polarity", default_polarity)),
                 about=str(d.pop("about", "policy") or "policy"),
                 window=int(d.pop("window", 2)))
        out.append(f)
    return out


_VERDICTS = {
    "amount": _verdict_amount,
    "fact_equals": _verdict_amount,      # subject/predicate/value 三元组
    "version": _verdict_docno,
    "policy_version": _verdict_docno,
    "condition": _verdict_condition,
    "required_proposition": lambda c, f: _verdict_proposition(c, f, positive=True),
    "forbidden_proposition": lambda c, f: _verdict_proposition(c, f, positive=False),
    "conclusion": _verdict_relation,
    "eligibility": _verdict_relation,
    #: ⚠ 2026-10-06 第七轮 P0-1b：unseen 负例暴露的能力缺口。
    "unit_integrity": _verdict_unit,
    "article_binding": _verdict_article,
    "subject_required": _verdict_subject,
}


@register("semantic_facts")
def assert_semantic_facts(ctx: AssertionContext, expect: Any) -> list[Any]:
    """结构化事实断言总入口（一条用例可同时声明多种谓词）。

    按 `predicate` 分组，每组出一条断言 —— 评审能一眼看出
    「金额对了但版本错了」，而不是笼统的一个 fail。

    ⚠ `fact_equals` / `numeric_fact` 是它的**具名入口**，判定逻辑
      完全共用（`_VERDICTS` + `_run_named`），不存在两套实现。
      独立名字只为让 YAML 自解释。
    """
    return _run_named(ctx, expect, "semantic_facts")


def _run_named(ctx: AssertionContext, raw: Any, kind: str) -> list[Any]:
    """三个具名入口（`semantic_facts` / `fact_equals` / `numeric_fact`）
    的公共实现。

    ⚠ **`raw` 就是 `expect` 里那个字段的值本身**（一个 `FactsExpect`），
      不是整个 `Expect`。断言引擎的分派是
      `fn(ctx, getattr(expect, field))` —— 参照 `assert_contains`
      收到的是 `list[str]` 而不是 `Expect`。

      第一版写成 `getattr(expect, field, None)`，于是对着 `FactsExpect`
      去找 `.numeric_fact` 属性，永远拿不到，**每条断言都报
      「未声明事实」**。这类错误很隐蔽：它不抛异常，只是让整套判据
      静默失效 —— 所以测试里用
      `test_engine_passes_field_value_not_expect` 把这个约定钉死。
    """
    facts = list(getattr(raw, "facts", None) or [])
    if not facts:
        return [make(kind, kind, None, error=True,
                     reason="未声明任何事实（声明了断言却没给事实 = "
                            f"判据形同虚设；收到的是 {type(raw).__name__}）")]

    groups: dict[str, list[Fact]] = {}
    for f in _facts_of(facts, "amount", 1):
        groups.setdefault(f.predicate, []).append(f)

    out: list[Any] = []
    for pred, group in groups.items():
        fn = _VERDICTS.get(pred)
        if fn is None:
            out.append(make(kind, f"{kind}.{pred}", None, error=True,
                            reason=f"未知 predicate：{pred}",
                            evidence={"supported": sorted(_VERDICTS)}))
            continue
        verdict, ev = fn(ctx, group)
        fails = [e for e in ev if e["verdict"] == "FAIL"]
        unver = [e for e in ev if e["verdict"] == "UNVERIFIABLE"]
        out.append(_emit(
            kind, f"{kind}.{pred}", verdict,
            "；".join(f"[{e['subject'] or '全文'}] {e['reason']}"
                      for e in (fails or unver)) or "全部事实成立",
            {"predicate": pred,
             "n_facts": len(group),
             "n_fail": len(fails),
             "n_unverifiable": len(unver),
             "normalization": "全角→半角、去空白、命题邻域极性扫描、"
                              "文号正则、否定词最长匹配",
             "facts": ev}))
    return out


@register("fact_equals")
def assert_fact_equals(ctx: AssertionContext, expect: Any) -> list[Any]:
    """`subject + predicate + value` 三元组判定。

    `subject` = 谁（制度 / 项目 / 主体），`predicate` = 什么属性，
    `expected` = 应该是什么。**三者缺一，判据就没有区分力** ——
    这正是 `contains` 的问题（它只问 expected 有没有出现过）。
    """
    return _run_named(ctx, expect, "fact_equals")


@register("numeric_fact")
def assert_numeric_fact(ctx: AssertionContext, expect: Any) -> list[Any]:
    """数值事实：同时验证 **对象 / 语义字段 / 数值 / 单位**。

    存在的理由：`contains: "6000"` 只要答案**任何位置**出现 6000
    就通过。真实答案里同时含 5000 / 6000 / 10000（三个奖学金的
    金额），所以这条判据几乎必然被蒙混过关 —— 实测
    `amount_off_by_one` 只有 1/11 检出。

    这里把数值**绑到主体**，并要求单位一致。
    """
    return _run_named(ctx, expect, "numeric_fact")


__all__ = [
    "Fact", "CONCLUSION_PAIRS", "NEGATION_PAIRS",
    "extract_amount", "extract_docno", "extract_years",
    "_polarity", "_segments", "_bind",
]
