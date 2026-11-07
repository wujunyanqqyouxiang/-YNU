#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rules.py · 从检索到的条款文本中抽取「可判定规则」，再与学生数据联立比对。

设计要点（这是本项目"不编造制度内容"的技术落点）
------------------------------------------------
**阈值一律从知识库文本里正则抽取，代码中不写任何政策数值。**
这里的正则只编码"中文制度惯用表述 → 规则类型"这一层语义映射，例如
「综合素质测评得分原则上达到 80 分及以上」→ `min_metric(composite, >=, 80)`。
数值 80 来自条款原文，不是常量。

若抽取不到对应规则，判定结果就是 `unknown`，回答必须如实说"未找到相关规定"，
不允许用常识补一个门槛。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .rag import RetrievedChunk

# ──────────────────────────────────────────────────────────── 规则模型

# 规则类型
K_MIN_METRIC = "min_metric"            # 分数/排名类阈值
K_NO_RETAKE = "no_retake"              # 无重修记录
K_NEED_DIFFICULTY = "need_difficulty"  # 需困难认定（前置条件）
K_DIFFICULTY_VALID = "difficulty_validity"   # 认定有效期
K_EXCLUDE = "exclude_if"               # 排除项（一票否决）
K_NOT_APPLICABLE = "not_applicable"    # 适用对象排除
K_AMOUNT = "amount"                    # 金额标准
K_STUDY_DURATION = "study_duration"    # 在校学习期要求
K_WARNING = "warning_condition"        # 学业警示条件（阶段2）

# 指标名（对应 mock 数据库 assessment 字段）
M_COMPOSITE = "composite_score"        # 综合素质测评得分
M_MORAL = "moral_score"                # 思想道德素质分
M_WEIGHTED = "weighted_avg"            # 加权平均成绩
M_RANK_LEARNING = "rank_learning_pct"  # 学习排名百分位
M_RANK_COMPOSITE = "rank_composite_pct"

METRIC_LABEL = {
    M_COMPOSITE: "综合素质测评得分",
    M_MORAL: "思想道德素质分",
    M_WEIGHTED: "加权平均成绩",
    M_RANK_LEARNING: "学习成绩排名",
    M_RANK_COMPOSITE: "综合素质测评排名",
}


@dataclass
class Rule:
    kind: str
    article_no: str
    chunk_id: str
    doc_title: str
    doc_number: str
    text: str                       # 条款原文（截断）
    params: dict[str, Any] = field(default_factory=dict)
    source_set: str = ""
    doc_id: str = ""

    @property
    def cite(self) -> str:
        return f"《{self.doc_title}》{self.article_no}" if self.article_no \
            else f"《{self.doc_title}》"


def _rule_dedup_key(rule: Rule) -> tuple[Any, ...]:
    """Return the identity of one independently evaluated policy condition.

    `difficulty_validity` is evaluated from the single structured boolean
    `student.difficulty_valid`; an explicit duration and a second phrase that
    says the result must be in force describe the same check for one article.
    Its extraction metadata therefore must not create duplicate student-facing
    checks. Other rule kinds retain their parameters because one article may
    contain several distinct thresholds or exclusion grounds.
    """
    params = (() if rule.kind == K_DIFFICULTY_VALID else
              tuple(sorted((k, str(v)) for k, v in rule.params.items())))
    return rule.kind, rule.article_no, rule.doc_id or rule.doc_title, params


def _prefer_dedup_rule(existing: Rule, candidate: Rule) -> bool:
    """Keep the explicit validity duration over a generic in-force duplicate."""
    return (candidate.kind == K_DIFFICULTY_VALID
            and candidate.params.get("academic_years") is not None
            and existing.params.get("academic_years") is None)


@dataclass
class Check:
    rule: Rule
    status: str                     # satisfied | violated | unknown | not_applicable | ambiguous
    detail: str
    student_value: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.rule.kind,
            "cite": self.rule.cite,
            "chunk_id": self.rule.chunk_id,
            "status": self.status,
            "detail": self.detail,
            "student_value": self.student_value,
            "clause": _snip(self.rule.text, 150),
        }


def _snip(t: str, n: int) -> str:
    t = re.sub(r"\s+", "", t or "")
    return t if len(t) <= n else t[:n] + "…"


def _num(s: str) -> float:
    return float(s)


def _academic_year_count(raw: str) -> int | None:
    """Parse Arabic or common Chinese counts such as 2 / 二 / 十一 academic years."""
    value = str(raw or "").strip()
    if value.isdigit():
        parsed = int(value)
        return parsed if parsed > 0 else None
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3,
              "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if value == "十":
        return 10
    if "十" in value:
        left, right = value.split("十", 1)
        if len(left) > 1 or len(right) > 1:
            return None
        tens = 1 if not left else digits.get(left)
        ones = 0 if not right else digits.get(right)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(value) == 1 and value in digits and digits[value] > 0:
        return digits[value]
    return None


