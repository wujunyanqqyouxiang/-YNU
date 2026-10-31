#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stated_facts.py · 从用户问句里抽取「自带事实」，支撑无身份资格判定

为什么需要它
------------
原实现里，资格判定**必须**有学号：不从问句里抽到学号就去业务库代查，
查不到就直接拒答（"请先告诉我你的学号"）。这等于要求每个想自测
"我够不够条件"的人先把学号交出来。

但现实里大量提问者**不该、也不必**交学号：

  · 帮同学问一句；            · 毕业前预判自己够不够；
  · 只想按制度核一下分数；    · 不想为了一句话先去找自己的学号。

于是补一条**无身份判定**通路：不查库、不认人，用户把关键事实写进问题
（"我综测 79.5，无重修，无欠费，认定为一般困难，能申请国家励志奖学金吗"），
我们只做两件事：把「用户说的」与「制度条款」逐条比对，以及
**明确说出哪些判定项因为用户没提而无法确认**。

设计纪律
--------
1. **一个字都不猜**。用户没提的项就不填，判定结果里那一项必须是
   「无法确认」或进入"未提供"清单——绝不用默认值补齐后冒充结论。
   这一点比多抽几个字段重要得多。
2. **不覆盖权威数据**。问句里同时有学号时，优先走学号查库（loop 层保证）。
3. **抽取失败不抛错**。一句可判定事实都抽不到就返回空 dict，
   由调用方给出引导语，而不是崩掉。
