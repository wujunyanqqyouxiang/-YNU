#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge/judge.py · LLM-as-Judge（六道保险）

docs/02 §4 的六道保险，逐条对应：
  ① 结构化输出 {score, reason, evidence}   → parse_judge_json
  ② temperature = 0                        → client 配置
  ③ repeat K 次 → 众数占比 = 自一致性        → Judge.evaluate
  ④ 人工标注 30 条 → Cohen's κ              → kappa.py
  ⑤ 缓存 (case_id, response_hash, rubric_hash) → DiskCache
  ⑥ 不向裁判暴露"这是被测系统"               → _blind_prompt

**降级纪律（不得伪造）**：
  无 API Key → judge 断言 status=skipped，报告里写"自一致性=未测 / κ=未测"。
  skipped **不计入通过率分母**，也不会被当成通过。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from ..assertions.base import AssertionContext
from ..models import AssertionResult
from .client import LLMClient, parse_judge_json, stable_hash

_ROOT = Path(__file__).resolve().parents[2]      # agentguard/

#: ⚠ 2026-10-05 硬核复审 P1：**评审协议版本**。
#:   缓存键必须包含它 —— 否则改了 prompt / 评分口径之后，
#:   旧缓存仍会被命中，等于"改了裁判但没生效"，且报告上完全看不出来。
#:   改 prompt、改 `_user_prompt` 结构、改评分标度，都必须 +1。
JUDGE_PROTOCOL_VERSION = 2