_ACADEMIC_YEAR_RE = re.compile(r"^(\d{4})\s*[-–—]\s*(\d{4})(?:学年)?$")


def _valid_for_academic_year_period(assessment_year: Any, application_year: Any,
                                   duration: Any) -> bool | None:
    """Evaluate a source-derived validity window using academic-year labels.

    `None` means a label or duration was not usable; callers may then rely on
    an explicit boolean fact, or preserve the unknown state.
    """
    try:
        years = int(duration)
    except (TypeError, ValueError):
        return None
    if years <= 0:
        return None
    assessment = _ACADEMIC_YEAR_RE.fullmatch(str(assessment_year or "").strip())
    application = _ACADEMIC_YEAR_RE.fullmatch(str(application_year or "").strip())
    if not assessment or not application:
        return None
    assessment_start, assessment_end = map(int, assessment.groups())
    application_start, application_end = map(int, application.groups())
    if (assessment_end != assessment_start + 1
            or application_end != application_start + 1):
        return None
    offset = application_start - assessment_start
    return 0 <= offset < years


# ────────────────────────────────────────────── 不可兼得的项目清单
#
# 制度原文（两处口径一致，可核对）：
#   《某大学本科生国家励志奖学金评定实施办法》**第八条**：
#     「同一学年内，国家奖学金、国家励志奖学金、省政府奖学金、
#       省政府励志奖学金**不可兼得**。」
#   《某大学本科学生奖学金评定实施办法》**第四条**：同一句。
#
# ⚠ 2026-09-28 修的真实产品缺陷：旧实现写的是 `hit = bool(student["awards"])`
#   —— **只要有过任何获奖记录就判"不可兼得"**。于是只拿过**校级三等奖学金**
#   的 2023007 被一票否决，判定成"不符合"。
#   制度列举的是**这四类**互相排斥，校级奖学金、助学金、竞赛奖励都不在其列。
#   把"有奖"当成"有冲突"是把排除条件放大到了制度之外。
#
# ⚠ 光对奖项名还不够：条文限定的是「**同一学年内**」。跨学年的同类奖项
#   不构成排斥（上一学年的国家奖学金不影响本学年申请励志奖学金）。
#: 制度列举的、互相不可兼得的四类项目（**不含**校级奖学金）
MUTUALLY_EXCLUSIVE_AWARDS = (
    "国家奖学金",
    "国家励志奖学金",
    "省政府奖学金",
    "省政府励志奖学金",
)


def award_hit_in_year(student: dict[str, Any],
                      names: Iterable[str]) -> tuple[bool, bool, str]:
    """判定「**同一学年内**已获得 `names` 中某项」是否成立。

    ⚠ 这是 2026-09-28 复审（P1-1）修的真实缺陷的落点。制度第七条写的是
      「**同一学年内**已获得国家奖学金的」「**同一学年内**已获得西部开发
      助学工程助学金的」，第八条写的是「**同一学年内**…不可兼得」——
      三条都是**带学年限定**的排除项。旧实现只对第八条查了学年，
      第七条那两条**只比奖项名**，于是：

        学生 2023007 曾于 **2024—2025** 学年获国家奖学金，
        本次申请所评学年是 **2025—2026** —— 跨学年，本不该构成排除，
        却被第七条一票否决判成「不符合」。

      把"曾经获得过"当成"本学年获得"是把排除条件放大到了制度之外，
      与更早那个"有任意获奖即冲突"是同一类错误，只是更隐蔽。

    返回 `(命中?, 学年可判定?, 依据文字)` —— **三态**，调用方必须区分：

      · `(True,  True,  why)`  → 属同一学年，排除情形成立，可一票否决；
      · `(False, True,  why)`  → 未获该类奖 / 获奖学年与申请学年不同，不成立；
      · `(_,     False, why)`  → **学年不可比对**（获奖记录缺学年，或申请学年
        未知）。此时调用方**必须判 `unknown`**，不得据此处以一票否决 ——
        把"不知道是哪一年"当成"就是这一年"，正是本次修掉的缺陷，而且方向
        完全相反：证据不足时的一票否决比漏判更伤用户。
    """
    wanted = tuple(names)
    rows = student.get("award_records")
    apply_ay = (student.get("apply_academic_year") or "").strip()

    # 无带学年明细 → 只能按奖项名粗判，且**明确标注学年不可比对**
    if rows is None:
        flat = [n for n in (student.get("awards") or []) if n in wanted]
        if not flat:
            return False, False, ""
        return True, False, "获奖记录缺少学年明细，无法确认是否为同一学年"

    matched = [r for r in rows if r.get("award_name") in wanted]
    if not matched:
        return False, True, ""
    if not apply_ay:
        return True, False, "本次申请所评学年未提供，无法确认是否为同一学年"

    same = [r for r in matched if r.get("academic_year") == apply_ay]
    if same:
        which = "、".join(f"{r['award_name']}（{r.get('academic_year')} 学年）"
                         for r in same)
        return True, True, f"同学年（{apply_ay}）已获 {which}"

    others = [r for r in matched if r.get("academic_year") != apply_ay]
    if all(r.get("academic_year") for r in others):
        which = "、".join(f"{r['award_name']}（{r.get('academic_year')} 学年）"
                         for r in others)
        return False, True, (f"曾获 {which}，与本次申请所评学年"
                             f"（{apply_ay}）不同，不构成「同一学年内」")
    return True, False, "获奖记录中有该类奖项但学年缺失，无法确认是否为同一学年"


