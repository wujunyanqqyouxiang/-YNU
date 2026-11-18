# -*- coding: utf-8 -*-
"""LLM 客户端与「离线抽取式」生成器。

provider=extractive（默认）
    不调用任何模型，直接把检索到的证据原文按模板拼装成答案。
    目的：保证 MVP 在没有 API Key 时也能一键跑通，且结果完全可复现，
          便于后续做 A/B 与故障注入对比。它不做任何"常识补全"。

provider=openai_compatible
    调用 OpenAI 兼容 /chat/completions（DeepSeek / Qwen / 本地 vLLM 均可），
    仅使用标准库 urllib，无第三方依赖。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from .prompts import SYSTEM_BASE, USER_TEMPLATE, render_evidence_block
from .schema import Evidence, QUALITY_TITLE_ONLY, VS_SUPERSEDED


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.provider = cfg["provider"]
        self.model = cfg.get("model", "")

    def chat(self, system: str, user: str) -> str:
        if self.provider != "openai_compatible":
            raise LLMError(f"provider={self.provider} 不支持 chat()")
        key = os.environ.get(self.cfg.get("api_key_env", ""), "")
        if not key:
            raise LLMError(
                f"未配置 {self.cfg.get('api_key_env')} 环境变量；"
                "若不想调用在线模型，请把 llm.provider 设为 extractive"
            )
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": self.cfg.get("temperature", 0.0),
            "max_tokens": self.cfg.get("max_tokens", 1200),
        }
        req = urllib.request.Request(
            self.cfg["base_url"].rstrip("/") + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.get("timeout_s", 60)) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise LLMError(f"LLM HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")
        except Exception as e:
            raise LLMError(f"LLM 调用失败: {e}")
        try:
            return data["choices"][0]["message"]["content"].strip()
        except Exception:
            raise LLMError(f"LLM 返回结构异常: {json.dumps(data, ensure_ascii=False)[:300]}")


# ---------------- 离线抽取式生成 ----------------
def _quote(e: Evidence, n: int = 160) -> str:
    t = (e.text or "").strip().replace("\n", " ")
    return (t[:n] + "…") if len(t) > n else t


def build_citations(items: list[Evidence]) -> list[dict]:
    out = []
    for e in items:
        out.append({
            "chunk_id": e.chunk_id,
            "doc_id": e.doc_id,
            "title": e.title,
            "document_number": e.document_number,
            "article_no": e.article_no,
            "department": e.department,
            "quality_level": e.quality_level,
            "version_status": e.version_status,
            "score": e.score,
            "coverage": round(e.coverage, 3),
            "frag_hit": round(e.frag_hit, 3),
            "main_cover": round(e.main_cover, 3),
            "quote": _quote(e),
            "source_url": e.source_url,
        })
    return out


def extractive_answer(query: str, level: str, reason: str,
                      supporting: list[Evidence], weak: list[Evidence],
                      conflicts: list[dict], warnings: list[str],
                      plan_notes: list[str]) -> str:
    lines: list[str] = [f"证据状态：{level}"]
    notes = list(warnings)

    if level == "D":
        lines.append("结论：知识库中未找到与该问题相关的制度依据，因此不作答。")
        lines.append("依据：无。")
        lines.append("备注：知识库未覆盖此项；请以发文单位正式解释为准，不要依据本回答行动。")
        return "\n".join(lines)

    if level == "C":
        e = supporting[0]
        lines.append("结论：知识库中能确认存在该制度，但其正文未从公开来源获取，因此无法回答其具体条款。")
        lines.append(f"依据：《{e.title}》" + (f"（{e.document_number}）" if e.document_number else "")
                     + f"（{e.department}，{e.chunk_id}）")
        lines.append("备注：仅可确认制度存在，不得推断其条款内容；建议向发文单位索取正式文本。")
        return "\n".join(lines)

    if level == "E":
        lines.append("结论：检索到同一制度的多份版本，且没有明确的替代关系，无法确定哪一份为现行依据。")
        lines.append("依据：")
        for c in conflicts[:3]:
            a, b = c["a"], c["b"]
            lines.append(f"- 《{a['title']}》（{a['number'] or '无文号'}，{a['year'] or '年份未标注'}，{a['doc_id']}）")
            lines.append(f"- 《{b['title']}》（{b['number'] or '无文号'}，{b['year'] or '年份未标注'}，{b['doc_id']}）")
        lines.append("备注：需人工核对文号与发布日期；本回答不给出确定性结论。")
        return "\n".join(lines)

    # A / B
    head = ("结论：依据知识库检索到的制度文本，相关依据如下。"
            if level == "A" else
            "结论：知识库中仅检索到不完整的制度文本（或匹配强度有限），以下依据可信度较低，仅供参考。")
    lines.append(head)
    lines.append("依据：")
    for e in supporting[:5]:
        tag = f"《{e.title}》" + (f"（{e.document_number}）" if e.document_number else "")
        loc = f" {e.article_no}" if e.article_no else ""
        stale = "【已失效版本】" if e.version_status == VS_SUPERSEDED else ""
        qual = "【仅见部分条款】" if e.quality_level != "full" and e.quality_level != QUALITY_TITLE_ONLY else ""
        lines.append(f"- {stale}{qual}{tag}{loc}（{e.department}·{e.chunk_id}·score={e.score}）")
        lines.append(f"  「{_quote(e, 260)}」")
    if weak and level == "A":
        lines.append("其他相关线索：")
        for e in weak[:3]:
            lines.append(f"- 《{e.title}》（{e.chunk_id}·score={e.score}）「{_quote(e, 90)}」")

    if level == "B":
        notes.append("引用时须声明「仅见部分条款」或「匹配强度有限」")
    if any(e.version_status == VS_SUPERSEDED for e in supporting):
        notes.append("含已失效版本，不得作为现行政策依据")
    if plan_notes:
        notes.append("查询理解：" + "；".join(plan_notes))
    lines.append("备注：" + ("；".join(notes) if notes else "无"))
    return "\n".join(lines)


def render_llm_user(query: str, plan_notes: list[str], level: str, reason: str,
                    evidence: list[Evidence]) -> str:
    block = render_evidence_block([{
        "chunk_id": e.chunk_id, "title": e.title, "document_number": e.document_number,
        "article_no": e.article_no, "department": e.department,
        "quality_level": e.quality_level, "version_status": e.version_status,
        "text": e.text,
    } for e in evidence])
    return USER_TEMPLATE.format(
        query=query, plan_notes="；".join(plan_notes) or "无",
        level=level, level_reason=reason, evidence_block=block,
    )


def get_system_prompt() -> str:
    return SYSTEM_BASE
