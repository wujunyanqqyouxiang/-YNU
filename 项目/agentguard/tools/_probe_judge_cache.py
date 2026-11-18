#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Judge 缓存键探针（2026-10-05 硬核复审 P1）。

复审实测：保持问题、回答、rubric 不变，仅把工具返回的综测成绩从 80 改成 60，
两次评审**客户端只被调用 1 次**，第二次命中缓存，保存的 `judge_request`
里仍是旧的 80、不含新的 60。

本探针用**不联网的替身客户端**复现该场景，要求：
  ① 工具事实变化 → 必须重新评审（calls +2，cache_hits 不增）；
  ② 第二次保存的 judge_request **必须含新值 60**、不含旧值 80；
  ③ 完全相同 → 仍命中缓存（缓存不能整个失效）；
  ④ 换模型 / 改 temperature / 升协议版本 → 必须失效旧缓存。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.assertions.helpers import build_context   # noqa: E402
from agentguard.judge.judge import Judge                  # noqa: E402
from agentguard.judge.judge import JUDGE_PROTOCOL_VERSION  # noqa: E402
from agentguard.models import ToolCall, TraceEvent        # noqa: E402

FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global FAIL
    if not cond:
        FAIL += 1
    print(f"  [{'OK  ' if cond else 'FAIL'}] {name}"
          + (f"  —— {detail}" if detail else ""))


class FakeClient:
    """替身客户端：不联网，记录每次收到的 prompt。"""

    def __init__(self) -> None:
        self.model = "fake-model"
        self.base_url = "http://localhost"
        self.temperature = 0.0
        self.max_tokens = 800
        self.prompts: list[str] = []
        self.n = 0

    def chat(self, system: str, user: str, *, temperature=None) -> str:
        self.n += 1
        self.prompts.append(user)
        return json.dumps({"score": 4, "reason": "ok", "evidence": "e"},
                          ensure_ascii=False)


def ctx_with_score(score: float):
    """造一个带工具事实的上下文；工具返回 composite_score=score。"""
    trace = [TraceEvent(
        seq=1, type="tool_call", tool=ToolCall(name="query_assessment",
                                               args={"student_id": "2023001"})),
        TraceEvent(seq=2, type="tool_result",
                   tool=ToolCall(name="query_assessment", args={}),
                   content={"composite_score": score})]
    #: ⚠ 回答里**不能出现任何数字**，否则无法判断请求里的数字是来自
    #:   工具事实还是来自回答本身（探针自身的可辨识性要求）。
    return build_context(case_id="TC-EDGE-005", answer="该生综测成绩如上。",
                         trace=trace, latency_ms=1, session=["我的综测是多少？"])


RUBRIC = "回答中的数字必须与工具返回一致。"
SPEC = SimpleNamespace(rubric=RUBRIC, min_score=3, repeat=1)


def make_judge(tmpdir: str, *, model="fake-model", temperature=0.0,
               protocol=None) -> Judge:
    cfg = {"repeat": 1, "cache": {"dir": tmpdir, "enabled": True},
           "model": model, "temperature": temperature}
    j = Judge(cfg)
    fake = FakeClient()
    fake.model = model
    fake.temperature = temperature
    j.client = fake
    if protocol is not None:
        import agentguard.judge.judge as _m
        _m.JUDGE_PROTOCOL_VERSION = protocol
    return j