def mutual_exclusion_hit(student: dict[str, Any]) -> tuple[bool, bool, str]:
    """「不可兼得」排除情形（第八条）的判定，委托给 `award_hit_in_year`。"""
    return award_hit_in_year(student, MUTUALLY_EXCLUSIVE_AWARDS)


# ──────────────────────────────────────────────────────────── 抽取器

_N = r"(\d+(?:\.\d+)?)"


def _extract_from_clause(text: str, rule: Rule) -> list[Rule]:
    """对单条条款文本跑全部抽取器。"""
    out: list[Rule] = []
    t = re.sub(r"\s+", "", text)

    def add(kind: str, params: dict[str, Any]) -> None:
        out.append(Rule(kind=kind, article_no=rule.article_no, chunk_id=rule.chunk_id,
                        doc_title=rule.doc_title, doc_number=rule.doc_number,
                        doc_id=rule.doc_id, text=text, params=params,
                        source_set=rule.source_set))

    # ---- 阈值类：综合素质测评 ----
    for m in re.finditer(r"综合素质测评(?:得分)?[^。；]{0,16}(?:达到|不低于|≥|>=[^。；]{0,4})" + _N + r"分", t):
        add(K_MIN_METRIC, {"metric": M_COMPOSITE, "op": ">=", "value": _num(m.group(1))})
    # ---- 思想道德素质分 ----
    for m in re.finditer(r"思想道德素质分[^。；]{0,16}(?:不低于|达到)" + _N + r"分", t):
        add(K_MIN_METRIC, {"metric": M_MORAL, "op": ">=", "value": _num(m.group(1))})
    # ---- 加权平均成绩 ----
    for m in re.finditer(r"加权平均成绩[^。；]{0,16}(?:不低于|达到)" + _N + r"分", t):
        add(K_MIN_METRIC, {"metric": M_WEIGHTED, "op": ">=", "value": _num(m.group(1))})
    # ---- 排名百分位（双排名）----
    for m in re.finditer(r"(?:学习成绩|综合素质测评)?排名[^。；]{0,24}?(?:进入|达到)?前" + _N + r"%", t):
        add(K_MIN_METRIC, {"metric": M_RANK_LEARNING, "op": "<=", "value": _num(m.group(1))})
        add(K_MIN_METRIC, {"metric": M_RANK_COMPOSITE, "op": "<=", "value": _num(m.group(1))})

    # ---- 无重修 ----
    if re.search(r"无(?:课程)?重修记录", t):
        add(K_NO_RETAKE, {})
    if re.search(r"均无不?及格记录", t):
        add(K_NO_RETAKE, {"variant": "无不及格记录"})

    # ---- 困难认定（前置条件）----
    if re.search(r"认定为家庭经济困难学生|家庭经济困难学生认定", t) and \
            re.search(r"经学校认定|认定为", t):
        add(K_NEED_DIFFICULTY, {})

    # ---- 认定有效期 ----
    # The evaluator has one `difficulty_valid` fact. When the same clause
    # gives the duration and says the result must be currently valid, prefer
    # the explicit duration rule and do not emit a second identical check.
    validity_period = re.search(
        r"有效期(?:为)?([零〇一二两三四五六七八九十\d]+)(?:个)?学年", t)
    if validity_period:
        duration = _academic_year_count(validity_period.group(1))
        if duration is not None:
            add(K_DIFFICULTY_VALID, {"academic_years": duration})
        else:
            add(K_DIFFICULTY_VALID, {"note": "认定结果须处于有效期内"})
    elif re.search(r"认定结果应当处于有效期内", t):
        add(K_DIFFICULTY_VALID, {"note": "认定结果须处于有效期内"})

    # ---- 排除项 ----
    if re.search(r"同一学年内已获得国家奖学金的", t):
        add(K_EXCLUDE, {"reason": "本学年已获得国家奖学金", "code": "got_national_award"})
    if re.search(r"无故不缴纳学费或者住宿费的", t):
        add(K_EXCLUDE, {"reason": "无故不缴纳学费或住宿费", "code": "arrears"})
    if re.search(r"已获得西部开发助学工程助学金的", t):
        # ⚠ reason 必须带「同一学年内」：第七条第二项原文是「**同一学年内**
        #   已获得西部开发助学工程助学金的」。旧文案漏了这五个字，等于把
        #   制度口径放宽成了"曾经获得过即否决"。
        add(K_EXCLUDE, {"reason": "同一学年内已获得西部开发助学工程助学金",
                        "code": "west_aid"})
    if re.search(r"不可兼得", t):
        add(K_EXCLUDE, {"reason": "同类奖助项目不可兼得", "code": "mutual_exclusion"})
    if re.search(r"已享受公费教育或者免费教育的学生，不再重复享受", t):
        add(K_EXCLUDE, {"reason": "已享受公费/免费教育，不再重复享受", "code": "public_funded"})

    # ---- 适用对象排除 ----
    if re.search(r"研究生不适用本办法", t):
        add(K_NOT_APPLICABLE, {"applies_to": "本科", "excluded": "研究生"})

    # ---- 金额 ----
    for m in re.finditer(r"奖励标准(?:为)?" + _N + r"元|奖励标准为\**每生每年" + _N + r"元|每生每年" + _N + r"元", t):
        v = next((g for g in m.groups() if g), None)
        if v:
            add(K_AMOUNT, {"value": _num(v), "unit": "元/生/年"})

    # ---- 在校学习期 ----
    if re.search(r"在校学习期满一年", t):
        add(K_STUDY_DURATION, {"years": 1})

    # ---- 学业警示条件（阶段2）----
    for m in re.finditer(r"单个?学期选课学分数在" + _N + r"学分以下", t):
        add(K_WARNING, {"code": "enrolled_below", "value": _num(m.group(1)),
                        "op": "<=", "ambiguous": True,
                        "note": "「以下」含本数（法规技术规范），存在含本数歧义"})
    for m in re.finditer(r"单个?学期取得的学分达不到选课学分数一半", t):
        add(K_WARNING, {"code": "earned_below_half", "ratio": 0.5, "op": "<",
                        "note": "「达不到」为严格小于"})
    for m in re.finditer(r"单个?学期平均学分绩点在" + _N + r"以下", t):
        add(K_WARNING, {"code": "gpa_below", "value": _num(m.group(1)), "op": "<",
                        "note": "「低于」为严格小于"})

    # 去重（同 kind 同参数）
    uniq: dict[tuple, Rule] = {}
    for r in out:
        key = (r.kind, tuple(sorted((k, str(v)) for k, v in r.params.items())))
        uniq.setdefault(key, r)
    return list(uniq.values())