"""
from __future__ import annotations

import re
from typing import Any

# ──────────────────────────────────────────────────────────── 字段与展示名
#: 判定会用到的输入项 → 中文展示名。问句里没出现的，会进「未提供」清单，
#: 在最终回答里**明说"这几项没判"**，而不是默认成"满足"。
FIELD_LABELS: list[tuple[str, str]] = [
    ("composite_score", "综合素质测评得分"),
    ("is_graduate", "学历层次（本科/研究生）"),
    ("study_years", "在校学习年限"),
    ("difficulty_level", "家庭经济困难认定"),
    ("difficulty_valid", "困难认定有效期"),
    ("has_retake", "课程重修记录"),
    ("has_arrears", "学费缴纳情况"),
    ("awards", "已获奖励资助项目"),
    ("public_funded", "是否公费/免费教育"),
]

#: 这些词出现在「指标名」与「数字」之间时，说明用户在**引用制度**而不是
#: 陈述自己（如「综测不低于 80 分」），此时绝不能当成他的分数。
_POLICY_CONNECTORS = ("不低于", "不高于", "达到", "要求", "需", "应", "低于", "高于", "至少")

_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}

_METRIC_PATTERNS: list[tuple[str, str]] = [
    ("composite_score", r"(?:我的?|本人)?(?:综测|综合素质测评|综合测评)(?:成绩|得分|分数)?"),
    ("moral_score", r"(?:我的?|本人)?(?:德育分|德育素质|思想道德素质)(?:成绩|得分|分数)?"),
    ("weighted_avg", r"(?:我的?|本人)?(?:加权平均分|加权平均成绩|加权成绩|平均分|均分)"),
]

#: 会被「已获/拿过」这类标记触发的在册奖项名。
#  ⚠ 「国家奖学金」不是「国家励志奖学金」的子串，二者不会互串。
_AWARD_NAMES = [
    "国家励志奖学金", "国家奖学金", "省政府励志奖学金", "省政府奖学金",
    "国家助学金", "校级奖学金", "校级三等奖学金", "校级二等奖学金",
    "校级一等奖学金", "优秀学生干部奖", "西部开发助学工程助学金",
]
_HELD_MARKERS = ("已获", "已获得", "获得过", "获得", "拿过", "荣获", "有过",
                 "曾获", "取得了", "拿到")


def _num(s: str) -> float | int:
    v = float(s)
    return int(v) if v.is_integer() else v


def _extract_metrics(q: str) -> dict[str, Any]:
    """抽取分数类指标。只认「指标名 + （是/为） + 数字」这种陈述句式。"""
    out: dict[str, Any] = {}
    for key, name_re in _METRIC_PATTERNS:
        if key in out:
            continue
        # 指标名与数字之间最多夹 8 个非数字字符（"是"、"："、"成绩" 等）
        m = re.search(name_re + r"\s*([^0-9]{0,8}?)\s*(\d{2,3}(?:\.\d+)?)\s*分?", q)
        if not m:
            continue
        if any(w in m.group(1) for w in _POLICY_CONNECTORS):
            continue                       # 在引用制度，不是在说自己
        out[key] = _num(m.group(2))
    return out


def _extract_graduate(q: str) -> bool | None:
    if re.search(r"(不是|非|并非|不属于)\s*研究生", q):
        return False
    if re.search(r"研究生", q):
        return True
    if re.search(r"本科生|本科在读|本科学生|本科阶段", q):
        return False
    return None


def _extract_study_years(q: str) -> int | None:
    m = re.search(r"大([一二两三四五])", q)
    if m:
        return _CN_NUM.get(m.group(1))
    m = re.search(r"在校(?:学习)?(?:已)?(?:满)?\s*(\d+|[一二两三四五六])\s*年", q)
    if m:
        s = m.group(1)
        return int(s) if s.isdigit() else _CN_NUM.get(s)
    return None


def _extract_difficulty(q: str) -> tuple[str | None, str | None]:
    """返回 (认定等级, 认定学年)。未提及返回 (None, None)。"""
    if re.search(r"(?:没有|无|未|尚未|不是|没)\s*(?:取得|通过|获得|办)?\s*困难认定"
                 r"|未认定为困难|不是困难生|没有困难认定|没被认定为困难|不符合困难认定", q):
        return "未认定", None
    level = None
    m = re.search(r"(一般困难|特殊困难|特别困难)", q)
    if m:
        level = m.group(1)
    elif re.search(r"困难生|困难认定|认定为困难|家庭经济困难|经济困难学生|贫困生", q):
        level = "困难"
    year = None
    m = re.search(r"(20\d{2})\s*[-—－~至]\s*(20\d{2})", q)
    if m and level:
        year = f"{m.group(1)}-{m.group(2)}"
    return level, year


def _extract_difficulty_valid(q: str) -> bool | None:
    """困难认定是否在有效期内。

    ⚠ 2026-10-05 硬核复审：旧实现**先判肯定后判否定**，而肯定式
      `(?:还在|仍在|处于|在)?有效期内` 会命中「**不**在有效期内」里的
      「在有效期内」—— 于是「困难认定不在有效期内」被解析成
      `difficulty_valid=True`（用户实测）。这是**语义反转**，比漏抽危险得多：
      它让一个本该被否决的人拿到"符合"的结论。

      修法与 `_extract_bool` 一致：**先判否定再判肯定**。
      否定式里显式收「不在/已过/超出/脱离」等前缀，避免再被子串吃掉。
    """
    #: 否定式必须**齐全**：只要用户说"不在 / 过了 / 超出 / 失效"任一种，
    #: 一律判 False，且优先于肯定式。
    if re.search(
            r"不在\s*(?:有效期限?|有效期)\s*(?:之?内|里)?"
            r"|不在\s*效期"
            r"|已?过(?:了)?\s*(?:有效期限?|有效期)"
            r"|(?:有效期限?|有效期)\s*已?过"
            r"|超出\s*(?:有效期限?|有效期)"
            r"|脱离\s*(?:有效期限?|有效期)"
            r"|已过期|过期了|已失效|失效了|超期了?|已超期", q):
        return False
    if re.search(r"(?:还在|仍在|处于|在)?\s*(?:有效期限?)\s*(?:之?内|里)?"
                 r"|未过期|还没过期|没过期|仍有效|有效中", q):
        return True
    return None


def _extract_bool(q: str, neg_re: str, pos_re: str) -> bool | None:
    """先判否定再判肯定 —— 「无重修」里也含「重修」，顺序反了会判错。"""
    if re.search(neg_re, q):
        return False
    if re.search(pos_re, q):
        return True
    return None


#: 学年形态：「2024-2025」「2024—2025」「2024/2025」+ 可选「学年」。
#: 年份用 20XX，避免把绩点/分数（85、3.21）误当学年。
#:
#: ⚠ 2026-10-05 硬核复审：「学年」二字**必须可选**。旧式要求必须出现
#:   「学」字，于是「已获2024-2025国家奖学金」里的学年**完全抽不到** ——
#:   连带 `award_records[].academic_year` 为 None、`apply_academic_year`
#:   也为 None，"同学年已获奖→一票否决"这条规则在自述通路上形同虚设。
#:   用户不会为了迁就解析器而特意写「学年」二字。
_AY_RE = re.compile(r"(20\d{2})\s*[-—－~/]\s*(20\d{2})\s*(?:学年?|年度)?")


def _extract_academic_years(q: str) -> list[tuple[int, int, str]]:
    """返回 [(起, 止, "2024-2025")]，按出现位置排序。"""
    out: list[tuple[int, int, str]] = []
    for m in _AY_RE.finditer(q):
        out.append((m.start(), m.end(), f"{m.group(1)}-{m.group(2)}"))
    return out


#: 否定标记。作用域默认延伸到**下一个句读符或转折连词**为止 ——
#: 「我未获得国家奖学金，但我申请了助学金」里，前半句的「未」不该吞掉后半句。
_NEG_MARKERS = ("未曾", "不曾", "尚未", "并非", "没有", "不是", "未", "没",
                "无", "不")
#: 转折连词：否定作用域到此为止（后面是新的一层意思）。
_NEG_SCOPE_STOP = ("但是", "但", "不过", "然而", "可是", "只是", "除外", "除了")
_CLAUSE_BOUND_RE = re.compile(r"[，,。；;、！？!?]")


def _negation_spans(q: str) -> list[tuple[int, int]]:
    """返回每个否定词的**作用域** `(start, end)`，按出现位置排序。

    为什么要算作用域而不是全局命中：
      全局命中会把「我**没**获奖，但**已获**国家助学金」里的助学金也否掉；
      只看紧邻两字又覆盖不到「**未**获得过任何**奖学金**」这种间隔写法。
    作用域 = 从否定词起，到最近的（转折连词 | 句读符 | 串尾）为止。
    """
    spans: list[tuple[int, int]] = []
    for mark in _NEG_MARKERS:
        for m in re.finditer(re.escape(mark), q):
            s = m.start()
            e = len(q)
            for stop in _NEG_SCOPE_STOP:
                p = q.find(stop, s + len(mark))
                if p != -1:
                    e = min(e, p)
            bm = _CLAUSE_BOUND_RE.search(q, s + len(mark))
            if bm:
                e = min(e, bm.start())
            spans.append((s, e))
    return spans


def _is_negated(q: str, spans: list[tuple[int, int]], pos: int) -> bool:
    """`pos` 处的词是否落在某个否定标记的作用域内。"""
    return any(s < pos < e for s, e in spans)


def _extract_awards(q: str) -> tuple[list[str] | None, list[str]]:
    """抽取在册奖项名，返回 `(已获, 明确否认)`。

      · 已获 = None 表示用户没提；`[]` 表示明确说"什么奖都没有"；
      · 明确否认 = 用户点名说**没有**某奖（如「我未获得国家奖学金」）。

    ⚠ 2026-10-05 硬核复审：旧实现把「我**未获得**国家奖学金」里的
      「获得」当成持有标记，抽成 `awards=['国家奖学金']` 并生成获奖记录 ——
      **语义反转**，直接触发第七条「本学年已获得国家奖学金」的一票否决，
      把一个本来够格的人判成不合格。
      根因是只认「持有标记」不认「否定作用域」。现在两条都要判，
      且否定优先（与 `_extract_bool` / `_extract_difficulty_valid` 同口径）。
    """
    if re.search(r"(?:无|没有|未|没)\s*(?:获得|拿|取得|获)?\s*(?:过)?\s*"
                 r"(?:任何|其他|其它|别的)?\s*"
                 r"(?:奖项|奖学金|奖励|奖助(?:项目|学金)?|获奖)", q):
        return [], []
    held: list[str] = []
    denied: list[str] = []
    neg_spans = _negation_spans(q)
    # ⚠ 2026-09-29（复审 P1-1）：窗口原先只有 7 字，**跨不过一个学年**——
    #   「已获2024-2025学年国家奖学金」里「国家奖学金」前 7 字是
    #   “4-2025学年”，持有标记被学年挤出了窗口，于是判成「没提过获奖」。
    #   现在先把学年片段抹掉（换成等长占位），窗口放宽到 16 字：
    #   窗口只用来跨标点与语气词，不再被学年的长度吃掉。
    masked = _AY_RE.sub(lambda m: "\u3000" * len(m.group(0)), q)
    # ⚠ 窗口**不得跨句读符**：否则上一小句的「已获」会把下一小句里的
    #   **申请目标**（「能申请国家励志奖学金吗」）也算成已获奖项 ——
    #   实测导致跨学年场景里申请目标自己成了「兼得冲突」。
    bound_at = [m.end() for m in re.finditer(r"[，,。；;、]", masked)]
    for name in _AWARD_NAMES:
        for m in re.finditer(re.escape(name), masked):
            lo = max((b for b in bound_at if b <= m.start()), default=0)
            window = masked[max(lo, m.start() - 16):m.start()]
            if not any(k in window for k in _HELD_MARKERS):
                continue
            pos = m.start()
            if _is_negated(q, neg_spans, pos):
                denied.append(name)
            else:
                held.append(name)
            break
    return (held or None), denied


def _extract_award_records(q: str) -> list[dict[str, Any]] | None:
    """抽出「奖项 + 其相邻学年」的明细，形状与查库通路**同构**。

    ⚠ 2026-09-29（复审 P1-1 根因 3）：旧版只抽奖项**名字**，学年恒缺失，
      于是 `rules.award_hit_in_year` 的三态判定在自述通路上永远走
      「学年无法确认」那一支 —— 跨学年场景也就永远判不出「符合」。
      判据缺一半，结论只能是不确定；补上学年才能真正三态。

    学年取「与本奖项名距离最近、且在同一个小句内」的那一个：
      「2024-2025学年已获国家奖学金，能申请国家励志奖学金吗」
        → 国家奖学金 ← 2024-2025（紧邻其前）
        → 国家励志奖学金 ← 无（它是**申请目标**，不是已获奖项）
    """
    held, _denied = _extract_awards(q)
    if not held:
        return None
    years = _extract_academic_years(q)
    # 句读切分：学年只在**同一小句**内与奖项配对，避免跨小句错配
    bounds = [m.end() for m in re.finditer(r"[，,。；;、]", q)]
    recs: list[dict[str, Any]] = []
    for name in held:
        pos = q.find(name)
        seg_lo = max((b for b in bounds if b <= pos), default=0)
        seg_hi = min((b for b in bounds if b > pos), default=len(q))
        near = [y for y in years if seg_lo <= y[0] and y[1] <= seg_hi]
        ay = min(near, key=lambda y: abs(pos - y[1]))[2] if near else None
        recs.append({"academic_year": ay, "award_name": name})
    return recs


def _extract_apply_year(q: str) -> str | None:
    """本次**申请所评**学年。

    与已获奖项的学年是两件事：问句里常同时出现「2024-2025 已获X」与
    「（本次）申请 Y」。判定「同一学年内」比的是**申请学年**，
    所以这里取的是**未被 `已获`/`曾获` 类标记修饰**的那个学年；
    若句里只有一个学年且明确挂在已获奖项上，则申请学年**未知**（返回 None），
    由调用方回落到当前学期。
    """
    years = _extract_academic_years(q)
    if not years:
        return None
    held_marks = tuple(_HELD_MARKERS)
    for lo, hi, txt in years:
        # ⚠ 2026-09-29：判据要**两侧都看**。学年在奖项名之前同样常见：
        #   「已获**2024-2025学年**国家奖学金」——只看后侧会把它
        #   误判成申请学年（实测踩到），而正确答案是「该奖项属于 2024-2025」。
        before, after = q[max(0, lo - 6):lo], q[hi:hi + 6]
        near = before + after
        if (any(k in near for k in held_marks)
                or any(n in near for n in _AWARD_NAMES)):
            continue          # 挂在**已获奖项**上，不是申请学年
        return txt
    return None


def extract_stated_facts(query: str) -> tuple[dict[str, Any], list[str]]:
    """从问句里抽出自带事实。

    返回 `(data, unstated_labels)`：
      · data —— 只含用户**确实说了**的字段（可能为空 dict）；
      · unstated_labels —— 判定需要、但用户没提的项的中文名，
        调用方应把它们写进回答，让人知道哪些条件其实没判。
    """
    q = (query or "").strip()
    data: dict[str, Any] = {}

    data.update(_extract_metrics(q))

    grad = _extract_graduate(q)
    if grad is not None:
        data["is_graduate"] = grad

    years = _extract_study_years(q)
    if years is not None:
        data["study_years"] = years

    level, year = _extract_difficulty(q)
    if level is not None:
        data["difficulty_level"] = level
        if year:
            data["difficulty_academic_year"] = year

    valid = _extract_difficulty_valid(q)
    if valid is not None:
        data["difficulty_valid"] = valid

    retake = _extract_bool(
        q,
        r"(?:无|没有|未|没|不曾|不存在)\s*(?:课程)?重修|无挂科|没有挂科|没挂过科|无补考|没补考",
        r"(?:有|存在)\s*(?:课程)?重修|重修过|挂过科|有挂科|有补考|有不及格")
    if retake is not None:
        data["has_retake"] = retake

    arrears = _extract_bool(
        q,
        r"(?:无|没有|不|未|没)\s*(?:无故)?欠费|没欠费|已缴清|学费已缴|不拖欠|已缴费|没有拖欠",
        r"欠费|未缴(?:清)?学费|没交学费|学费未交|拖欠学费|学费没缴")
    if arrears is not None:
        data["has_arrears"] = arrears

    awards, denied = _extract_awards(q)
    if awards is not None:
        data["awards"] = awards
        # ⚠ 2026-09-29（复审 P1-1）：自述通路也要给**带学年**的明细，
        #   否则 `rules.award_hit_in_year` 的「同一学年内」永远无法判定。
        data["award_records"] = _extract_award_records(q) or []
    #: ⚠ 2026-10-05：点名否认的奖项必须**单独**带出去。
    #:   旧实现把「我未获得国家奖学金」抽进 `awards`，等于把用户的
    #:   否定陈述当成持有证据。下游不得把 `denied_awards` 当持有项使用。
    if denied:
        data["denied_awards"] = denied
    apply_ay = _extract_apply_year(q)
    if apply_ay:
        data["apply_academic_year"] = apply_ay

    # 公费/免费教育：**必须先判否定**。制度里的排除情形是「已享受公费教育」，
    # 而用户极可能写「我不是公费生」——若只看关键词就会把否定读成肯定，
    # 凭空给用户扣一个一票否决（`_extract_bool` 同一坑，这里同理）。
    if re.search(r"(?:不是|非|并非|不属于|没有|未享受|不享受)\s*"
                 r"(?:公费(?:师范)?生?|免费师范生?|公费教育|免费教育|定向培养|公费培养)", q):
        data["public_funded"] = False
    elif re.search(r"公费(?:师范)?生?|免费师范|公费教育|免费教育|定向培养|公费培养", q):
        data["public_funded"] = True

    unstated = [label for key, label in FIELD_LABELS if key not in data]
    return data, unstated


def has_any_fact(data: dict[str, Any]) -> bool:
    """是否提供了足以做判定的自带事实。

    只提到"学历层次"这一项通常是在问适用对象，也算有效输入；
    但一个字都没提供（如"我能申请国家励志奖学金吗"）就不该硬判——
    那种情况由调用方引导用户补充信息或给学号。
    """
    return bool(data)
