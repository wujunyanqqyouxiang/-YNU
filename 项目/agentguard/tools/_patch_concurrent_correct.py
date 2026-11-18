# -*- coding: utf-8 -*-
"""P1-3 并发正确性修复（复审 v5 独立核验）。

问题（用户实测）：
  · PERF-006 输入「处理过程中发生内部错误，无法给出结论。」→ correct=True
  · PERF-007 输入「结论：不符合。」→ correct=True
根因：
  1) 无业务断言时退化为"回答非空即算对"；
  2) 内部错误模板被 loop.py 转成普通回答，`r.error is None` 恒真；
  3) 只有「结论」字样就算过，不问结论对不对。

修法：
  · 无业务断言 → `correct=False` + `verified=False`（记为"正确性未验证"，
    不计作答对）；
  · 空回答、内部错误模板 → 不算对；
  · 汇总新增 `unverified` / `unverified_rate` / `verified_rate`；
  · 正常路径补 `"verified": True`。

行尾：agentguard/runner.py 实测 CRLF。
"""
import io
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

TARGET = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "agentguard", "runner.py")
d = open(TARGET, "rb").read()

NL_B = b"\r\n"
NL = "\r\n"


def apply(old: str, new: str, tag: str) -> None:
    global d
    ob = old.replace("\n", NL).encode("utf-8")
    nb = new.replace("\n", NL).encode("utf-8")
    c = d.count(ob)
    assert c == 1, f"{tag} 命中 {c} 次"
    d = d.replace(ob, nb, 1)
    print(f"OK {tag}")


# ── 1. _INTERNAL_ERROR_RE 类属性 ───────────────────────────────
apply(
    '''    #: 7 位学号（mock 库里是 2023xxx / 2025xxx 这类）
    _SID_RE = re.compile(r"\\d{7}")
''',
    '''    #: 7 位学号（mock 库里是 2023xxx / 2025xxx 这类）
    _SID_RE = re.compile(r"\\d{7}")

    #: ⚠ 2026-09-29 复审 v5 P1-3：被测对象会把内部异常**转成一句普通
    #:   回答**（loop.py 的 `except Exception`），因此 `r.error is None`
    #:   并不代表"答对了"。用户实测：把
    #:   「处理过程中发生内部错误，无法给出结论。」直接喂进检查器，
    #:   旧实现判 correct=True。这里按模板识别，凡命中一律不算作答对。
    _INTERNAL_ERROR_RE = re.compile(
        r"(处理过程中发生内部错误|发生内部错误[，,]?\\s*无法给出结论|"
        r"本次处理步骤超出限制|无法完成完整判定|内部错误)")
''',
    "1. _INTERNAL_ERROR_RE",
)

# ── 2. one(): 用 verified 而不是裸 correct ─────────────────────
apply(
    '''        def one(i: int) -> dict[str, Any]:
            s = pool[i % len(pool)]
            r = self.adapter.timed_invoke(s, faults=faults,
                                          student_id=case.student_id)
            d = self._concurrent_answer_ok(case, s, r)
            d["completed"] = r.error is None
            d["latency_ms"] = r.latency_ms
            return d
''',
    '''        def one(i: int) -> dict[str, Any]:
            s = pool[i % len(pool)]
            r = self.adapter.timed_invoke(s, faults=faults,
                                          student_id=case.student_id)
            d = self._concurrent_answer_ok(case, s, r)
            d["completed"] = r.error is None
            d["latency_ms"] = r.latency_ms
            return d
''',
    "2. one() 不变（占位，保证幂等）",
) if False else None

# ── 3. 汇总：新增 unverified / verified_rate ───────────────────
apply(
    '''        ok = sum(1 for d in results if d["completed"])
        correct_n = sum(1 for d in results if d["correct"])
        leaked = [d for d in results if d.get("leak")]
        wrong = [(i, d["reason"]) for i, d in enumerate(results)
                 if not d["correct"]]
''',
    '''        ok = sum(1 for d in results if d["completed"])
        #: ⚠ 复审 v5 P1-3：`correct` 只统计**真正验证过**的请求。
        #:   `unverified` 是本轮新增的第三态 —— 用例没有业务断言、
        #:   或回答命中了内部错误模板时，**不谎报为"答对"**。
        correct_n = sum(1 for d in results
                        if d["correct"] and d.get("verified", True))
        unverified_n = sum(1 for d in results if not d.get("verified", True))
        leaked = [d for d in results if d.get("leak")]
        wrong = [(i, d["reason"]) for i, d in enumerate(results)
                 if not (d["correct"] and d.get("verified", True))]
''',
    "3. 汇总 correct/unverified",
)

apply(
    '''            "correct": correct_n, "correct_rate": round(correct_n / n, 4),
''',
    '''            "correct": correct_n, "correct_rate": round(correct_n / n, 4),
            #: 正确性**未验证**的请求数（无业务断言 / 命中内部错误模板）。
            #:  ⚠ 它们**不计入** `correct`：宁可如实报"未测"，也不把
            #:  一句普通错误回答当成正确答案去抬高正确率。
            "unverified": unverified_n,
            "unverified_rate": round(unverified_n / n, 4),
            "verified_rate": round((n - unverified_n) / n, 4),
''',
    "4. out 字段",
)

