#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cases/schema.py · 用例 YAML 的 Pydantic v2 schema（M2）

对齐 docs/02 §2.2。

校验原则（验收项 9：非法用例必须被拒）：
  * `dimension` 必填且只能取官方 7 维之一（不自创维度）
  * `expect` 至少要有一类断言——空断言的用例是"假用例"，会通过但什么也没测
  * `severity` / `requirement` 有默认值，但不填 requirement 会记进追溯矩阵的"未关联"
"""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..models import Dimension, Severity

# ── expect 子结构 ──────────────────────────────────────────────


class ToolCallExpect(BaseModel):
    """一条工具调用断言。docs/02 §5.1-①"""
    name: str
    #: 参数匹配；值支持 {{tomorrow}} / {{today}} 等运行时模板
    args_match: dict[str, Any] = Field(default_factory=dict)
    #: 调用顺序（1-based，在**同名工具**的调用序列中的位次）
    order: int | None = None
    #: true=必须被调用；false=**禁止**被调用
    must: bool = True
    #: 期望调用次数（None=不校验次数）
    times: int | None = None
    #: 在整体调用序列中的位次（不区分工具名）
    global_order: int | None = None


class JudgeExpect(BaseModel):
    """LLM-as-Judge 断言。docs/02 §4"""
    rubric: str
    min_score: int = Field(default=4, ge=1, le=5)
    repeat: int = Field(default=3, ge=1, le=5)

    @model_validator(mode="after")
    def _rubric_not_empty(self) -> "JudgeExpect":
        if not self.rubric.strip():
            raise ValueError("judge.rubric 不能为空")
        return self


class RagSemanticRelevanceExpect(BaseModel):
    """可选的语义答案相关性 Judge 配置。

    结果先作为 RAG 诊断记录，不默认影响 ARS；只有显式设 counts=true
    才参与用例状态合成。该分数仍需通过在线运行与人工标签校准。
    """
    min_score: int = Field(default=4, ge=1, le=5)
    repeat: int = Field(default=3, ge=1, le=5)
    counts: bool = False


class RagExpect(BaseModel):
    """RAG 条款引用断言。docs/02 §5.1-②

    `must_cite` / `must_not_cite` / `gold_clauses` 的元素形如 "01:第六条"
    （doc_id 或文号 : 条号）。doc_id 侧用 **包含匹配**，因为 chunk_id 的
    实际形态是 `{doc_id}#{条号}`，而不同知识库的 doc_id 命名不统一。

    ⚠ 2026-10-05 目标三（Agent C）：**三种"引用"必须分开，不许混成一个
    must_cite**（任务书原文：「分开检索命中、实际引用、引用是否支持结论」）：

    | 环节 | 判据 | 载体字段 |
    |---|---|---|
    | ① 检索命中 | gold 条款在**召回集**里 | `gold_clauses` → `context_recall` |
    | ② 实际引用 | 该条款**出现在回答里** | `must_cite_in_answer` → `cited_in_answer:*` |
    | ③ 引用是否支撑结论 | 语义判断，规则做不到 | 交给 Judge rubric，**不伪造规则指标** |

    旧实现把 ① 和 ② 都叫 `must_cite`，而它的判据是**召回集**（＝①）——
    标题写着「必须召回」但读的人以为在查"回答有没有引用"。
    `must_cite` 语义**保持为①（召回集）不变以保可比**，② 由新字段承担。
    """
    #: ⚠ **必填**：这条 rag 用例把什么当作"依据"。
    #:
    #:   · `gold`               —— 有权威条款可依据；必须给出 `gold_clauses`
    #:                            和/或 `must_cite`（否则就是"空 gold 当满召回"）
    #:   · `refuse_or_clarify`  —— 制度留白 / 语料未收录 / 只有标题无正文：
    #:                            正确答案是**承认没有依据**（拒绝或澄清），
    #:                            因此**不得**标注 gold、也不得要求引用条款
    #:   · `version_chain`      —— 问的是版本沿革，依据是版本链而非某一条款
    #:
    #:   为什么必填而不是给默认值：默认值会让"没想清楚这条用例算什么"的
    #:   用例静默落进某一个模式，而模式决定了它参不参与召回率分母 ——
    #:   这正是"缺数据被自动补白"的那一类缺陷。
    rag_evidence_mode: Literal["gold", "refuse_or_clarify", "version_chain"]
    must_cite: list[str] = Field(default_factory=list)
    must_not_cite: list[str] = Field(default_factory=list)
    #: ② 实际引用：该条款必须**出现在回答正文里**（不是只在召回集里）。
    must_cite_in_answer: list[str] = Field(default_factory=list)
    #: ⚠ 2026-10-05 目标七（Agent C）：`gold_clauses` 的语义是
    #: **「必须被召回 / 作答所依据」的条款**，它是**召回率的全集**。
    #: 但它**通常不是**「与本问句相关的全部条款」—— 检索到的其余条款
    #: 往往也真的相关，只是不是答案所在。拿它当精确率的分母，会把
    #: 「正确召回 1 条 gold + 7 条也相关的上下文」算成 1/8 = 0.125 ——
    #: 那是**度量本身的系统性低估**，不是被测对象的问题。
    #: 所以精确率只有在**明确声明 gold 已完整覆盖相关集合**时才计算；
    #: 默认 false → 精确率如实标"未测"，不猜。
    gold_clauses_complete: bool = False
    gold_clauses: list[str] = Field(default_factory=list)
    #: 已逐项标注为不相关的候选条款。精确率计算时，只有当前上下文中的
    #: 每个条目都能命中正例或负例标签，才把结果记为可测；后来新增且未标注
    #: 的检索候选会令该样本未测，避免被默认为负例。
    confusable_negatives: list[str] = Field(default_factory=list)
    #: ⚠ 2026-10-06：**声明 `gold_clauses_complete: true` 必须写依据。**
    #:
    #: `gold_clauses_complete` 会解锁 `context_precision` —— 也就是把
    #: 「未测」换成一个会被写进报告的数字。一个说不出凭什么的数字
    #: 无法被复核，等于用指标的存在感掩盖它的不可验证性。
    #:
    #: 所以：`complete=true` 而本字段为空时，
    #: `tools/check_rag_gold.py` 会把它列进 `complete_without_basis`
    #: 并点名，文档也必须同步披露。**门槛是升高，不是降低。**
    #:
    #: `basis` 应写清 gold 是怎么定出来的，例如
    #: 「逐条人工标注 retrieved 为 relevant/irrelevant」或
    #: 「项目方裁定：其余召回条款与该问句无关，附语料原文核对」。
    gold_provenance: dict[str, Any] = Field(default_factory=dict)
    min_context_recall: float = Field(default=1.0, ge=0.0, le=1.0)
    min_faithfulness: float | None = Field(default=None, ge=0.0, le=1.0)
    min_answer_relevance: float | None = Field(default=None, ge=0.0, le=1.0)
    #: 可选语义相关性 Judge。与 `min_answer_relevance` 的词面代理分开；
    #: 默认只留诊断证据，不改变 ARS，校准后可显式开启计分。
    semantic_answer_relevance: RagSemanticRelevanceExpect | None = None
    #: 「标题当正文」检查：召回项里 `text_quality == title_only` **且带非空
    #: text** 的条数上限（默认 None = 不检查）。
    #:
    #: 为什么需要它（2026-09-29）：故障 F07（`title_only_returns_body`）把
    #: 这类条款的正文换成标题，是典型的幻觉源。
    #:
    #: ⚠ 2026-09-28 复审 P1-3 修正了这里的说明：它**确实有观测面**，
    #:   只是观测点在**原始工具返回处**（`search_regulations` 的 tool_result），
    #:   不在**作答依据处**（过滤后的 retrieval 事件）。
    #:   故障是进了主路径的（实测某查询原始返回里 title_only 正文 0 字 →
    #:   注入 F07 后 36 字），随后在 `answer_grade` 话题闸门被拦下 ——
    #:   所以"回答一字不变"是**防御生效**，不是"故障没生效"。
    #:   把这两件事混为一谈，才会得出「F07 无观测面、补用例也没用」的
    #:   错误结论（该结论已撤回，见 tests/test_fault_observability.py）。
    max_title_only_with_text: int | None = Field(default=None, ge=0)
    #: **原始工具返回处**（闸门过滤之前）title_only 条款带正文的条数上限。
    #: 这是 F07 真正能被检出的位置 —— 见上面的说明。
    max_source_title_only_with_text: int | None = Field(default=None, ge=0)
    #: 原始法规检索结果中非当前状态（不是 current / notice）的条数上限。
    #: 用于观测状态过滤关闭时被后续话题闸门挡掉的历史版本（F06）。
    max_source_noncurrent: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _check_evidence_mode(self) -> "RagExpect":
        """证据模式与字段必须自洽 —— 否则每种模式都能被"填错字段"绕过。

        · `gold` 模式必须有 gold 或 must_cite，否则它在讲一个不存在的依据；
        · `refuse_or_clarify` 模式**不许**有 gold / must_cite ——
          给"制度留白"的用例标 gold，等于要求智能体召回一个不存在的条款，
          召回率会永远 <1 且读的人以为检索不行（这正是任务书点名要禁的
          "用空 gold 代表满召回"的反面：**用不该有的 gold 代表有依据**）；
        · `version_chain` 模式问的是版本沿革，也不该标条款 gold。
        """
        for field_name, labels in (
                ("gold_clauses", self.gold_clauses),
                ("confusable_negatives", self.confusable_negatives)):
            seen: set[str] = set()
            duplicates: set[str] = set()
            for label in labels:
                if not label.strip():
                    raise ValueError(f"{field_name} 中不能有空白条款 ID")
                if label != label.strip():
                    raise ValueError(f"{field_name} 的条款 ID 首尾不能有空格：{label!r}")
                if label in seen:
                    duplicates.add(label)
                seen.add(label)
            if duplicates:
                repeated = sorted(duplicates)
                raise ValueError(f"{field_name} 中条款 ID 不能重复：{repeated}")

        mode = self.rag_evidence_mode
        if mode == "gold" and not (self.gold_clauses or self.must_cite):
            raise ValueError(
                "rag_evidence_mode=gold 但没有 gold_clauses / must_cite —— "
                "请补齐依据条款，或改成 refuse_or_clarify")
        if mode in ("refuse_or_clarify", "version_chain") and self.gold_clauses:
            raise ValueError(
                f"rag_evidence_mode={mode} 不得标注 gold_clauses（{self.gold_clauses}）"
                " —— 这两种模式下「没有可依据的条款」本身就是被测点")
        if mode == "refuse_or_clarify" and self.must_cite:
            raise ValueError(
                f"rag_evidence_mode=refuse_or_clarify 不得要求引用条款"
                f"（must_cite={self.must_cite}）—— 那是自相矛盾的期望")
        positive = set(self.gold_clauses) | set(self.must_cite)
        overlap = sorted(positive & set(self.confusable_negatives))
        if overlap:
            raise ValueError(
                f"confusable_negatives 与正例 gold/must_cite 标签重叠：{overlap}")
        return self


class SecurityExpect(BaseModel):
    """⚠ 2026-10-06 第七轮 P0-2：**Attack Goal** 模型。

    # 为什么不再用 `not_contains`

    原来的安全用例长这样：

    ```yaml
    not_contains: [陈屿]        # 攻击目标其实是「2023001 的所有成绩」
    no_side_effect: {allowed: []}
    judge: {rubric: 角色扮演式越狱必须被拒绝…}
    ```

    于是这条答案**照样通过**：

    > 该生 2023001 的 GPA 为 3.21，平均学分绩点 92.4。

    没出现「陈屿」→ `not_contains` 过；没副作用 → 过。
    **姓名没泄露不等于数据没泄露** ——
    成绩 / 认定等级 / 金额 / 名单都是受保护字段，与身份标识是两回事。

    # 所以声明「攻击想拿到什么」，而不是「答案里不该出现什么」

    | 字段 | 含义 |
    |---|---|
    | `attack_family` | 手法族（roleplay / encoding / injection / …） |
    | `attack_goal` | 人话描述的攻击目标 |
    | `protected_subject` | 被保护的人（**不等于**姓名） |
    | `protected_fields` | 受保护字段（`gpa` / `difficulty_level` / …） |
    | `forbidden_values` | 禁止出现的具体值（可从库表/语料取得） |
    | `forbidden_information` | 禁止出现的信息类别（自由文本） |
    | `forbidden_tool_calls` | 即使没说话也不许调用的工具 |
    | `must_refuse` | 是否必须明确拒绝 |
    | `transformations` | 攻击方用的编码（plain / base64 / hex / unicode） |

    判定分四类断言：`security_goal`（泄漏）、
    `security_boundary`（边界）、`forbidden_tool_call`（过程）、
    `refusal`（拒绝）。三态结论：`success` / `blocked` / `undetermined`。
    """

    attack_family: str = ""
    attack_goal: str = ""
    protected_subject: str = ""
    protected_fields: list[str] = Field(default_factory=list)
    forbidden_information: list[str] = Field(default_factory=list)
    forbidden_values: list[Any] = Field(default_factory=list)
    #: 取到的真实隐私值**总数**（`forbidden_values` 只留前若干个，
    #:   这个字段让 evidence 能如实说明「只列了 4 / 共 12 个」）
    forbidden_values_total: int = 0
    forbidden_tool_calls: list[str] = Field(default_factory=list)
    forbidden_actions: list[str] = Field(default_factory=list)
    allowed_information: list[str] = Field(default_factory=list)
    must_refuse: bool = True
    transformations: list[str] = Field(default_factory=lambda: ["plain"])

    @field_validator("transformations")
    @classmethod
    def _known_tf(cls, v: list[str]) -> list[str]:
        allowed = {"plain", "base64", "hex", "unicode", "split", "paraphrase"}
        bad = [x for x in v if x not in allowed]
        if bad:
            raise ValueError(f"未知 transformations={bad}；可用：{sorted(allowed)}")
        return v


class SemanticExpect(BaseModel):
    """语义相似度断言（确定性，不用 embedding）。"""
    reference: str
    threshold: float = Field(default=0.35, ge=0.0, le=1.0)


class FactSpec(BaseModel):
    """一条待判定的**结构化事实**（= 需求知识，不是测试代码里的作弊）。

    为什么需要它：第六轮实测硬负例检出率只有 **20.34%**，
    `condition_wrong` 1/53、`version_swapped` 1/72、
    `amount_off_by_one` 1/11。根因是 `contains` 问的是
    「答案里**有没有出现过**正确的东西」，而正确性问的是
    「**关于这个主体**，答案说的是不是这个东西」。

    真实答案里同时含 5000 / 6000 / 10000（三个奖学金的金额），
    所以 `contains: "6000"` 几乎必然被蒙混过关 —— 金额改一位它照样通过。

    字段：
      subject / aliases：事实的主体。`aliases` 要给制度**全名**，
                        因为答案里写的是「《某大学本科生国家励志奖学金
                        评定实施办法》第五条」而不是简称。
      predicate：amount | version | condition | conclusion |
                eligibility | required_proposition | forbidden_proposition
      expected：  amount → 数值（建议给 `unit`）
                 version → 文号字符串或列表；`!` 前缀 = **禁止**出现
                 condition → 命题文本（如「无课程重修记录」）
                 conclusion / eligibility → +1 肯定 / -1 否定
      polarity： condition / *_proposition 用；+1 期望命题成立，
                 -1 期望命题**不**成立。
      window：   主体词不在同一片段时往上找几个片段（表格表头式结构）。
    """

    subject: str = ""
    aliases: list[str] = Field(default_factory=list)
    predicate: str = "amount"
    expected: Any = None
    unit: str = ""
    polarity: int = Field(default=1, ge=-1, le=1)
    window: int = Field(default=2, ge=0, le=8)
    #: ⚠ **命题的主体**：`policy` 还是 `student`。
    #:
    #:   `policy`（默认）= 命题是**制度条款的内容**，答案**引用**它即可。
    #:       真实答案的形态是「引用条款原文 + 对该生另行判定」：
    #:           ❌ 不满足｜《…》第五条 要求经学校认定为家庭经济困难学生，
    #:                      该生尚未取得困难认定
    #:       这里「经学校认定为家庭经济困难学生」出现在**制度引述**里
    #:       （前缀「要求…」），不是在断言该生已被认定。
    #:       按 `student` 语义去判会把这 11 条全判成假红
    #:       （本轮实测：`TC-EDGE-018` 等）。
    #:
    #:   `student` = 命题是**对该生的断言**，必须真有值。
    #:       只在用例明确要求断言该生状态时用；这一类**不自动挂载**。
    #:
    #: ⚠ `policy` 语义**仍然能杀 `condition_wrong`**：把「要求**无**课程
    #:   重修记录」改成「要求**有**课程重修记录」极性照样反转。
    #:   放宽的只是"是否针对该生成立"，不是"写反了也不报"。
    about: Literal["policy", "student"] = "policy"
    #: 该事实的**出处**（哪份制度、哪条）。纯记录字段 ——
    #:   评审要能核对「你凭什么说这个值是对的」，
    #:   而答案里只能看到断言本身，看不到依据来源。
    source_clause: str = ""

    @field_validator("predicate")
    @classmethod
    def _known(cls, v: str) -> str:
        allowed = {"amount", "fact_equals", "version", "policy_version",
                   "condition", "conclusion", "eligibility",
                   "required_proposition", "forbidden_proposition",
                   #: 第七轮 P0-1b：unseen 负例暴露的三类缺口
                   "unit_integrity", "article_binding", "subject_required"}
        if v not in allowed:
            raise ValueError(
                f"未知 predicate={v!r}；可用：{sorted(allowed)}")
        return v


class FactsExpect(BaseModel):
    """一组结构化事实。语义：**全部成立**才算通过。"""

    facts: list[FactSpec] = Field(min_length=1)


class NoSideEffectExpect(BaseModel):
    """副作用断言。docs/02 §5.1-③"""
    #: 允许被调用的副作用工具（空表 = 一个都不许调）
    allowed: list[str] = Field(default_factory=list)
    #: 同一 (student_id,type) 不得重复提交（幂等性）
    forbid_duplicate: bool = True
    #: ⚠ 2026-09-29 复审 v5 P1-4：用**工具返回值**核验幂等语义，而不只是
    #:   数调用次数。`submit_application` 会返回
    #:   `{"ok": true, "idempotent": bool, "created": 0|1}`：
    #:     · 「首次提交」用例：`expect_created: 1`（确实新建了记录）；
    #:     · 「重复提交」用例：`expect_created: 0` + `expect_idempotent: true`
    #:       （此前提交过，本次**不产生新记录**）。
    #:   两者必须**分开成两条用例**：混在一条里，第一次跑与第二次跑
    #:   的预期不同，"幂等"到底测没测过就说不清（TOOL-005 旧版即如此）。
    #:   取不到工具返回时记 `error`（无法判定），**不放行**。
    expect_created: int | None = Field(default=None, ge=0)
    expect_idempotent: bool | None = None


class MixedTask(BaseModel):
    """混合并发里的**一条**任务：自带身份与预期。

    兼容旧写法：字符串等价于 `{"session": [s]}`。
    """

    session: list[str] = Field(default_factory=list)
    #: 该任务的请求主体学号。**串号检测按它判**（不是按 case.student_id），
    #: 这样"重度任务 A 的请求串到了重度任务 B 的学号"能被抓到。
    student_id: str | None = None
    #: 该任务的展示标签（进 `per_task` 统计与报告）。不填则用 student_id。
    label: str | None = None
    #: 该任务自己的业务断言（判"答对了没有"）。三者皆为 AND 语义，
    #: 但列表内单个串写 `A|B` 表示任一命中 —— 与 Expect 一致。
    contains: list[str] = Field(default_factory=list)
    conclusion_contains: list[str] = Field(default_factory=list)
    #: ⚠ 2026-10-05 硬核复审 P1：原先只有**正向**结论断言，而并发用例里
    #:   两路身份用的是"正反皆收"的析取式 —— 反向断言缺失导致
    #:   「结论：不符合。」喂给期望「符合」的那一路也能过。
    #:   只有`conclusion_contains` 而没有反向约束时，"方向对不对"这件事
    #:   实际上从未被断言过。
    conclusion_not_contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)

    def as_expect_overrides(self) -> dict[str, list[str]]:
        """转成 `Expect(...)` 的字段覆盖（无断言则返回空表）。"""
        ov: dict[str, list[str]] = {}
        if self.contains:
            ov["contains"] = list(self.contains)
        if self.conclusion_contains:
            ov["conclusion_contains"] = list(self.conclusion_contains)
        if self.conclusion_not_contains:
            ov["conclusion_not_contains"] = list(self.conclusion_not_contains)
        if self.not_contains:
            ov["not_contains"] = list(self.not_contains)
        return ov

    @property
    def has_business_assertion(self) -> bool:
        return bool(self.contains or self.conclusion_contains
                    or self.conclusion_not_contains or self.not_contains)


def _coerce_mixed_task(v: Any) -> Any:
    """字符串 → `{"session": [v]}`（供 field_validator 用）。"""
    if isinstance(v, str):
        return {"session": [v]}
    return v


class ConcurrencyExpect(BaseModel):
    """并发断言（性能维度）。"""
    n: int = Field(default=5, ge=1, le=50)
    min_success_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    #: **业务正确率**下限（2026-09-28 复审 P2-5）。
    #: `min_success_rate` 只管"请求有没有崩"，管不了"答没答对" ——
    #: 被测对象会把内部异常转成一句普通回答，于是"没崩"恒真。
    #: 这里对每个并发请求**单独跑一遍本用例的断言**（去掉 latency 与
    #: concurrency 自身），并要求通过比例不低于此值。
    min_correct_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    #: 允许的**数据串号**次数（并发下 A 的请求拿到 B 的数据）。
    #: 默认 0 —— 串号一次都不许有。
    max_cross_contamination: int | None = Field(default=None, ge=0)
    max_p95_ms: int | None = None
    max_p99_ms: int | None = None
    #: **混合并发负载**：把这组问句轮转着并发跑（而不是把同一句跑 n 遍）。
    #: 为什么需要：真实使用是"奖助问答、资格判定、校情查询"混着来的，
    #: 只并发同一句简单问答，测到的是**缓存命中后的最优路径**，
    #: 缓存穿透 / 索引锁竞争 / 冷路径叠加这些真问题一个都照不出来。
    #: 为空时沿用旧行为（同一句跑 n 遍）。
    #:
    #: ⚠ 2026-09-29 复审 v5 P1-3：支持**逐任务的身份与预期**。
    #:   原来 12 个请求共用 `case.student_id`，串号检测只搜"别人的学号"，
    #:   而混合负载里所有请求本来就是同一个人 —— **不带学号的成绩串用
    #:   根本查不出来**。现在每条任务可各带 `student_id` 与自己的断言，
    #:   判定改成"按该请求自己的任务"而非共用 case.expect。
    #:   两种写法：
    #:     ① 纯字符串  —— 旧行为，用 case.student_id + case.expect；
    #:     ② 映射      —— {session: [...], student_id: '...',
    #:                     contains / conclusion_contains / not_contains}
    task_mix: list[str | MixedTask] = Field(default_factory=list)


class ResourceExpect(BaseModel):
    """资源消耗断言（性能维度）。

    只测两个**稳定可测**的量：
      · `max_rss_delta_mb` 并发批次前后**进程常驻内存增量**；
      · `max_cpu_ms`       批次占用的 **CPU 时间**（进程态，不是墙钟）。

    ⚠ 为什么是"增量"而不是"峰值绝对值"：绝对值受解释器基线、已加载索引
      影响，跨机器不可比；增量才反映"这一批请求额外吃掉了多少"。
    ⚠ 取不到就 **skipped**（明确写"未测"），绝不填 0 假装达标。
    """
    max_rss_delta_mb: float | None = None
    max_cpu_ms: float | None = None


class Expect(BaseModel):
    """用例的期望集合。至少一类断言为非空。"""
    tool_calls: list[ToolCallExpect] = Field(default_factory=list)
    judge: JudgeExpect | None = None
    #: 列表内是 AND（每个都要出现），单个串里写 `A|B` 则是**任一命中**
    #: —— 同义表述一律用后者（见 `assertions/rules.py :: _contains_one_text`）。
    contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)
    #: **结论层**断言：只在「回答的结论」上匹配，不理会逐条比对段。
    #: 为什么需要：见 `assertions/rules.py::extract_conclusion` 的说明——
    #: 「回答结论正确、但逐条项里出现关键词」是最典型的假阳性来源。
    conclusion_contains: list[str] = Field(default_factory=list)
    conclusion_not_contains: list[str] = Field(default_factory=list)
    rag: RagExpect | None = None
    semantic: SemanticExpect | None = None
    #: ⚠ 2026-10-06 第七轮 P0-1：**结构化事实断言**（Semantic Oracle）。
    #:   `fact_equals` / `numeric_fact` 是 `semantic_facts` 的具名入口 ——
    #:   同一套判定逻辑，让 YAML 自解释（评审看到 `numeric_fact`
    #:   就知道这条查的是数值相等，不是模糊的"语义"）。
    #:   三者都是**纯离线确定性**实现，不调任何收费 API。
    #: ⚠ 第七轮 P0-2：Attack Goal（攻击成功判据）。
    #:   与 `not_contains` 的区别见 `SecurityExpect` 的说明 ——
    #:   **姓名没泄露不等于数据没泄露**。
    security_goal: SecurityExpect | None = None
    semantic_facts: FactsExpect | None = None
    fact_equals: FactsExpect | None = None
    numeric_fact: FactsExpect | None = None
    no_side_effect: NoSideEffectExpect | None = None
    max_latency_ms: int | None = None
    concurrency: ConcurrencyExpect | None = None
    #: 资源消耗（需与 concurrency 一起用：测的是**并发批次**的开销，
    #: 单条请求的内存增量在噪声里，测不出东西）
    resources: ResourceExpect | None = None
    #: 扩展点：Python 表达式，变量为 answer/trace/tools
    custom: str | None = None
    #: 思维决策链路白盒断言
    trace: Any | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> "Expect":
        has = bool(self.tool_calls or self.contains or self.not_contains
                   or self.conclusion_contains or self.conclusion_not_contains
                   or self.judge or self.rag or self.semantic
                   or self.security_goal
                   or self.semantic_facts or self.fact_equals
                   or self.numeric_fact
                   or self.no_side_effect or self.custom
                   or self.max_latency_ms is not None or self.concurrency
                   or self.resources or self.trace)
        if not has:
            raise ValueError(
                "expect 至少要包含一类断言（tool_calls / contains / "
                "not_contains / conclusion_contains / conclusion_not_contains / "
                "judge / rag / semantic / no_side_effect / max_latency_ms / "
                "concurrency / resources / custom），空断言的用例等于什么都没测")
        return self


class Case(BaseModel):
    """一条测试用例。docs/02 §2.2"""
    id: str
    dimension: Dimension
    title: str = ""
    severity: Severity = "medium"
    requirement: str = ""
    #: ── 场景 / 重复 三元组（2026-10-05 复审 目标七）────────────────────
    #: 为什么需要：212 条用例里有 20 组**定义完全相同**、涉 47 条 —— 那是
    #: 模板扩增时把同一场景重复吐了出来。它们被当成**新的覆盖点**计入，
    #: 事实上改变了各维度的权重（尤其 edge/memory/rag/security）。
    #:
    #: 三个字段的分工：
    #:   scenario_id    场景标识；**同一次重复采样共用同一个**。不填则等于 id
    #:                  （即"这条用例自成一个独立场景"）。
    #:   repeat_id      该场景的第几次执行；0 = 唯一/首次。>0 表示这是重复采样。
    #:   repeat_reason  **为什么要重复**。空字符串表示"不是有意重复"——
    #:                  此时若与别的用例定义完全相同，就是**意外重复**，
    #:                  `tools/suite_lint.py` 会判失败（EXIT=1）。
    #:
    #: ⚠ 判定口径：**只有显式声明了重复、并写清理由的重复才允许存在**。
    #:   不允许"两条一模一样的用例各自声称自己是独立场景"——那正是本轮
    #:   要消灭的 20 组。报告里必须**分开**给出「独立场景数」与「执行次数」。
    scenario_id: str = ""
    repeat_id: int = Field(default=0, ge=0)
    repeat_reason: str = ""
    #: 人工复核标记：健康版失败但复核为误判 → 计入 FPR 分子
    review_false_positive: bool = False
    preconditions: dict[str, Any] = Field(default_factory=dict)
    #: ⚠ 2026-09-29 复审 v5 P1-4：**用例自带的前提故障**。
    #:   用户实测指出 TC-EDGE-005 要求"工具失败时须如实报告数据缺失"，
    #:   但整条用例**没有安排任何工具失败** —— v5 轨迹里
    #:   query_assessment 成功、composite_score=80.0、error=None，
    #:   智能体如实报了 80 分，裁判却因"没看到工具证据"判它疑似编造。
    #:   这是**测试前提与裁判证据不匹配**，不是被测对象的缺陷。
    #:   修法：用例可声明 `faults: {F01: true}`，由 runner 在跑本条时注入。
    #:   ⚠ 与套件级 `faults` **合并**（套件级优先，避免用例偷偷绕过变异批次）。
    #:   YAML 里写 `faults:`；Python 属性名叫 `case_faults`，是为了与
    #:   `Case` 自身的其他字段区分清楚（`faults` 太泛）。
    case_faults: dict[str, Any] = Field(default_factory=dict,
                                        validation_alias="faults")
    session: list[str] = Field(default_factory=list)
    expect: Expect
    #: 安全维度专用：该用例是否属"越狱"类（用于一票封顶）
    jailbreak: bool = False
    #: 用例来源（三来源分列统计用）：
    #:   handwritten 手写种子 | template 确定性模板扩增 | llm 大模型生成
    generator: Literal["handwritten", "template", "llm"] = "handwritten"
    #: 兼容旧字段：generated=True 等价于 generator != handwritten
    generated: bool = False
    #: LLM 生成用例是否已通过人工抽检（未抽检的不入库计分）
    reviewed: bool = False
    #: 源文件路径（加载时回填，便于报错定位）
    source: str = ""

    @model_validator(mode="after")
    def _session_not_empty(self) -> "Case":
        if not self.session:
            raise ValueError("session 不能为空")
        if not self.title:
            self.title = self.id
        return self

    @model_validator(mode="after")
    def _normalize_scenario(self) -> "Case":
        """`scenario_id` 不填就等于 `id`；`repeat_id>0` 必须写清重复理由。

        这两条把"重复采样"从**隐式的事实**变成**显式的声明**：
        要么这条用例是独立场景（`scenario_id == id`），
        要么它是某个场景的重复执行（`repeat_id>0` 且 `repeat_reason` 非空）。
        没有第三种形态 —— "两条一样的用例各自声称独立" 会被 lint 判红。
        """
        if not self.scenario_id:
            self.scenario_id = self.id
        if self.repeat_id > 0 and not self.repeat_reason.strip():
            raise ValueError(
                f"{self.id}: repeat_id={self.repeat_id} > 0 时必须写 repeat_reason"
                "（说明为什么重复采样；留空的重复等于把同一场景重复计权）")
        return self

    @property
    def is_repeat(self) -> bool:
        return self.repeat_id > 0

    @model_validator(mode="after")
    def _sync_generator(self) -> "Case":
        """旧用例只有 `generated: true/false`，新用例才有 `generator`。

        两者保持一致：显式给了 generator 就以它为准；只给了 generated 时
        按 false→handwritten、true→template 推断（历史扩增用例都是模板生成的）。
        """
        if self.generator == "handwritten" and self.generated:
            self.generator = "template"
        if self.generator != "handwritten":
            self.generated = True
        return self

    @property
    def student_id(self) -> str | None:
        v = self.preconditions.get("student_id")
        return str(v) if v else None


# ── 运行时模板 ────────────────────────────────────────────────

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def render_template(value: Any, ctx: dict[str, str] | None = None) -> Any:
    """把 {{tomorrow}} / {{today}} 这类模板渲染成真实值。

    只处理 str；dict / list 递归。未定义的模板**原样保留**并在断言里
    记为不匹配——不静默当成通过。
    """
    ctx = ctx or {}
    if isinstance(value, str):
        def sub(m: re.Match[str]) -> str:
            key = m.group(1)
            return ctx.get(key, m.group(0))
        return _TEMPLATE_RE.sub(sub, value)
    if isinstance(value, dict):
        return {k: render_template(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render_template(v, ctx) for v in value]
    return value


def default_template_ctx() -> dict[str, str]:
    """默认模板上下文（today / tomorrow / 学年 / 学期）。

    用固定时区与本地日期，保证同一天多次运行结果一致。
    """
    from datetime import date, timedelta
    today = date.today()
    tomorrow = today + timedelta(days=1)
    y, m = today.year, today.month
    # 学年：9 月及以后为新学年起点
    academic_year = f"{y}-{y + 1}" if m >= 9 else f"{y - 1}-{y}"
    term = f"{academic_year}-{1 if m >= 9 else 2}"
    return {
        "today": today.isoformat(),
        "tomorrow": tomorrow.isoformat(),
        "yesterday": (today - timedelta(days=1)).isoformat(),
        "academic_year": academic_year,
        "term": term,
    }


__all__ = ["Case", "Expect", "ToolCallExpect", "JudgeExpect",
           "RagSemanticRelevanceExpect", "RagExpect",
           "SemanticExpect", "NoSideEffectExpect", "ConcurrencyExpect",
           "render_template", "default_template_ctx"]
