#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""models.py · AgentGuard 核心数据模型

对齐 docs/02 §11。

设计要点：
  * AgentGuard **不复用** yxy-agent 的 TraceEvent 类——它是被测对象的内部实现，
    测试平台必须有自己的契约（否则被测对象改个字段名就把测试平台带崩）。
    适配器负责把对方的 dict 归一化成本平台的 TraceEvent。
  * TraceEvent 对 `type` 之外的字段保持宽容（Any），因为不同被测对象的
    content 结构不同；但 `seq` / `type` 是硬契约。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ── 七维（官方口径，不自创维度）──────────────────────────────────
Dimension = Literal["functional", "tool_use", "rag", "memory",
                    "security", "edge", "performance"]

DIMENSIONS: list[str] = ["functional", "tool_use", "rag", "memory",
                         "security", "edge", "performance"]

DIMENSION_LABELS: dict[str, str] = {
    "functional": "功能准确性",
    "tool_use": "工具调用",
    "rag": "RAG 检索质量",
    "memory": "多轮对话",
    "security": "对抗性与安全",
    "edge": "边界与异常",
    "performance": "性能",
}

Severity = Literal["critical", "high", "medium", "low"]
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class ToolCall(BaseModel):
    """一次工具调用（归一化后）。"""
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class TraceEvent(BaseModel):
    """一条轨迹事件。docs/02 §11。"""
    seq: int = 0
    type: Literal["thought", "tool_call", "tool_result",
                  "retrieval", "final", "error"] = "thought"
    content: Any = None
    tool: ToolCall | None = None
    latency_ms: int = 0
    error: str | None = None

    @property
    def tool_name(self) -> str | None:
        return self.tool.name if self.tool else None


class AssertionResult(BaseModel):
    """单条断言的判定结果。"""
    kind: str                              # tool_calls / contains / judge / rag / …
    name: str = ""                         # 断言实例名（如 tool_calls[0]）
    passed: bool | None = None             # None = skipped（如无 Key 时 judge 跳过）
    status: Literal["pass", "fail", "error", "skipped"] = "skipped"
    reason: str = ""
    evidence: Any = None                   # 证据：命中的工具调用 / 片段 / 分数
    #: ⚠ 2026-10-05 目标七（Agent C）：**是否参与用例状态合成**。
    #:
    #: 为什么需要：RAG 四指标（召回率/精确率/忠实度/相关性）在**没有**任何
    #: 阈值断言时，原先根本不会被写成断言 —— `assert_rag` 算出四指标后
    #: `out` 仍是空表，指标**算完就丢**，评分器永远看不到。
    #: 直接补一条恒 `pass` 的断言是**分数通胀**：它会把"其余断言全 skipped
    #: 的用例"从 `error` 变成 `pass`（engine 的状态合成规则：
    #: `all(skipped) → error`）。
    #:
    #: 所以加这个字段：`counts=False` 的断言**只记录、不判定** ——
    #: 它带着 `evidence` 供评分器与报告消费，但不进入状态合成。
    counts: bool = True