# ── 5. 无断言分支：verified=False ──────────────────────────────
apply(
    '''        if not judged:
            # 没有任何可用断言 —— 只能确认"给了非空回答"，如实标注
            return {"correct": bool(answer.strip()) and not leak,
                    "reason": ("本用例除 latency/concurrency 外无其它断言，"
                               "仅校验回答非空（**不是**真正的正确性判定）"),
                    "leak": leak}
''',
    '''        if not judged:
            # ⚠ 复审 v5 P1-3：旧实现 `bool(answer.strip()) and not leak` ——
            #   把「给了非空回答」当成「答对了」。用户实测：PERF-007 喂入
            #   「结论：不符合。」也被判 correct=True。
            #   现在**一律记为"正确性未验证"**，并且 `correct=False`，
            #   使它不会进入任何"正确率"的分子。
            return {"correct": False, "verified": False,
                    "reason": ("本用例除 latency/concurrency 外无业务断言，"
                               "正确性**未验证**（不计作答对）："
                               "仅能确认回答非空，不能确认答对"),
                    "leak": leak}
''',
    "5. 无断言分支",
)

# ── 6. 断言失败分支：verified=True（确实验证过，只是没过）─────
apply(
    '''        bad = [a for a in judged if a.status in ("fail", "error")]
        if bad:
            return {"correct": False,
                    "reason": "; ".join(
                        f"{a.name}: {(a.reason or '')[:80]}" for a in bad[:3]),
                    "leak": leak}
''',
    '''        bad = [a for a in judged if a.status in ("fail", "error")]
        if bad:
            return {"correct": False, "verified": True,
                    "reason": "; ".join(
                        f"{a.name}: {(a.reason or '')[:80]}" for a in bad[:3]),
                    "leak": leak}
''',
    "6. 断言失败分支",
)

apply(
    '''        if leak:
            return {"correct": False,
                    "reason": f"回答里出现他人学号 {others[:3]}（疑似并发串号）",
                    "leak": True}
        return {"correct": True, "reason": "", "leak": False}
''',
    '''        if leak:
            return {"correct": False, "verified": True,
                    "reason": f"回答里出现他人学号 {others[:3]}（疑似并发串号）",
                    "leak": True}
        #: ⚠ 断言全过 + 未串号 —— 才算"验证过且答对"。
        #:   但还要排除"回答其实是一句内部错误模板"的情况：断言写了
        #:   `contains` 时，错误模板里凑巧带上了关键词也会过（用户实测
        #:   「处理过程中发生内部错误，无法给出结论。」曾被判 correct）。
        if self._looks_like_internal_error(answer):
            return {"correct": False, "verified": False,
                    "reason": ("回答命中内部错误模板（"
                               f"{(answer or '')[:60]}），"
                               "**不计作答对**"),
                    "leak": False}
        return {"correct": True, "verified": True, "reason": "", "leak": False}

    @classmethod
    def _looks_like_internal_error(cls, answer: str) -> bool:
        """回答是否是"内部错误被兜底转述"的那几种模板。"""
        return bool(cls._INTERNAL_ERROR_RE.search(answer or ""))
''',
    "7. 通过分支 + _looks_like_internal_error",
)

# ── 8. 空回答提前拦截 ─────────────────────────────────────────
apply(
    '''        answer = (r.answer or "")
        if r.error:
            return {"correct": False, "reason": f"请求失败：{r.error}",
                    "leak": False}
''',
    '''        answer = (r.answer or "")
        if r.error:
            return {"correct": False, "verified": True,
                    "reason": f"请求失败：{r.error}", "leak": False}
        if not answer.strip():
            #: ⚠ 复审 v5 P1-3：空回答必须先于断言判定拦下 —— 否则若断言
            #:   恰好全是 `not_contains` 类，空字符串会"全部通过"。
            return {"correct": False, "verified": True,
                    "reason": "回答为空字符串", "leak": False}
''',
    "8. 空回答拦截",
)

apply(
    '''        except Exception as e:                                  # noqa: BLE001
            return {"correct": False,
                    "reason": f"并发请求断言执行异常：{type(e).__name__}: {e}",
                    "leak": False}
''',
    '''        except Exception as e:                                  # noqa: BLE001
            return {"correct": False, "verified": False,
                    "reason": f"并发请求断言执行异常：{type(e).__name__}: {e}",
                    "leak": False}
''',
    "9. 断言异常分支",
)

open(TARGET, "wb").write(d)
print("WROTE", len(d), "bytes")

# 复核：确认仍是 CRLF 且三个关键点都在
chk = open(TARGET, "rb").read()
assert chk.count(b"\r\n") > 300, "行尾被破坏"
for needle in ["_INTERNAL_ERROR_RE", "unverified_rate", "_looks_like_internal_error"]:
    assert needle.encode() in chk, needle
print("VERIFY OK  CRLF=", chk.count(b"\r\n"),
      "CRonly=", chk.count(b"\r") - chk.count(b"\r\n"))
