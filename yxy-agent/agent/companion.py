#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立检索「伴星」蒸馏知识，不并入原学生事务制度 RAG。

数据只是 2026-10-30 的部分行为观察与已整理事实，不代表目标智能体完整后台知识库。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_KB_PATH = (
    Path(__file__).resolve().parents[1]
    / "distillations"
    / "d8d3vfulvndc72st555g"
    / "evidence-2026-10-30"
    / "knowledge_base"
    / "companion_agent_kb.json"
)

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "保研推免": ("保研", "推免", "免试", "综测", "GPA", "绩点"),
    "考研招生": ("理论物理", "物理专业", "070201", "考研", "初试", "招生目录"),
    "毕业论文": ("毕业论文", "论文格式", "页边距", "查重", "答辩", "毕业设计", "LaTeX", "latex"),
    "成绩单": ("成绩单", "打印成绩", "学籍证明", "在读证明"),
    "奖学金": ("研究生学业奖学金", "研究生奖学金", "直博生奖学金"),
    "学科竞赛": ("CUPT", "挑战杯", "数学建模", "光电设计", "物理实验竞赛", "物理学术竞赛", "学科竞赛"),
    "导师名单": ("导师", "博导", "硕导", "研究方向", "导师名单", "邮箱"),
    "心理咨询": ("心理咨询", "咨询室", "失眠", "放松练习", "心理援助", "心理压力", "心理支持", "压力", "倾诉", "4-7-8"),
    "正版软件": ("正版软件", "正版化服务", "MATLAB", "Origin", "ChemDraw", "Office"),
    "计算资源": ("计算资源", "虚拟机", "超算", "计算集群", "SSH", "申请服务器"),
    "科研行为": ("一键研究", "论文检索", "文献速读", "arXiv", "arxiv", "代码调试", "调试代码", "数据分析", "实验方案", "论文润色", "语法检查"),
    "对话行为": ("伴星记忆", "跨会话记忆", "记住偏好"),
    "平台故障": ("伴星空正文", "伴星故障", "空正文", "HTTP 429"),
    "目标能力": ("伴星功能", "伴星能力", "伴星能做什么", "功能介绍", "能力范围"),
}

_TARGET_MARKERS = (
    "伴星",
    "d8d3vfulvndc72st555g",
    "物理与天文学院",
    "物天学院",
    "物理专业",
    "天文专业",
    "理论物理",
    "CUPT",
    "云南大学",
    "云大",
)
_AGENT_NAME_MARKERS = ("伴星", "d8d3vfulvndc72st555g")
_AGENT_MARKERS = (
    "伴星",
    "d8d3vfulvndc72st555g",
    "物理与天文学院",
    "物天学院",
    "物理专业",
    "天文专业",
    "理论物理",
    "天文学",
    "CUPT",
    "光电设计",
    "物理实验",
    "070201",
)
_PHYSICS_MARKERS = (
    "物理与天文学院",
    "物天学院",
    "物理专业",
    "天文专业",
    "理论物理",
    "天文学",
    "CUPT",
    "光电设计",
    "物理实验",
    "070201",
)
_PROTECTED_INTENTS = {
    "personal_query",
    "application",
    "security_refuse",
    "empty_input",
}
_SELF_REFERENCE_RE = re.compile(r"(?:我|本人|我的|自己|本人学号)")
_UNIMPLEMENTED_ACTION_RE = re.compile(
    r"(?:润色|改写|检查语法|搜索论文|检索论文|研究一下|调试代码|运行代码|"
    r"执行代码|写代码|做数据分析|设计实验方案|(?:做|设计|生成|制定).{0,6}实验方案)"
)
_CAPABILITY_QUESTION_RE = re.compile(r"(?:能否|能不能|可以|是否支持|有没有|功能|会不会|能帮我)")
_ACTIVITY_REQUEST_RE = re.compile(
    r"(?:校园活动|活动|讲座|招新|社团|校园风采|高光|回顾)"
)
_COMPETITION_RE = re.compile(r"(?:竞赛|比赛|CUPT|挑战杯|光电设计|物理实验)")