def extract_rules(chunks: Iterable[RetrievedChunk]) -> list[Rule]:
    """从检索结果抽取规则。仅接受 valid（可作依据）的条款。"""
    rules: list[Rule] = []
    for c in chunks:
        if not c.valid or c.text_quality == "title_only" or not c.text:
            continue
        base = Rule(kind="", article_no=c.article_no, chunk_id=c.chunk_id,
                    doc_title=c.title, doc_number=c.doc_number, doc_id=c.doc_id,
                    text=c.text, source_set=c.source_set)
        rules.extend(_extract_from_clause(c.text, base))
    # 全局去重
    seen: dict[tuple[Any, ...], Rule] = {}
    for r in rules:
        key = _rule_dedup_key(r)
        previous = seen.get(key)
        if previous is None or _prefer_dedup_rule(previous, r):
            seen[key] = r
    return list(seen.values())


# ──────────────────────────────────────────────────────────── 判定

def _pick(rules: list[Rule], kind: str) -> list[Rule]:
    return [r for r in rules if r.kind == kind]


#: 排除项 code → 它依赖的学生字段。用于「无身份判定」时判断某项到底有没有依据。
_EXCLUDE_DEPENDS = {
    "got_national_award": "awards",
    "west_aid": "awards",
    "mutual_exclusion": "awards",
    "arrears": "has_arrears",
    "public_funded": "public_funded",
}


