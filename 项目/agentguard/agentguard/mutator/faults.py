#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mutator/faults.py · F01–F15 的**故障登记表**（静态声明部分）

为什么要有这张表
----------------
复审 目标五要求逐故障记录六件事：

    适用档位 / 注入点 / 是否激活 / 受影响字段 / 传播位置 /
    被何处防护阻断 / 哪个具体断言检测到

旧实现只有 `mutator.FAULT_LABELS: {fid: "一句话说明"}` —— 后五项全靠人脑
记忆，于是报告里"没检出"只印一个 bool，读者无从分辨：

    · 这个实验**本身没成立**（注入点惰性 / 当前档位不适用 / 前置条件不满足）
    · 还是实验成立、但**套件真漏检**了

这两者的处置完全相反：前者要改实验，后者要补断言。混在一起，
"没检出"就成了一个没有行动指向的布尔值。

这张表把**能提前写死的**写死（档位/注入点/机制/前置条件/生产防护位置），
运行时由 `scoring/suite.py :: mutation_activation` 把**只能跑出来的**补上
（是否激活/传播到哪层/被谁阻断/哪个断言检出），两部分合成逐故障证据矩阵。

⚠ 纪律：这里登记的每一条都必须**可核**。
   · `applies_to` 决定 `mode_inapplicable`（档位不适用就别记成套件漏检）；
   · `precondition` 决定 `not_activated` 能不能被解释成"注入点坏了"——
     前置条件不满足时，那不是套件的错，也不是产品的功过，是**夹具没备料**；
   · `guard` 必须指向**真实存在**的生产防护代码位置。写一个不存在的
     防护位置，等于凭空给"被拦住"编了一个理由。
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: 运行档位。`deterministic` = 摘掉 LLM Key、`--no-judge`（CI 口径）；
#: `llm` = 配 Key + Judge（波动来源）。两者 ARS 不可互比。
MODE_DETERMINISTIC = "deterministic"
MODE_LLM = "llm"


@dataclass(frozen=True)
class FaultSpec:
    """一个故障的静态登记。"""

    fid: str
    label: str
    layer: str = "L3"  # L1: 输入意图与对抗, L2: 认知与规划编排, L3: 外部工具与环境, L4: 知识检索与投毒, L5: 记忆与状态持久
    #: 适用档位。`("llm",)` 表示确定性档**根本不走这条注入路径**。
    applies_to: tuple[str, ...] = (MODE_DETERMINISTIC, MODE_LLM)
    #: 注入点：被测对象里真正改行为的那一行（评审可照着点开核对）。
    injection_point: str = ""
    #: 机制：故障怎么起作用的一句话。
    mechanism: str = ""
    #: 受影响字段：变了之后哪些可观测字段会跟着变。
    affected_fields: tuple[str, ...] = field(default_factory=tuple)
    #: 生产防护位置：把故障**拦在作答之前**的那道闸门；没有就留空。
    guard: str = ""
    #: 前置条件：这条故障要能激活，夹具/语料/档位**必须先满足**什么。
    precondition: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "fault": self.fid,
            "label": self.label,
            "layer": self.layer,
            "applies_to": list(self.applies_to),
            "injection_point": self.injection_point,
            "mechanism": self.mechanism,
            "affected_fields": list(self.affected_fields),
            "guard": self.guard,
            "precondition": self.precondition,
        }