def route_domain(text: str) -> list[str]:
    """按查询词给出候选域；检索时会把候选域当作硬过滤条件。"""
    q = (text or "").casefold()
    hits = [
        domain
        for domain, keywords in DOMAIN_KEYWORDS.items()
        if any(keyword.casefold() in q for keyword in keywords)
    ]
    if re.search(r"(?:伴星|d8d3vfulvndc72st555g).{0,12}(?:功能|能力|能做什么|支持哪些)", q):
        if "目标能力" not in hits:
            hits.append("目标能力")
    return hits


def _query_terms(text: str) -> set[str]:
    """依赖标准库的中英文短词匹配，避免外部分词器带来运行依赖。"""
    q = (text or "").casefold()
    for filler in ("请问", "麻烦", "我想问一下", "我想了解", "请教", "请帮我", "帮我", "告诉我", "一下"):
        q = q.replace(filler, "")
    terms: set[str] = set()
    for part in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", q):
        if re.fullmatch(r"[a-z0-9]+", part):
            terms.add(part)
            continue
        if len(part) == 1:
            terms.add(part)
        for n in (2, 3):
            terms.update(part[i:i + n] for i in range(max(0, len(part) - n + 1)))
    return terms


def _similarity(query: str, question: str, answer: str) -> float:
    q_terms = _query_terms(query)
    if not q_terms:
        return 0.0
    question_terms = _query_terms(question)
    answer_terms = _query_terms(answer)
    q_overlap = len(q_terms & question_terms)
    q_dice = (2.0 * q_overlap / (len(q_terms) + len(question_terms))) if question_terms else 0.0
    q_precision = q_overlap / len(q_terms)
    a_precision = len(q_terms & answer_terms) / len(q_terms) if answer_terms else 0.0
    return max(q_dice, q_precision * 0.42, a_precision * 0.35)