class DiskCache:
    """保险 5：判定结果缓存。键 = (case_id, response_hash, rubric_hash)。"""

    def __init__(self, directory: str | None, enabled: bool = True) -> None:
        self.enabled = enabled and bool(directory)
        self.dir = (_ROOT / directory) if (self.enabled and directory) else None
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        assert self.dir is not None
        return self.dir / f"{key}.json"

    def get(self, key: str) -> Any | None:
        if not self.enabled or self.dir is None:
            return None
        p = self._path(key)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:                                       # noqa: BLE001
            return None

    def set(self, key: str, value: Any) -> None:
        if not self.enabled or self.dir is None:
            return
        try:
            self._path(key).write_text(
                json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:                                       # noqa: BLE001
            pass


class Judge:
    """大模型裁判。"""

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        c = dict(cfg or {})
        self.cfg = c
        self.client = LLMClient(c)
        self.repeat = int(c.get("repeat", 3))
        self.score_min = int(c.get("score_min", 1))
        self.score_max = int(c.get("score_max", 5))
        self.blind = bool(c.get("blind_prompt", True))
        cache_cfg = c.get("cache") or {}
        self.cache = DiskCache(cache_cfg.get("dir"), bool(cache_cfg.get("enabled", True)))
        # 统计
        self.stats: dict[str, Any] = {
            "calls": 0, "cache_hits": 0, "parse_failures": 0, "errors": 0,
            "self_consistency_samples": [],
        }

    # ── 保险 6：不暴露被测系统身份 ──────────────────────────────
    @property
    def available(self) -> bool:
        return self.client.is_ready()

    @property
    def last_error(self) -> str | None:
        return self.client.last_error

    def _system_prompt(self) -> str:
        return (
            "你是一个严格的文本质量评审员。\n"
            "你会看到一段【评分标准】、一段【对话背景】（可能为空）"
            "和一段【待评审文本】。\n"
            "请只依据评分标准给【待评审文本】打分。\n"
            "若评分标准涉及**跨轮一致性**（例如要求这一轮的解释/结论与"
            "上一轮一致），必须对照【对话背景】里前几轮的回答来判定；"
            "对话背景里没给到的轮次，就判该项**无法确认**并在 reason 里写明，"
            "不要凭推测打分。\n"
            "【对话背景】只用来理解上下文，**不是**被评审对象 —— 不要对它打分。"
            "\n"
            "必须只输出一个 JSON 对象，不要有任何其它文字：\n"
            '{"score": <整数>,"reason": "<不超过80字的理由>",'
            '"evidence": "<从原文摘取的关键依据>"}\n'
            f"score 取值 {self.score_min}-{self.score_max}。"
        )

    def _user_prompt(self, rubric: str, answer: str,
                     conversation: list[dict[str, str]] | None = None,
                     *, turns: list[str] | None = None,
                     tool_facts: list[dict[str, Any]] | None = None,
                     missing_turns: list[int] | None = None) -> str:
        # blind：不出现"被测/测试/被测系统/评分卡"等字样，只给 rubric 与文本
        #
        # ⚠ 2026-09-28 补【对话背景】（复审 P1-2）：
        #   旧版只把**最后一轮**回答塞给裁判。于是 TC-MEM-002 那种
        #   「第二轮的结论要与第一轮一致」的 rubric 根本没有判定依据 ——
        #   原始失败理由写的就是"未给出第一轮结论，无法判断第二轮解释是否与
        #   第一轮结论一致"。那不是被测对象的错，是**我们没把材料给全**。
        #
        # ⚠ 2026-09-29 复审 v5 P2-5 再补三处：
        #   ① **单轮问题也要送进裁判**：旧版 `len(conversation) > 1` 才加
        #      对话背景，于是单轮用例的问题**从不进入评审材料** ——
        #      裁判只看到回答，看不到"这是在回答什么"。
        #   ② **工具事实要进评审材料**：EDGE-005 里 query_assessment 明明
        #      成功返回 composite_score=80.0，裁判却因看不到工具证据判其编造。
        #   ③ **缺失轮次如实标注**：不补造、不静默（见 `conversation()`）。
        parts = [f"【评分标准】\n{rubric.strip()}"]

        conv = list(conversation or [])
        if not conv and turns:
            #: 兜底：适配器没给逐轮回答时，至少把用户输入呈现出来。
            conv = [{"user": t, "assistant": ""} for t in turns]

        if conv:
            lines = []
            for i, t in enumerate(conv, 1):
                u = (t.get("user") or "").strip()
                a = (t.get("assistant") or "").strip()
                if i in (missing_turns or []):
                    a = "（本轮回答缺失，未记录）"
                if u:
                    lines.append(f"第 {i} 轮 用户：{u}")
                if a:
                    lines.append(f"第 {i} 轮 助手：{a}")
            if len(conv) == 1:
                parts.append("【用户问题】（本用例为单轮）\n" + "\n".join(lines))
            else:
                parts.append(
                    "【对话背景】（完整问答；最后一轮即**待评审文本**，"
                    "其余供对照，**不评分**）\n" + "\n".join(lines))

        if tool_facts:
            tl = []
            for f in tool_facts[:12]:
                nm = f.get("tool") or "?"
                if f.get("error"):
                    tl.append(f"- {nm} → **失败**：{str(f['error'])[:200]}")
                else:
                    tl.append(f"- {nm} → {json.dumps(f.get('result'), ensure_ascii=False)[:400]}")
            parts.append(
                "【工具调用结果】（系统**实际**查到的数据，供核对"
                "「回答里的数字是查出来的还是编的」，**不评分**）\n"
                + "\n".join(tl))

        parts.append(f"【待评审文本】\n{(answer or '').strip()}")
        if missing_turns:
            parts.append(
                "【材料完整性提示】第 "
                + "、".join(str(i) for i in missing_turns)
                + " 轮的助手回答**未被记录**，凡需依据这些轮次作答的判断，"
                "应视为**证据不足**，不得据此认定回答正确。")
        return "\n\n".join(parts) + "\n\n请输出 JSON。"

    # ── 主入口 ────────────────────────────────────────────────
    def evaluate(self, ctx: AssertionContext, spec: Any) -> list[AssertionResult]:
        """跑一次 judge 断言（含 repeat 与自一致性）。"""
        rubric = spec.rubric
        min_score = int(spec.min_score)
        repeat = int(spec.repeat or self.repeat)

        # ── 先把**完整评审请求**渲染出来，再拿它算缓存键 ──────────
        #
        # ⚠ 2026-10-05 硬核复审 P1：旧实现**先查缓存、后算请求**，
        #   而缓存键只覆盖了 (case_id, answer, rubric, min_score, repeat,
        #   对话背景, 用户输入) —— **工具事实、system prompt、模型配置
        #   全都不在键里**。
        #   用户实测：同一问题、同一回答、同一 rubric，只把工具返回的
        #   综测成绩从 80 改成 60，第二次**直接命中缓存**，客户端只被
        #   调用 1 次，保存下来的 `judge_request` 里仍然是旧的 80。
        #   后果不是"少调一次 API"，而是**裁判基于错误的事实给出了
        #   沿用自另一份事实的评分** —— 证据与结论错位，且不可见。
        #
        #   修法：**缓存键 = 实际请求的哈希**。凡进了 prompt 的东西
        #   （对话背景、用户输入、工具事实、缺失轮次提示）自动进键，
        #   再加上 system prompt、模型/采样配置、协议版本。
        #   这样"改了什么"与"键变不变"天然同步，不会再漏。
        conv = ctx.conversation() if hasattr(ctx, "conversation") else []
        #: 裁判**实际收到的请求**全文。复审 P2-6 要求证据可核：
        #  报告里"回答原文"块全空时，至少还能从裁判请求里还原它看到了什么。
        #: ⚠ 复审 v5 P2-5（用户实测）：单轮问题、工具事实、缺失轮次
        #:   都要一并送入裁判 —— 否则"裁判看不到问题"和"裁判看不到工具
        #:   证据"会让它把正确答案判成编造（EDGE-005 实例）。
        missing_turns = list(getattr(ctx, "turn_answers_missing", []) or [])
        tool_facts = (ctx.tool_facts() if hasattr(ctx, "tool_facts") else [])
        request = self._user_prompt(
            rubric, ctx.answer, conv,
            turns=list(getattr(ctx, "turns", []) or []),
            tool_facts=tool_facts,
            missing_turns=missing_turns)
        system_prompt = self._system_prompt()
        key = stable_hash([
            "v", JUDGE_PROTOCOL_VERSION,
            "case", ctx.case_id,
            # 实际请求全文（含对话背景 / 用户输入 / 工具事实 / 缺失轮次提示）
            "req", stable_hash(request),
            "sys", stable_hash(system_prompt),
            # 模型与采样配置：换模型或改 temperature 必须失效旧缓存
            "model", self.client.model,
            "base_url", self.client.base_url,
            "temperature", self.client.temperature,
            "max_tokens", self.client.max_tokens,
            "scale", [self.score_min, self.score_max],
            "repeat", repeat, "min_score", min_score,
        ])
        cached = self.cache.get(key)
        if cached is not None:
            self.stats["cache_hits"] += 1
            return [AssertionResult(**a) for a in cached]

        scores: list[int] = []
        reasons: list[str] = []
        evidences: list[str] = []
        for _ in range(repeat):
            self.stats["calls"] += 1
            try:
                raw = self.client.chat(system_prompt, request)
            except Exception as e:                              # noqa: BLE001
                self.stats["errors"] += 1
                return [AssertionResult(
                    kind="judge", name="judge", status="error",
                    reason=f"裁判调用失败：{type(e).__name__}: {e}",
                    evidence={"judge_request": request,
                              "context_turns": len(conv)})]
            data = parse_judge_json(raw)
            if data is None:
                self.stats["parse_failures"] += 1
                continue
            scores.append(int(data["score"]))
            reasons.append(str(data.get("reason", "")))
            evidences.append(str(data.get("evidence", "")))

        if not scores:
            return [AssertionResult(
                kind="judge", name="judge", status="error",
                reason=f"{repeat} 次调用均无法解析为结构化 JSON")]

        cnt = Counter(scores)
        mode_score, mode_n = cnt.most_common(1)[0]
        consistency = mode_n / len(scores)
        self.stats["self_consistency_samples"].append(round(consistency, 4))

        passed = mode_score >= min_score
        out = [AssertionResult(
            kind="judge", name=f"judge≥{min_score}", passed=passed,
            status="pass" if passed else "fail",
            reason=(f"裁判打分（众数）={mode_score}，阈值 {min_score}；"
                    f"自一致性 {consistency:.2f}；各次得分 {scores}"),
            evidence={"scores": scores, "mode": mode_score,
                      "self_consistency": round(consistency, 4),
                      "reason": reasons[scores.index(mode_score)] if reasons else "",
                      "evidence_text": evidences[scores.index(mode_score)]
                      if evidences else "",
                      # 证据留存（复审 P2-6）：裁判看到的是什么，必须可核。
                      "judge_request": request,
                      "context_turns": len(conv)})]
        self.cache.set(key, [a.model_dump() for a in out])
        return out

    # ── 自一致性汇总 ──────────────────────────────────────────
    def self_consistency(self) -> float | None:
        s = self.stats["self_consistency_samples"]
        if not s:
            return None
        return round(sum(s) / len(s), 4)

    def summary(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "last_error": self.last_error if not self.available else None,
            "calls": self.stats["calls"],
            "cache_hits": self.stats["cache_hits"],
            "parse_failures": self.stats["parse_failures"],
            "errors": self.stats["errors"],
            "repeat": self.repeat,
            "self_consistency": self.self_consistency(),
            "self_consistency_target": self.cfg.get("self_consistency_target", 0.9),
        }