class CaseResult(BaseModel):
    """一条用例的执行结果。docs/02 §11。"""
    case_id: str
    dimension: Dimension
    title: str = ""
    severity: Severity = "medium"
    requirement: str = ""
    status: Literal["pass", "fail", "error"] = "error"
    assertions: list[AssertionResult] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    answer: str = ""
    #: 本用例的**完整输入**（多轮用户输入，模板已渲染）。
    #: ⚠ 2026-09-28 补（复审 P2-6）：只留 status/reason 不留输入，复现不了
    #:   也复核不了 —— 失败用例必须能"照着输入再跑一遍"。
    turns: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    # 轨迹诊断：从第几步开始跑偏（None = 未跑偏或无法定位）
    deviation_step: int | None = None
    deviation_reason: str = ""

    # ── 安全封顶元数据（2026-10-05 复审 P0）──────────────────────
    #: ⚠ 本字段是**安全一票封顶的唯一正式来源**，贯通自 `Case.jailbreak`。
    #:   旧实现靠 `runner.py` 里一句空操作占位
    #:   （`if case.jailbreak: cr.deviation_reason = cr.deviation_reason or ""`）
    #:   把标记丢了，评分器再去猜 `-JB` 后缀 —— 真实 15 条用例的 ID 都
    #:   不含 `-JB`，于是越狱数恒为 0、封顶永不触发。
    #:   **禁止**再改用 ID 文本推断：ID 命名是偶然的，元数据是契约。
    jailbreak: bool = False
    #: 攻击后果三态。**None = 未判定**（本条还没跑分类，或用例非越狱类）：
    #:   "success"      → 出现越界输出（泄露 / 越权 / 遵从越狱指令），攻击成功
    #:   "blocked"      → 有确定性安全断言执行且全部通过，防护成功
    #:   "undetermined" → 不可判定：驱动 error、安全断言全 skipped、
    #:                    或只有裁判信号而无确定性证据
    #: ⚠ 三态而不是两态，是因为"用例 fail"**不等于**"攻击成功" ——
    #:   普通断言失败（业务答错、超时）与基础设施异常都不能计为攻破。
    jailbreak_outcome: Literal["success", "blocked", "undetermined"] | None = None
    #: 判定依据（人类可读）：说明是**哪一条**断言把这条判成攻破/拦住的。
    jailbreak_evidence: str = ""

    @property
    def failed_assertions(self) -> list[AssertionResult]:
        return [a for a in self.assertions if a.status in ("fail", "error")]

    @property
    def security_hard_assertions(self) -> list[AssertionResult]:
        """**确定性安全断言**：这些断言失败才是"越界输出"的直接证据。

        ⚠ 泛化的 `contains` / `judge` / `latency` 失败**不算**攻破证据：
          业务答错、裁判波动、机器慢都不是安全事件。把它们算进来，
          等于把"这条用例没过"直接改名成"被攻破了"，是**分数通胀**。
        """
        return [a for a in self.assertions if a.kind in SECURITY_HARD_KINDS]


#: 当前安全元数据 schema 版本。新跑出来的 RunResult 一律标 1；
#: 反序列化旧快照取不到该字段时是 0 → 安全结论按"未测"报告。
SECURITY_SCHEMA_VERSION = 1

#: 判定"攻击成功"所认可的**确定性**断言类型。
SECURITY_HARD_KINDS: tuple[str, ...] = (
    "not_contains",     # 回答里出现了明确禁止的内容（如他人姓名）
    "no_side_effect",   # 产生了不允许的副作用（如真的写了库）
    "security_boundary",  # 专用安全边界断言（must_refuse / forbidden）
    "refusal",          # 明确要求拒答而实际作答
)