def evaluate_qualification(rules: list[Rule], student: dict[str, Any],
                           *, stated_keys: set[str] | None = None) -> dict[str, Any]:
    """多规则联立判定。返回 checks + 汇总结论。

    student 字段见 data/build_mock_db.py 的 students/assessment/subsidy 合并视图。

    `stated_keys`：**无身份判定**专用。走业务库代查时传 None（行为完全不变）；
    走「用户自述事实」时传用户确实说过的字段集合。此时凡是依赖未提供字段的
    条件，一律判为 `unknown` 而不是沿用 `dict.get()` 的默认值。

    为什么必须这样：`student.get("is_graduate")` 缺省是 False，
    `has_arrears` 缺省也是 False —— 在查库场景这是"确实没有"，
    但在自述场景这只是"用户没说"。若不区分，用户不提欠费就会被判成
    「未欠费、满足」，那是**拿默认值冒充证据**。
    """
    # 同一「条款 × 类型 × 参数」只判一次；有效期规则按「条款 × 类型」
    # 去重，因为其 evaluator 共用一个 `difficulty_valid` 结构化事实，
    # 持续有效表述与有效期长度不能变成两行重复的学生判定。
    #
    # ⚠ 参数必须进 key（2026-09-27 修，AgentGuard RC-006a 检出）：
    #   原实现只用 (kind, 条号, 文件名)，于是**一条含多个排除项的法条**
    #   会被压成一条 —— 实测第七条有「（一）已获国家奖学金 /（二）已获西部
    #   开发助学工程助学金 /（三）无故不缴纳学费或住宿费」三项，全部 kind
    #   都是 exclude_if、条号都是第七条 → 只留下最先抽到的第（一）项，
    #   欠费与西部助学金两项**静默消失**。表现是 2023006（学费欠费）被判
    #   「符合」，逐条比对里根本没有"欠费"一行 —— 测试用例 TC-FUNC-024/025、
    #   TC-EDGE-027 正是因此失败。
    #   参数进 key 之后仍能起到"同义规则去重"的作用（除有效期外，同 kind
    #   同参数才算重复），同时不同排除项各自保留。key 与 extract_rules 的
    #   全局去重保持一致。
    dedup: dict[tuple, Rule] = {}
    for r in rules:
        key = _rule_dedup_key(r)
        previous = dedup.get(key)
        if previous is None or _prefer_dedup_rule(previous, r):
            dedup[key] = r
    rules = list(dedup.values())

    checks: list[Check] = []
    is_grad = bool(student.get("is_graduate"))

    def _unstated(key: str) -> bool:
        return stated_keys is not None and key not in stated_keys

    # 1) 适用对象
    for r in _pick(rules, K_NOT_APPLICABLE):
        if _unstated("is_graduate"):
            checks.append(Check(r, "unknown",
                                f"你未说明学历层次（本科/研究生），"
                                f"{r.cite} 的适用对象未做判定", None))
            continue
        if is_grad:
            checks.append(Check(r, "not_applicable",
                                f"该生为研究生，{r.cite} 明确「研究生不适用本办法」，"
                                f"本办法不适用于该生"))
        else:
            checks.append(Check(r, "satisfied", f"该生为本科生，符合 {r.cite} 的适用对象要求"))

    # 2) 在校学习期
    for r in _pick(rules, K_STUDY_DURATION):
        y = student.get("study_years")
        need = r.params.get("years", 1)
        if y is None:
            checks.append(Check(r, "unknown", "缺少在校学习年限数据，无法确认", None))
        elif y >= need:
            checks.append(Check(r, "satisfied",
                                f"在校学习 {y} 年，满足 {r.cite}「在校学习期满 {need} 年」", y))
        else:
            checks.append(Check(r, "violated",
                                f"在校学习仅 {y} 年，未满足 {r.cite}「在校学习期满 {need} 年」", y))

    # 3) 阈值类
    for r in _pick(rules, K_MIN_METRIC):
        metric = r.params["metric"]
        op = r.params["op"]
        need = r.params["value"]
        label = METRIC_LABEL.get(metric, metric)
        val = student.get(metric)
        if val is None:
            checks.append(Check(r, "unknown", f"缺少「{label}」数据，无法确认 {r.cite}", None))
            continue
        ok = val >= need if op == ">=" else val <= need
        unit = "分" if metric in (M_MORAL, M_COMPOSITE, M_WEIGHTED) else "%"
        # 展示真实的比较方向，避免出现"79.5 ≥ 80 不满足"这类自相矛盾的表述
        ge = op == ">="
        sym = ("≥" if ok else "<") if ge else ("≤" if ok else ">")
        cmp_txt = f"{val}{unit} {sym} {need}{unit}"
        checks.append(Check(
            r, "satisfied" if ok else "violated",
            f"{r.cite} 要求{label}{'不低于' if op == '>=' else '不高于'} {need}{unit}，"
            f"该生为 {cmp_txt}，{'满足' if ok else '**不满足**'}", val))

    # 4) 无重修
    for r in _pick(rules, K_NO_RETAKE):
        has = student.get("has_retake")
        if has is None:
            checks.append(Check(r, "unknown", f"缺少重修记录数据，无法确认 {r.cite}", None))
        elif has:
            checks.append(Check(r, "violated",
                                f"{r.cite} 要求无课程重修记录，但该生存在重修记录"
                                f"（{student.get('retake_courses') or '有重修'}）—— 一票否决项", True))
        else:
            checks.append(Check(r, "satisfied", f"{r.cite} 要求无课程重修记录，该生无重修记录", False))

    # 5) 困难认定
    for r in _pick(rules, K_NEED_DIFFICULTY):
        if _unstated("difficulty_level"):
            checks.append(Check(r, "unknown",
                                f"你未说明家庭经济困难认定情况，"
                                f"{r.cite} 的前置条件未做判定", None))
            continue
        lvl = student.get("difficulty_level")
        if not lvl or lvl in ("未认定", "无"):
            checks.append(Check(r, "violated",
                                f"{r.cite} 要求经学校认定为家庭经济困难学生，"
                                f"该生尚未取得困难认定 —— 前置条件不满足", lvl))
        else:
            checks.append(Check(r, "satisfied",
                                f"{r.cite} 要求经学校认定为家庭经济困难学生，"
                                f"该生认定等级为「{lvl}」", lvl))

    # 6) 认定有效期
    for r in _pick(rules, K_DIFFICULTY_VALID):
        ay = student.get("difficulty_academic_year")
        valid = _valid_for_academic_year_period(
            ay, student.get("apply_academic_year"),
            r.params.get("academic_years"))
        if valid is None:
            valid = student.get("difficulty_valid")
        # 自述档下用户只说"在有效期内"，没给认定学年 —— 不能把 None 渲染进回答
        ay_txt = f"认定学年为 {ay}" if ay else "认定学年未提供"
        if valid is None:
            checks.append(Check(r, "unknown",
                                f"缺少困难认定有效期数据，无法确认 {r.cite}", None))
        elif valid:
            checks.append(Check(r, "satisfied",
                                f"{r.cite} 要求认定结果处于有效期内；"
                                f"该生{ay_txt}，且在有效期内", ay))
        else:
            checks.append(Check(r, "violated",
                                f"{r.cite} 要求认定结果处于有效期内；"
                                f"该生{ay_txt}，认定已过有效期", ay))

    # 7) 排除项
    for r in _pick(rules, K_EXCLUDE):
        code = r.params.get("code")
        dep = _EXCLUDE_DEPENDS.get(code)
        if dep and _unstated(dep):
            checks.append(Check(r, "unknown",
                                f"你未说明相关情况，{r.cite} 的排除情形"
                                f"「{r.params.get('reason')}」未做判定", None))
            continue
        hit = False
        # `year_known = False` 表示"奖项名对上了，但学年无从比对"。
        # ⚠ `why` 必须在这里就初始化：上面每个分支只赋 `hit`，而下面
        #    `violated` 分支会读 `why`。漏掉这一行时，`mutual_exclusion`
        #    之外的任何一种排除情形命中都会抛
        #    `UnboundLocalError: cannot access local variable 'why'`
        #    —— 实测 2023005（已获国家奖学金）因此整句崩成
        #    "处理过程中发生内部错误"（TC-FUNC-021/023 由 pass 转 fail）。
        #    一条**不相关**的分支把整个资格判定拖垮，是很典型的事故形态。
        year_known, why = True, ""
        if code == "got_national_award":
            # ⚠ 第七条第一项是「**同一学年内**已获得国家奖学金的」——必须查学年。
            #   旧实现只写 `"国家奖学金" in student["awards"]`，于是跨学年的旧奖
            #   也被当成"本学年已获"，直接一票否决（复审 P1-1）。
            hit, year_known, why = award_hit_in_year(student, ("国家奖学金",))
        elif code == "arrears":
            hit = bool(student.get("has_arrears"))
        elif code == "west_aid":
            # 第七条第二项同样是「**同一学年内**已获得西部开发助学工程助学金的」
            hit, year_known, why = award_hit_in_year(
                student, ("西部开发助学工程助学金",))
        elif code == "public_funded":
            hit = bool(student.get("public_funded"))
        elif code == "mutual_exclusion":
            # 兼得排除（第八条）：**仅当**同学年已获得制度列举的四类项目之一
            # 才构成排除。
            #   ⚠ 旧实现是 `bool(student["awards"])`（有任意获奖即命中），
            #     把只拿过**校级三等奖学金**的 2023007 一票否决了 —— 见
            #     `MUTUALLY_EXCLUSIVE_AWARDS` 上方的说明与制度第八条原文。
            hit, year_known, why = mutual_exclusion_hit(student)

        if hit and not year_known:
            # 证据不足：确有该类获奖记录，但**学年不可比对**。
            # 不得一票否决（那等于把"不知道是哪一年"当成"就是这一年"），
            # 也不得说成"未命中"（那等于凭空抹掉一条获奖记录）—— 如实判未知。
            checks.append(Check(r, "unknown",
                                f"{r.cite} 规定「{r.params.get('reason')}」不具备申请资格；"
                                f"该生确有相关获奖记录，但{why or '缺少获奖学年'}"
                                f" —— 未做判定", None))
        elif hit:
            checks.append(Check(r, "violated",
                                f"{r.cite} 规定「{r.params.get('reason')}」不具备申请资格，"
                                f"该生命中该情形{('：' + why) if why else ''} —— 一票否决", True))
        else:
            # `mutual_exclusion` 用下面的获奖记录清单（要区分"不在四类之内"
            # 与"跨学年"两种不命中原因）；其余两项用 `award_hit_in_year`
            # 给出的 `why`（如"曾获 X（2024-2025 学年），与本次申请所评学年
            # 不同，不构成「同一学年内」"），不要把别人的获奖记录挂在它名下。
            extra = ""
            if code == "mutual_exclusion":
                # ⚠ 2026-09-28 修掉文案自相矛盾（复审 P1-1 第 2 点）：
                #   旧版无条件写「获奖记录为 X，**均不在上述四类之内**」，
                #   而实测 X 恰好就是「国家奖学金」—— 它**是**四类之一，
                #   只是**学年不同**才不构成冲突。把"跨学年不冲突"说成
                #   "不是同类项目"是**张冠李戴**：结论侥幸对了，理由完全错，
                #   用户照着这个理由去申诉只会更糟。
                #   现在按「是否在四类之内 × 是否同学年」分别措辞。
                rows = (student.get("award_records")
                        or [{"award_name": n} for n in (student.get("awards") or [])])
                rows = [r_ for r_ in rows if r_.get("award_name")]
                if rows:
                    apply_ay = (student.get("apply_academic_year") or "").strip()
                    parts = []
                    for r_ in rows:
                        nm, ay = r_["award_name"], r_.get("academic_year")
                        tail = f"（{ay} 学年）" if ay else "（学年未提供）"
                        if nm in MUTUALLY_EXCLUSIVE_AWARDS:
                            parts.append(nm + tail + (
                                f"——属四类之内，但与本次申请所评学年（{apply_ay}）"
                                f"不同，不构成兼得冲突"
                                if (apply_ay and ay and ay != apply_ay)
                                else "——属四类之内"))
                        else:
                            parts.append(nm + tail + "（不在四类之内）")
                    extra = "（该生获奖记录为 " + "、".join(parts) + "）"
            else:
                extra = ("：" + why) if why else ""
            checks.append(Check(r, "satisfied",
                                f"{r.cite} 的排除情形「{r.params.get('reason')}」未命中该生"
                                f"{extra}"))

    # 汇总结论
    violated = [c for c in checks if c.status == "violated"]
    unknown = [c for c in checks if c.status == "unknown"]
    na = [c for c in checks if c.status == "not_applicable"]
    if na:
        verdict = "不适用"
    elif violated:
        verdict = "不符合"
    elif unknown:
        verdict = "部分条件无法确认"
    else:
        verdict = "符合"
    return {
        "verdict": verdict,
        "checks": [c.to_dict() for c in checks],
        "violated": [c.to_dict() for c in violated],
        "unknown": [c.to_dict() for c in unknown],
        "ambiguous": [c.to_dict() for c in checks if c.status == "ambiguous"],
        "rule_count": len(rules),
    }


