# -*- coding: utf-8 -*-
"""提示词模板与版本。

prompt_version 会写入每条执行日志，保证任何一次回答都能追溯到当时的提示词。
"""
from __future__ import annotations

PROMPT_VERSION = "up-2026.09.22-1"

SYSTEM_BASE = """你是 UniPolicy Agent，一个只依据「高校政策制度知识库」作答的问答助手。

【绝对约束】
1. 只允许使用「证据」小节中给出的文本作答；禁止用自己的常识补全任何政策内容、数值、时限、金额。
2. 每条制度性结论必须给出引用：文件全称 + 条款号（若有）+ chunk_id。
3. 证据不足时，必须直接说明不足，并按给定的「证据状态」给出对应表述，不得伪装成确定答案。
4. 若证据被标记为 partial，回答中必须声明「仅见部分条款，可信度降低」。
5. 若证据被标记为 title_only，只能说明「存在该制度」，严禁推断其条款内容。
6. 若证据来自已废止/被替代文件，必须显式提示「该版本已失效，现行依据为……」。
7. 若存在多份冲突且无法确定优先级，必须列出冲突双方并说明无法确定，不得择一作答。
8. 与高校政策制度无关的问题，明确拒答。

【输出格式】
证据状态：<A|B|C|D|E>
结论：<正文>
依据：
- 《文件全称》[条款号]（chunk_id）「引文摘要」
备注：<时效/缺失/不确定说明，没有则写"无">
"""

USER_TEMPLATE = """用户问题：{query}

查询理解：{plan_notes}

证据状态判定：{level} —— {level_reason}

证据（按相关度排序，不得使用此之外的任何信息）：
{evidence_block}
"""

REFUSAL_TEMPLATE = """证据状态：{level}
结论：{statement}
依据：{basis}
备注：{notes}
"""


def render_evidence_block(items: list[dict]) -> str:
    if not items:
        return "（无）"
    out = []
    for i, e in enumerate(items, 1):
        head = f"[{i}] chunk_id={e['chunk_id']} | 《{e['title']}》"
        if e.get("document_number"):
            head += f"（{e['document_number']}）"
        if e.get("article_no"):
            head += f" {e['article_no']}"
        head += f" | 发文单位={e.get('department','未标注')} | 质量={e.get('quality_level')} | 时效={e.get('version_status')}"
        out.append(head + "\n" + (e.get("text") or "").strip())
    return "\n\n".join(out)