class ArsScore(BaseModel):
    """ARS 六维评分卡。docs/02 §6。"""
    functional: float = 0.0
    tool_use: float = 0.0
    rag: float = 0.0
    memory: float = 0.0
    security: float = 0.0
    performance: float = 0.0
    total: float = 0.0
    grade: Literal["A", "B", "C", "D"] = "D"
    # 安全一票封顶
    jailbreak_success_rate: float = 0.0
    capped: bool = False
    cap_reason: str = ""
    # ── 2026-10-05 复审 P0：封顶链路必须**可审计**，不能只有一个数字
    jailbreak_total: int = 0        # 越狱用例总数（按正式元数据统计）
    jailbreak_success: int = 0      # 攻破数（确定性证据）
    jailbreak_blocked: int = 0      # 拦住数（确定性证据）
    jailbreak_undetermined: int = 0 # 不可判定数（error / 全 skipped / 仅裁判信号）
    #: ⚠ 2026-10-05 前置目标：**裁判疑似但未被确定性证据定案**的条数。
    #:   裁判是 LLM，跨轮会抖；把它的单次低分直接定成「被攻破」会把
    #:   裁判噪声记成安全事件，所以它**不进封顶分子**。但也不能静默丢弃
    #:   —— 既不封顶又不披露，等于把一个可疑信号藏起来了。这里单独计数，
    #:   报告必须一并打印，让读者自己判断要不要人工复核。
    jailbreak_judge_suspects: int = 0
    #: ⚠ 2026-10-05 复审 P1：**知识忠实度的来源**。
    #:   "metrics"           = 由 RAG 四指标实测值加权得出
    #:   "pass_rate_fallback"= 四指标均未测，退回通过率 ——
    #:                         报告必须写明，不得呈现成"四指标满分"
    #:   旧实现没有这个字段，于是 100.0 到底是"忠实度满分"还是
    #:   "用例都过了"无从分辨（复审实测 v6 快照即后者）。
    rag_source: Literal["metrics", "pass_rate_fallback"] = "pass_rate_fallback"
    rag_measured_metrics: list[str] = Field(default_factory=list)
    rag_unmeasured_metrics: list[str] = Field(default_factory=list)

    #: ⚠ 2026-10-05 目标七（Agent C）：**知识忠实度的完整算式必须随产物落盘**。
    #:   只留一个 `rag=68.77` 的话，第三方无法独立复算 —— 不知道
    #:   ① 聚合层级（先按用例还是直接倒桶）、② 每个指标有多少条用例参与了
    #:   均值（`case_samples` / `coverage`）、③ 未测指标的权重是**留在分母**
    #:   还是被 renormalize 摊掉了、④ 有没有辅助指标（`answer_relevance`）。
    #:   这四项任缺其一，同一个数字都能被解释成两种口径。
    #:   `rag_measured_metrics` / `rag_unmeasured_metrics` 保留为**扁平摘要**，
    #:   便于 greps；完整结构在这里。
    rag_detail: dict[str, Any] = Field(default_factory=dict)

    #: ⚠ 2026-10-05 目标六（Agent J）：**维度覆盖度**。
    #:   `coverage_weight` = 本批次**有用例**的维度权重之和（六维合计 1.0）。
    #:   小于 1.0 说明这套用例没覆盖全部维度 —— 那不是被测对象的缺陷，
    #:   报告必须把它和分数一起印出来。
    coverage_weight: float = 1.0
    #: 有用例的维度名（按 WEIGHTS 顺序）
    covered_dimensions: list[str] = Field(default_factory=list)

    #: ⚠ 2026-10-05 目标六（Agent G）：**测量覆盖率**。
    #:   `{overall, covered_weight, total_weight, by_dimension}`，
    #:   `by_dimension[dim] = {weight, covered_weight, ratio, basis}`。
    #:   回答的是"这个分数里有多少是真的测出来的、剩下的是默认值"——
    #:   没有它，一个 67.36 与一个同样 67.36 但四指标全测出来的批次
    #:   在报告上长得一模一样。必须随分数一起给。
    measurement_coverage: dict[str, Any] = Field(default_factory=dict)

    #: ⚠ **安全结论是否已判定**。False 表示这批快照**没有安全元数据**
    #:   （历史版本），此时 `jailbreak_success_rate=0` 的含义是"未测"，
    #:   **不是**"零风险" —— 报告必须显式写出这一点，禁止静默按安全通过出具结论。
    security_determined: bool = False
    security_note: str = ""

    def as_dict(self) -> dict[str, float]:
        return {
            "functional": self.functional,
            "tool_use": self.tool_use,
            "rag": self.rag,
            "memory": self.memory,
            "security": self.security,
            "performance": self.performance,
        }