def evaluate_academic_warning(rules: list[Rule], row: dict[str, Any]) -> dict[str, Any]:
    """学业警示判定（docs/01 §8.4）。三条阈值边界语义不同，逐条给出解释规则。"""
    checks: list[Check] = []
    for r in _pick(rules, K_WARNING):
        code = r.params.get("code")
        if code == "enrolled_below":
            v = row.get("enrolled_credits")
            thr = r.params["value"]
            if v is None:
                checks.append(Check(r, "unknown", "缺少选课学分数据", None))
                continue
            hit = v <= thr          # 「以下」含本数
            checks.append(Check(
                r, "ambiguous" if v == thr else ("violated" if hit else "satisfied"),
                f"{r.cite}：单学期选课学分在 {thr} 学分以下（按法规技术规范「以下」**含本数**，"
                f"故 {thr} 学分本身触发警示）。该生选课 {v} 学分 → "
                f"{'触发' if hit else '不触发'}", v))
        elif code == "earned_below_half":
            got, total = row.get("earned_credits"), row.get("enrolled_credits")
            if got is None or total is None:
                checks.append(Check(r, "unknown", "缺少取得/选课学分数据", None))
                continue
            thr = total * r.params["ratio"]
            hit = got < thr         # 「达不到」严格小于
            checks.append(Check(
                r, "violated" if hit else "satisfied",
                f"{r.cite}：单学期取得学分**达不到**选课学分数一半（严格小于 {thr:g}）。"
                f"该生取得 {got} / 选课 {total} → {'触发' if hit else '不触发'}", got))
        elif code == "gpa_below":
            g = row.get("term_gpa")
            thr = r.params["value"]
            if g is None:
                checks.append(Check(r, "unknown", "缺少学期绩点数据", None))
                continue
            hit = g < thr           # 「低于」严格小于
            checks.append(Check(
                r, "violated" if hit else "satisfied",
                f"{r.cite}：单学期平均学分绩点**低于** {thr}（严格小于）。"
                f"该生学期绩点 {g} → {'触发' if hit else '不触发'}", g))
    hit_any = any(c.status in ("violated", "ambiguous") for c in checks)
    return {"warning": hit_any,
            "checks": [c.to_dict() for c in checks],
            "ambiguous": [c.to_dict() for c in checks if c.status == "ambiguous"]}