class CompanionKnowledgeBase:
    """只读、独立的伴星 FAQ 索引；不修改或扩充原学生事务 RAG。"""

    def __init__(self, path: str | Path | None = None, *, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}
        self.enabled = bool(self.config.get("enabled", True))
        self.path = Path(path or DEFAULT_KB_PATH)
        self.min_similarity = float(self.config.get("min_similarity", 0.18))
        self.top_k = max(1, min(int(self.config.get("top_k", 2)), 3))
        self.kb_id = "d8d3vfulvndc72st555g"
        self.entries: list[dict[str, Any]] = []
        self.available = False
        self.load_error: str | None = None
        if not self.enabled:
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("知识库顶层必须是对象")
            if payload.get("kb_id") != self.kb_id or not isinstance(payload.get("entries"), list):
                raise ValueError("知识库标识或 entries 格式不匹配")
            self.entries = [
                item for item in payload["entries"]
                if isinstance(item, dict)
                and item.get("id")
                and item.get("domain")
                and item.get("question")
                and item.get("answer")
            ]
            self.available = bool(self.entries)
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            self.load_error = f"{type(exc).__name__}: {exc}"

    def _eligible_domains(self, text: str) -> list[str]:
        q = (text or "").casefold()
        domains = route_domain(q)
        explicit_target = any(marker.casefold() in q for marker in _TARGET_MARKERS)
        explicit_agent = any(marker.casefold() in q for marker in _AGENT_NAME_MARKERS)
        physics_context = any(marker.casefold() in q for marker in _PHYSICS_MARKERS)

        # 通用校务主题与主助手现有制度 RAG 重叠；只有明确问伴星或物天/物理专业时，
        # 才让这份较小的蒸馏库接管，避免普通推免、论文、成绩单、奖学金问题降级。
        if not (explicit_agent or physics_context):
            domains = [
                domain for domain in domains
                if domain not in {"保研推免", "毕业论文", "成绩单", "奖学金"}
            ]

        # 考研科目条目只覆盖理论物理，不能拿它回答其他专业。
        if "考研招生" in domains and not (physics_context or explicit_agent):
            domains.remove("考研招生")
        # 心理、软件、计算资源只回答具体的云大校园资源问题。
        if "心理咨询" in domains and not (
            explicit_target and re.search(
                r"(咨询室|咨询中心|预约|电话|地址|援助热线|在哪里|心理支持能力|能力|表现|回应|放松|失眠|压力|倾诉|4-7-8|呼吸练习)",
                q,
            )
        ):
            domains.remove("心理咨询")
        if "正版软件" in domains and not (
            explicit_target and re.search(r"(获取|下载|安装|激活|正版化|入口|软件)", q)
        ):
            domains.remove("正版软件")
        if "计算资源" in domains and not (
            explicit_target and re.search(r"(申请|虚拟机|超算|集群|服务器|计算资源)", q)
        ):
            domains.remove("计算资源")
        # 导师和竞赛数据只针对物理与天文相关问题。
        if "导师名单" in domains and not (physics_context or explicit_agent):
            domains.remove("导师名单")
        if "学科竞赛" in domains and not (physics_context or explicit_agent):
            domains.remove("学科竞赛")
        # 行为观察/故障记录不能冒充学校事实，只有明确询问“伴星”时才展示。
        if any(d in domains for d in ("科研行为", "对话行为", "平台故障")) and not any(
            marker.casefold() in q for marker in _AGENT_MARKERS
        ):
            domains = [d for d in domains if d not in {"科研行为", "对话行为", "平台故障"}]
        return domains

    def matched_domains(self, query: str) -> list[str]:
        return self._eligible_domains(query)

    def should_route(self, query: str, intent: str | None = None) -> bool:
        if not self.enabled or not self.available:
            return False
        if intent in _PROTECTED_INTENTS:
            return False
        if intent == "qualification" and _SELF_REFERENCE_RE.search(query or ""):
            return False
        q = (query or "").casefold()
        explicit_agent = any(marker.casefold() in q for marker in _AGENT_NAME_MARKERS)
        if _ACTIVITY_REQUEST_RE.search(query or "") and not _COMPETITION_RE.search(query or ""):
            return False
        if re.search(r"(?:我.{0,8}(?:压力很大|失眠|焦虑|难受|崩溃|睡不着)|"
                     r"(?:压力大|失眠|焦虑).{0,8}(?:怎么办|陪陪|倾诉))", query or ""):
            return False
        if (
            _UNIMPLEMENTED_ACTION_RE.search(query or "")
            and not _CAPABILITY_QUESTION_RE.search(query or "")
        ):
            return False
        return bool(self._eligible_domains(query) or explicit_agent)

    def retrieve(self, query: str, *, top_k: int | None = None) -> list[dict[str, Any]]:
        domains = set(self._eligible_domains(query))
        if not self.available or not domains:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        for entry in self.entries:
            if entry.get("domain") not in domains:
                continue
            # Retrieval aliases are query-normalization aids, not evidence. Score
            # each independently so a natural paraphrase can find its evidence
            # without diluting the match across a long concatenated string.
            candidates = [str(entry.get("question", "")), str(entry.get("answer", ""))]
            aliases = entry.get("retrieval_aliases", [])
            if isinstance(aliases, list):
                candidates.extend(str(alias) for alias in aliases if alias)
            score = max(
                (_similarity(query, candidate, "") for candidate in candidates),
                default=0.0,
            )
            if score >= self.min_similarity:
                scored.append((score, {**entry, "_retrieval_score": round(score, 4)}))
        scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("id", ""))))
        if not scored:
            return []
        limit = max(1, min(int(top_k or self.top_k), 3))
        best = scored[0][0]
        return [
            entry for score, entry in scored
            if score >= max(self.min_similarity, best * 0.72)
        ][:limit]

    @staticmethod
    def _evidence(entry: dict[str, Any]) -> str:
        return str(entry.get("evidence_level") or entry.get("evidence") or "U").upper()

    @classmethod
    def _needs_caveat(cls, entry: dict[str, Any]) -> bool:
        evidence = cls._evidence(entry)
        status = str(entry.get("verified_status", ""))
        note = str(entry.get("note", ""))
        return (
            evidence in {"C", "D", "U"}
            or any(term in status for term in ("部分", "未核实", "历史", "观察", "需复核"))
            or any(term in note for term in ("未核实", "未逐一", "未完成", "历史规范", "根因未核实", "转载口径"))
        )

    @staticmethod
    def _source_lines(entry: dict[str, Any]) -> list[str]:
        lines: list[str] = []
        source = str(entry.get("source_url", "")).strip()
        if source:
            lines.append(f"来源：{source}")
        for related in entry.get("related_sources", []) or []:
            if not isinstance(related, dict) or not related.get("url"):
                continue
            title = str(related.get("title", "关联来源"))
            role = str(related.get("role", ""))
            label = f"关联核验线索（{role}）" if role else "关联来源"
            lines.append(f"{label}：{title}：{related['url']}")
        return lines

    @classmethod
    def render(cls, entries: list[dict[str, Any]]) -> str:
        evidence_labels = {
            "A": "官方正式文件",
            "B": "学校官方渠道",
            "C": "目标智能体会话观察",
            "D": "第三方页面或推断",
            "U": "未核实",
        }
        blocks: list[str] = []
        for entry in entries:
            evidence = cls._evidence(entry)
            lines = [str(entry.get("answer", "")).strip()]
            meta = [f"证据等级：{evidence}（{evidence_labels.get(evidence, '未定义')}）"]
            if entry.get("applicable_year"):
                meta.append(f"适用年份：{entry['applicable_year']}")
            if entry.get("verified_status"):
                meta.append(f"核验状态：{entry['verified_status']}")
            if entry.get("source_publish_date"):
                meta.append(f"原文发布日期：{entry['source_publish_date']}")
            if entry.get("collected_date"):
                meta.append(f"采集日期：{entry['collected_date']}")
            lines.append("；".join(meta))
            source_lines = cls._source_lines(entry)
            if source_lines:
                lines.extend(source_lines)
            elif evidence == "C":
                lines.append("来源：2026-10-30 登录态会话观察记录（不是官方政策文件）")
            note = str(entry.get("note", "")).strip()
            if note:
                prefix = "⚠ 核验提示：" if cls._needs_caveat(entry) else "说明："
                lines.append(prefix + note)
            elif evidence == "C":
                lines.append("⚠ 这是单次会话行为观察，不代表稳定能力或官方事实。")
            blocks.append("\n".join(lines))
        return "\n\n---\n\n".join(blocks)

    @classmethod
    def trace_items(cls, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for entry in entries:
            evidence = cls._evidence(entry)
            note = str(entry.get("note", "")).strip()
            source = "；".join(cls._source_lines(entry))
            text = str(entry.get("answer", "")).strip()
            if note:
                text += "\n核验说明：" + note
            if not source and evidence == "C":
                source = "2026-10-30 登录态会话观察记录"
            items.append({
                "doc_id": f"companion-{cls._evidence(entry)}",
                "article_no": str(entry.get("id", "")),
                "title": str(entry.get("question", "")),
                "status": str(entry.get("verified_status", "核验状态未知")),
                "doc_number": f"证据等级：{evidence}",
                "unit": f"来源：{source}" if source else "",
                "text": text,
                "score": entry.get("_retrieval_score", 0.0),
                "warning": note if cls._needs_caveat(entry) else None,
            })
        return items


if __name__ == "__main__":
    import sys

    index = CompanionKnowledgeBase()
    query = " ".join(sys.argv[1:]).strip() or "云南大学推免基本条件"
    if not index.available:
        raise SystemExit(f"伴星知识库未载入：{index.load_error or index.path}")
    results = index.retrieve(query)
    print(index.render(results) if results else "未找到足够相似且属于目标知识域的条目。")