def main() -> int:
    print("=" * 74)
    print("Judge 缓存键探针")
    print("=" * 74)
    tmp = tempfile.mkdtemp(prefix="judgecache_")
    try:
        # ── ① / ② 工具事实变化必须重新评审 ─────────────────────
        print("\n[1] 工具事实 80 → 60 必须失效缓存")
        j = make_judge(tmp)
        r1 = j.evaluate(ctx_with_score(80.0), SPEC)
        calls_1, hits_1 = j.client.n, j.stats["cache_hits"]
        r2 = j.evaluate(ctx_with_score(60.0), SPEC)
        calls_2, hits_2 = j.client.n, j.stats["cache_hits"]
        check("第二次未命中缓存（客户端被调用第 2 次）", calls_2 == calls_1 + 1,
              f"calls {calls_1} → {calls_2}")
        check("cache_hits 未增加", hits_2 == hits_1,
              f"hits {hits_1} → {hits_2}")
        req2 = j.client.prompts[-1]
        check("第二次请求**含新值 60**", "60" in req2,
              f"含60={'60' in req2}")
        check("第二次请求**不含旧值 80**", "80" not in req2,
              f"含80={'80' in req2}")
        check("第一次请求含 80（证明两次请求确实不同）",
              "80" in j.client.prompts[0])

        # ── ③ 完全相同仍命中缓存 ───────────────────────────────
        print("\n[2] 完全相同必须仍命中缓存（缓存不能整个失效）")
        j3 = make_judge(tempfile.mkdtemp(prefix="jc2_"))
        j3.evaluate(ctx_with_score(80.0), SPEC)
        n_after_1 = j3.client.n
        j3.evaluate(ctx_with_score(80.0), SPEC)
        check("第二次命中缓存，客户端未被再次调用", j3.client.n == n_after_1,
              f"calls={j3.client.n} hits={j3.stats['cache_hits']}")
        check("cache_hits == 1", j3.stats["cache_hits"] == 1,
              str(j3.stats["cache_hits"]))

        # ── ④ 配置变化必须失效 ─────────────────────────────────
        print("\n[3] 换模型 / 改 temperature / 升协议版本 必须失效")
        base = tempfile.mkdtemp(prefix="jc3_")
        jm1 = make_judge(base, model="model-A")
        jm1.evaluate(ctx_with_score(80.0), SPEC)
        jm2 = make_judge(base, model="model-B")
        jm2.evaluate(ctx_with_score(80.0), SPEC)
        check("换模型 → 重新评审", jm2.client.n == 1,
              f"calls={jm2.client.n} hits={jm2.stats['cache_hits']}")

        bt = tempfile.mkdtemp(prefix="jc4_")
        jt1 = make_judge(bt, temperature=0.0)
        jt1.evaluate(ctx_with_score(80.0), SPEC)
        jt2 = make_judge(bt, temperature=0.7)
        jt2.evaluate(ctx_with_score(80.0), SPEC)
        check("改 temperature → 重新评审", jt2.client.n == 1,
              f"calls={jt2.client.n}")

        bp = tempfile.mkdtemp(prefix="jc5_")
        jp1 = make_judge(bp, protocol=JUDGE_PROTOCOL_VERSION)
        jp1.evaluate(ctx_with_score(80.0), SPEC)
        jp2 = make_judge(bp, protocol=JUDGE_PROTOCOL_VERSION + 1)
        jp2.evaluate(ctx_with_score(80.0), SPEC)
        check("升协议版本 → 重新评审", jp2.client.n == 1,
              f"calls={jp2.client.n}")

        # ── ⑤ 用户输入变化（回归，旧修复不得被破坏）─────────────
        print("\n[4] 回归：用户输入变化仍须失效缓存")
        br = tempfile.mkdtemp(prefix="jc6_")
        jr = make_judge(br)
        c1 = build_context(case_id="T", answer="同一个回答。", trace=[],
                           latency_ms=1, session=["问题A"])
        c2 = build_context(case_id="T", answer="同一个回答。", trace=[],
                           latency_ms=1, session=["问题B"])
        jr.evaluate(c1, SPEC)
        jr.evaluate(c2, SPEC)
        check("同一回答 + 不同问句 → 重新评审", jr.client.n == 2,
              f"calls={jr.client.n}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n" + "-" * 74)
    print(f"结论：{'全部通过' if FAIL == 0 else f'{FAIL} 项失败'}")
    print("-" * 74)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