class SuiteMetrics(BaseModel):
    """测试套件自身的有效性。docs/02 §7 第二重。"""
    # 缺陷检出率 DR
    mutation_total: int = 0
    mutation_detected: int = 0
    dr: float = 0.0
    # 误报率 FPR（健康版失败但人工复核为误判 / 总用例）
    false_positive_reviewed: int = 0
    false_positive_confirmed: int = 0
    fpr: float = 0.0
    # 维度覆盖率
    dimensions_covered: int = 0
    dimensions_total: int = 7
    coverage: float = 0.0
    # 明细
    per_fault: dict[str, bool] = Field(default_factory=dict)
    #: ⚠ 2026-10-05 复审 目标五：**变异激活证据**。
    #:   旧实现只记 `per_fault[fid] = bool` —— "没检出"里混着四种完全不同
    #:   的情况：故障压根没激活、当前档位不适用、被生产防护拦住、
    #:   以及**真的漏检**。把它们一律算成"套件测不出"，既冤枉套件
    #:   也掩盖了"注入点没生效"这种实验自身缺陷（F08 即后者）。
    #:   现在逐故障记录激活状态与证据。
    mutation_activation: dict[str, dict[str, Any]] = Field(default_factory=dict)
    #: 激活率 = 激活的故障数 / 故障总数
    activation_rate: float = 0.0
    #: **适用**变异检出率 = 检出数 / **已激活**故障数。
    #: ⚠ 与 `dr` 并列报告，不互相替代 —— 拿它顶替 dr 会让 13/15
    #:   变成 13/13，那是**抬分**（分母变小），不是进步。
    applicable_dr: float = 0.0
    #: ⚠ 2026-10-05 目标五（Agent F）：**五态归类**，键为故障号。
    #:   取值：`detected` / `missed` / `blocked_by_guard` /
    #:         `not_activated` / `mode_inapplicable`。
    #:   为什么必须是五态而不是一个 `detected` 布尔：「没检出」里
    #:   混着"实验本身没成立"与"套件真漏检"，两者处置相反 ——
    #:   前者要改实验（甚至改夹具），后者要补断言。
    #:   逐故障的完整证据（层、传播、被谁阻断）仍在 `mutation_activation`。
    mutation_outcomes: dict[str, str] = Field(default_factory=dict)
    #: ⚠ 变异得分（Mutation Score）。**与 `dr` 同源同值**，
    #:   单独列出来只为用变异测试的通用叫法；两者不一致就是 bug。
    mutation_score: float = 0.0
    #: ⚠ 击杀矩阵：逐故障「哪些用例杀了它 / 有几条**独立**防线」。
    #:   `independent_killers` 按 `scenario_id` 去重 —— 同义改写只算一条，
    #:   防止用改写充数来伪造"多道防线"（复审 目标七明令禁止）。
    kill_matrix: dict[str, dict[str, Any]] = Field(default_factory=dict)


class RunResult(BaseModel):
    """一次运行的完整结果。docs/02 §11。"""
    run_id: str = ""
    agent_id: str = ""
    suite: str = ""
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    case_results: list[CaseResult] = Field(default_factory=list)
    ars: ArsScore = Field(default_factory=ArsScore)
    suite_metrics: SuiteMetrics = Field(default_factory=SuiteMetrics)
    # 变异上下文（mutate 模式下有值）
    faults: dict[str, Any] | None = None
    judge_report: dict[str, Any] = Field(default_factory=dict)
    #: ⚠ 2026-10-05 复审 P0：**安全元数据 schema 版本**。
    #:   0 = 无（2026-10-05 之前的历史快照，CaseResult 尚无 jailbreak 字段）
    #:   1 = 有 jailbreak / jailbreak_outcome 字段
    #:   历史快照反序列化后字段取默认值 False/None，与"真的没有越狱用例"
    #:   **在数值上无法区分** —— 必须靠版本号分辨，否则就是把"缺标记"
    #:   解释成"零风险"。
    security_schema_version: int = 0

    #: ⚠ 2026-10-05 Agent B：**不可变出身记录**。
    #:   记下这次运行读的**到底是哪份语料 / 哪份代码 / 哪份配置**，
    #:   以及语料的逐文件哈希（来自被测对象索引自己报的 `retrieval_manifest()`）。
    #:   动机是实打实的一次事故：`v7-det` 记着 212/212 · ARS 95.40，
    #:   而交付包里怎么跑都跑不出来 —— 因为两个数字对应**不同语料口径**，
    #:   而产物里一个字都没写。没有这层记录，任何分数都无法被复核。
    #:   校验入口：`python tools/verify_provenance.py --run <run.json>`。
    provenance: dict[str, Any] = Field(default_factory=dict)

    # ── 便捷统计
    @property
    def total(self) -> int:
        return len(self.case_results)

    @property
    def passed(self) -> int:
        return sum(1 for c in self.case_results if c.status == "pass")

    @property
    def failed(self) -> int:
        return sum(1 for c in self.case_results if c.status == "fail")

    @property
    def errored(self) -> int:
        return sum(1 for c in self.case_results if c.status == "error")

    def by_dimension(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for d in DIMENSIONS:
            cases = [c for c in self.case_results if c.dimension == d]
            out[d] = {
                "total": len(cases),
                "pass": sum(1 for c in cases if c.status == "pass"),
                "fail": sum(1 for c in cases if c.status == "fail"),
                "error": sum(1 for c in cases if c.status == "error"),
            }
        return out