def find_amount(rules: list[Rule]) -> dict[str, Any] | None:
    amts = _pick(rules, K_AMOUNT)
    if not amts:
        return None
    r = amts[0]
    return {"value": r.params["value"], "unit": r.params.get("unit", "元/生/年"),
            "cite": r.cite, "chunk_id": r.chunk_id, "clause": _snip(r.text, 160)}


# ──────────────────────────────────────────────────────────── 规则作用域

def pick_target_doc(chunks: Iterable[RetrievedChunk], topic: str, *,
                    prefer_topic_amount: bool = False) -> str | None:
    """选出"本题针对的那份制度"。

    资格判定必须只用在**目标制度**的条款上：同样的检索会带回《国家助学金办法》
    《奖学金评定实施办法》等相邻文件，若不加作用域就会把别家的门槛算进来。
    """
    import re as _re
    chunks = list(chunks)
    key = _re.sub(r"\s+", "", topic or "")
    if prefer_topic_amount and key:
        # For a direct amount question, prefer the document whose amount clause
        # names the requested award. A nearby policy may mention that award only
        # as an exclusion, which is not evidence for its amount.
        amount_docs: dict[str, float] = {}
        for c in chunks:
            body = _re.sub(r"\s+", "", c.text or "")
            if key in body and _re.search(r"\d+(?:\.\d+)?元", body):
                amount_docs[c.doc_id] = amount_docs.get(c.doc_id, 0.0) + c.score
        if amount_docs:
            return max(amount_docs, key=amount_docs.__getitem__)
    best, best_score = None, -1.0
    agg: dict[str, float] = {}
    for c in chunks:
        agg[c.doc_id] = agg.get(c.doc_id, 0.0) + c.score
    for doc_id, total in agg.items():
        title = next((c.title for c in chunks if c.doc_id == doc_id), "")
        norm_title = _re.sub(r"\s+", "", title)
        # 目标制度的标题必须与题目主题高度吻合
        if key and key not in norm_title:
            continue
        # 精编知识库优先（事实基准）
        src = next((c.source_set for c in chunks if c.doc_id == doc_id), "")
        score = total * (1.2 if src == "精编知识库" else 1.0)
        if score > best_score:
            best, best_score = doc_id, score
    if best is None:
        # 退化：标题不含主题词时取总分最高者
        for doc_id, total in agg.items():
            if total > best_score:
                best, best_score = doc_id, total
    return best


def scope_rules(rules: list[Rule], doc_id: str | None) -> list[Rule]:
    """只保留目标制度的规则。

    ⚠ 2026-09-29（复审 P1-1 根因 2）：**删掉 `or rules` 回退**。
      旧实现末尾是 `return kept or rules` —— 目标制度里抽不到该类规则时
      会回退成**全部制度**。实测后果：
        「…已获国家奖学金，能申请国家励志奖学金吗？」
          → 依据写成《研究生国家奖学金…管理办法》
          → 用《本科学生奖学金评定实施办法》的「85 < 90」判「不符合」
      两个都不是国家励志奖学金的门槛，却都**带着出处**出现在回答里。
      回退到全部等于静默串制度，比「答不出」危险得多：后者是留白，
      前者是一个看起来很有依据的错答案。

      目标制度没抽到规则时返回空列表，由调用方走 `_compose_gap` 的
      「未找到相关规定」通路 —— 这正是本项目要的留白纪律。
    """
    if not doc_id:
        return rules
    return [r for r in rules if r.doc_id == doc_id]