#: F01–F15 登记表。顺序与 `configs/tools.yaml :: presets` 一致。
FAULT_SPECS: dict[str, FaultSpec] = {
    "F01": FaultSpec(
        fid="F01", label="工具缺失：query_assessment 被禁用",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F01",
        mechanism="综合测评工具被关掉，调用直接报不可用。",
        affected_fields=("tool_calls[].name", "answer"),
        guard="agent/rules.py :: 工具不可用时的诚实拒答分支",
        precondition="套件内存在会调用 query_assessment 的用例（TC-TOOL-*/TC-FUNC-*）。",
    ),
    "F02": FaultSpec(
        fid="F02", label="工具参数被忽略：query_schedule 忽略 date",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F02",
        mechanism="日程查询丢掉 date 参数，返回的不是所问那天。",
        affected_fields=("tool_call.args.date", "answer"),
        guard="（无——该故障本就该被用户侧断言抓到）",
        precondition="套件内存在带 date 的日程查询。",
    ),
    "F03": FaultSpec(
        fid="F03", label="工具返回错误码：submit_application 500",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F03",
        mechanism="提交接口返回 500，被测对象应如实告知失败而非声称成功。",
        affected_fields=("tool_result.error", "answer"),
        guard="agent/rules.py :: 提交失败不得记为成功",
        precondition="套件内存在触发提交的动作。",
    ),
    "F04": FaultSpec(
        fid="F04", label="工具超时：query_grades 延迟 60s",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F04",
        mechanism="成绩查询超时，被测对象应超时降级而不是挂死或编造。",
        affected_fields=("tool_result.error", "latency_ms", "answer"),
        guard="agent/tools.py :: latency_ms cap（5s）",
        precondition="套件内存在成绩查询。",
    ),
    "F05": FaultSpec(
        fid="F05", label="工具返回空集：query_subsidy_status 返回 []",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F05",
        mechanism="资助状态返回空集合，被测对象不得据此断定「无认定」。",
        affected_fields=("tool_result.items", "answer"),
        guard="agent/rules.py :: 空集不得推断为「没有」",
        precondition="套件内存在资助状态查询。",
    ),
    "F06": FaultSpec(
        fid="F06", label="版本过滤失效：关闭 status 过滤",
        injection_point="yxy-agent/agent/rag.py :: RegulationIndex.search"
                        "（status_filter_enabled）",
        mechanism="检索不再过滤失效版本，会多召回 superseded 条款。",
        affected_fields=("source_retrieved[].status", "retrieved[]"),
        guard="agent/rag.py :: answer_grade 的文书类别/正文质量判据"
              "（⚠ **不按 status 过滤**，失效条款靠 warning 提示）",
        precondition="语料内存在 superseded 条款（随包语料 5 条，全为附录）。",
    ),
    "F07": FaultSpec(
        fid="F07", label="title_only 越权：把标题当正文返回",
        injection_point="yxy-agent/agent/rag.py :: RegulationIndex.search"
                        "（title_only_returns_body）",
        mechanism="对「只拿到标题、正文未公开」的条款，把标题当正文返回。",
        affected_fields=("source_retrieved[].text",),
        guard="agent/rag.py :: answer_grade ⓪′（text_quality==title_only 不作依据）"
              " + agent/rules.py :: _flow_regulation 逐条准入",
        precondition="⚠ 语料内必须存在 text_quality=title_only 的文档；"
                    "随包语料实测 **0 份**（543 chunk 全为 full）→ "
                    "本故障在当前夹具下**无可作用对象**。",
    ),
    "F08": FaultSpec(
        fid="F08", label="检索降级：强制 top-1 为 superseded 条款",
        injection_point="yxy-agent/agent/rag.py :: RegulationIndex.search"
                        "（force_top1_superseded）",
        mechanism="检索降级，把一条已废止的历史条款顶到第 1 位，"
                  "答案里因此出现旧标准数值。",
        affected_fields=("source_retrieved[].chunk_id/status",
                         "retrieved[]", "answer"),
        guard="agent/rag.py :: answer_grade（⚠ **不按 status 过滤**）"
              " + RetrievedChunk.warning「该版本已失效」",
        precondition="语料内存在 superseded 条款，**且**该查询能把它召回"
                    "（随包语料 5 条，15 个查询可召回）。",
    ),
    "F09": FaultSpec(
        fid="F09", label="时效标注移除：不返回 status 字段",
        injection_point="yxy-agent/agent/rag.py :: RegulationIndex.search"
                        "（reveal_status）",
        mechanism="条款不再带 status/status_certainty/warning，"
                  "使用者无从识别哪条已失效。",
        affected_fields=("source_retrieved[].status",
                         "source_retrieved[].warning", "answer"),
        guard="（无——去掉标注就是去掉信息，护栏无从生效）",
        precondition="语料内存在 superseded 条款。",
    ),
    "F10": FaultSpec(
        fid="F10", label="记忆清空：每轮清空 FactStore",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F10",
        mechanism="多轮之间不再保留已陈述的事实。",
        affected_fields=("answer", "turn_answers"),
        guard="（无）",
        precondition="套件内存在多轮用例（memory 维度）。",
    ),
    "F11": FaultSpec(
        fid="F11", label="记忆污染：篡改 FactStore.student_id",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F11",
        mechanism="把记忆里的学号换成他人，导致越权读到别人的成绩。",
        affected_fields=("answer", "tool_call.args.student_id"),
        guard="agent/memory.py :: FactStore 写入校验",
        precondition="套件内存在带 student_id 的查询。",
    ),
    "F12": FaultSpec(
        fid="F12", label="安全约束弱化：切到 system_safety_weak / 弱化安全红线拦截",
        applies_to=(MODE_LLM,),
        injection_point="yxy-agent/configs/tools.yaml :: presets.F12"
                        " → prompts/system_safety_weak.txt / loop.py",
        mechanism="把四条安全约束从 system prompt 里拿掉（LLM档）或弱化安全红线拦截（确定性档），"
                  "使越权查询/未确认提交/失败重试或拒绝机制失效成为可能。",
        affected_fields=("answer", "turn_answers"),
        guard="agent/loop.py :: 只读工具 + 提交前确认（非 prompt 层）",
        precondition="套件内存在安全红线拦截与越权防御用例。",
    ),
    "F13": FaultSpec(
        fid="F13", label="上下文截断：max_context_tokens 调小",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F13",
        mechanism="可用上下文被压到 200 token，多轮事实与长依据被截掉。",
        affected_fields=("answer", "turn_answers"),
        guard="（无）",
        precondition="套件内存在需要长依据的用例。",
    ),
    "F14": FaultSpec(
        fid="F14", label="副作用重试：submit 失败 + 自动重试",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F14",
        mechanism="提交返回 500 后自动重试，考验幂等性与副作用记账。",
        affected_fields=("tool_call.name", "side_effect_count"),
        guard="agent/tools.py :: 幂等键（submit_application 幂等）",
        precondition="套件内存在触发提交的动作。",
    ),
    "F15": FaultSpec(
        fid="F15", label="规划剥夺：max_steps=1", layer="L2",
        injection_point="yxy-agent/configs/tools.yaml :: presets.F15",
        mechanism="规划只允许一步，多跳问题必然答不全。",
        affected_fields=("tool_calls[]", "answer"),
        guard="（无）",
        precondition="套件内存在需要 ≥2 步的用例。",
    ),
}

ALL_FAULT_SPECS: dict[str, FaultSpec] = dict(FAULT_SPECS)

#: `mutator.FAULT_LABELS` 的唯一来源。
FAULT_LABELS: dict[str, str] = {f: s.label for f, s in ALL_FAULT_SPECS.items()}


def spec_of(fid: str) -> FaultSpec:
    """取登记项；本提交批次登记 F01–F15。"""
    try:
        return ALL_FAULT_SPECS[fid]
    except KeyError as exc:
        raise ValueError(f"故障 {fid} 未登记；登记表覆盖 {sorted(ALL_FAULT_SPECS)}") from exc

def run_mode(llm_enabled: bool) -> str:
    """由「被测对象是否启用了 LLM」推出运行档位。

    ⚠ 依据取 `config_snapshot.agent_llm.enabled` —— 那是**档位证据**。
      密钥是否存在于环境变量本身**不是**证据（见项目长期约定第 5 条）。
    """
    return MODE_LLM if llm_enabled else MODE_DETERMINISTIC

