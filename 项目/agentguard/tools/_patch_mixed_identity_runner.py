# -*- coding: utf-8 -*-
"""P1-3 补丁 3：runner 按"每个任务自己的身份与预期"判定。

把 `_run_concurrent` 的轮转表从 `list[str]` 升级为 `list[dict]`，
每项携带 `session` / `student_id` / `expect_overrides`：
  · 请求发出去时用**该任务自己的** student_id；
  · 判定时用**该任务自己的**断言（而不是整条 case 的 expect）；
  · 串号检测用 `expected_sid`（该任务的期望身份），于是
    "不带学号的成绩串用"也能被抓到 —— 只要它的身份与请求身份不符。

行尾：agentguard/runner.py 实测 CRLF。
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = os.path.join(ROOT, "agentguard", "runner.py")
d = open(p, "rb").read()
NL = "\r\n"


def apply(old: str, new: str, tag: str) -> None:
    global d
    ob = old.replace("\n", NL).encode("utf-8")
    nb = new.replace("\n", NL).encode("utf-8")
    if nb in d and ob not in d:
        print(f"  = {tag} 已应用，跳过")
        return
    c = d.count(ob)
    assert c == 1, f"{tag} 命中 {c} 次"
    d = d.replace(ob, nb, 1)
    print(f"  OK {tag}")


# ── 1. 轮转表升级 ─────────────────────────────────────────────
apply(
    '''        spec = case.expect.concurrency
        n = int(spec.n or 5)
        #: 轮转表：混合负载时按 i % len(mix) 取问句，否则一律用本用例的 session
        mix = [s for s in (spec.task_mix or []) if str(s).strip()]
        pool = mix or [session]
''',
    '''        spec = case.expect.concurrency
        n = int(spec.n or 5)
        #: 轮转表：混合负载时按 i % len(pool) 取任务，否则用本用例自身。
        #: ⚠ 复审 v5 P1-3：每一项现在是**任务描述**（而非裸字符串），
        #:   自带 session / student_id / 断言 —— 见下方 `_normalize_task`。
        pool = _normalize_mix(spec.task_mix) if spec.task_mix else [
            {"session": list(session), "student_id": None,
             "expect_overrides": {}, "label": "case"}]
''',
    "1. 轮转表升级",
)

# ── 2. one() 用逐任务身份与预期 ────────────────────────────────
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
            t = pool[i % len(pool)]
            s = t["session"]
            #: ⚠ 逐任务身份：混合负载里"资格判定"这一路必须带学号，
            #:   而"校情查询"那一路不该带 —— 旧实现一律用 case.student_id，
            #:   导致所有请求都是同一个学生，串号检测完全失效。
            sid = t.get("student_id") or case.student_id
            r = self.adapter.timed_invoke(s, faults=faults, student_id=sid)
            d = self._concurrent_answer_ok(case, s, r, task=t)
            d["completed"] = r.error is None
            d["latency_ms"] = r.latency_ms
            d["task_label"] = t.get("label") or ""
            return d
''',
    "2. one() 逐任务",
)

# ── 3. 汇总：逐任务正确率 + 未验证任务清单 ─────────────────────
apply(
    '''            "mixed_tasks": len(mix) if mix else 0,
''',
    '''            "mixed_tasks": len(pool) if spec.task_mix else 0,
            #: 逐任务的正确率（能回答"是哪一路在错"，而不只是一个总率）。
            "per_task": _per_task_stats(results),
''',
    "3. per_task 统计",
)

apply(
    '''        if wrong:
            out["wrong_samples"] = [
                {"i": i, "reason": (w or "")[:200]} for i, w in wrong[:5]]
''',
    '''        #: ⚠ 若有任务**完全没有业务断言**，正确率对它没有意义 ——
        #:   如实标注，避免把"未测"读成"通过"（复审 v5 P1-3）。
        unasserted = sorted({d.get("task_label") or "" for d in results
                             if not d.get("verified", True)
                             and "无业务断言" in (d.get("reason") or "")})
        if unasserted:
            out["tasks_without_business_assertion"] = [
                x for x in unasserted if x]
        if wrong:
            out["wrong_samples"] = [
                {"i": i, "reason": (w or "")[:200]} for i, w in wrong[:5]]
''',
    "4. 未断言任务清单",
)

# ── 4. _concurrent_answer_ok 签名与逐任务断言 ─────────────────
apply(
    '''    def _concurrent_answer_ok(self, case: Case, session: list[str],
                              r: Any) -> dict[str, Any]:
''',
    '''    def _concurrent_answer_ok(self, case: Case, session: list[str],
                              r: Any, task: dict[str, Any] | None = None,
                              ) -> dict[str, Any]:
''',
    "5. 签名",
)

apply(
    '''        expect = case.expect.model_copy(deep=True)
        expect.max_latency_ms = None     # type: ignore[assignment]
        expect.concurrency = None        # type: ignore[assignment]
''',
    '''        expect = case.expect.model_copy(deep=True)
        expect.max_latency_ms = None     # type: ignore[assignment]
        expect.concurrency = None        # type: ignore[assignment]
        #: ⚠ 逐任务断言覆盖（复审 v5 P1-3）：混合负载里三种任务的预期
        #:   本来就不同（问奖励标准 / 问能否申请 / 问开放时间），
        #:   共用 case.expect 等于用一把尺子量三件事。
        _ov = (task or {}).get("expect_overrides") or {}
        for _k, _v in _ov.items():
            setattr(expect, _k, list(_v))
        #: 本任务的 `has_assertion` 标记：若任务没给断言，即使 case 有断言
        #: 也不该拿 case 的断言去判它（那会把另一路的标准套到这一路上）。
        _task_asserted = bool(getattr(task or {}, "get", lambda *_: None)(
            "expect_overrides")) if task else True
''',
    "6. 逐任务断言覆盖",
)

# ── 5. 串号检测用"该任务的期望身份" ────────────────────────────
apply(
    '''        judged = [a for a in results if a.status != "skipped"]
        # 串号检查（**先于**正确性结论：一旦串号，无论断言过没过都不算对）
        leak = False
        own = {str(case.student_id or "").strip()}
        found = {m.group(0) for m in self._SID_RE.finditer(answer)}
        others = sorted(found - own)
        if case.student_id and others:
            leak = True
''',
    '''        judged = [a for a in results if a.status != "skipped"]
        # 串号检查（**先于**正确性结论：一旦串号，无论断言过没过都不算对）
        #
        #: ⚠ 复审 v5 P1-3：原来 `own = {case.student_id}` —— 混合负载里
        #:   所有请求都是同一个 case.student_id，`others` 恒为空，
        #:   串号永远查不出来（尤其"不带学号的成绩串用"）。
        #:   现在用**该任务自己的期望身份**：任务没声明身份时，才退回
        #:   case.student_id；两个都没有则该请求不做串号判定（如实标注）。
        expected_sid = str(
            (task or {}).get("student_id") or case.student_id or "").strip()
        leak = False
        others: list[str] = []
        if expected_sid:
            own = {expected_sid}
            found = {m.group(0) for m in self._SID_RE.finditer(answer)}
            others = sorted(found - own)
            if others:
                leak = True
''',
    "7. 串号检测逐任务身份",
)

# ── 6. 无断言分支：逐任务无断言也要如实标注 ────────────────────
apply(
    '''        if not judged:
            # ⚠ 复审 v5 P1-3：旧实现 `bool(answer.strip()) and not leak` ——
''',
    '''        if not judged or not _task_asserted:
            # ⚠ 复审 v5 P1-3：旧实现 `bool(answer.strip()) and not leak` ——
''',
    "8. 无断言分支条件",
)

apply(
    '''            return {"correct": False, "verified": False,
                    "reason": ("本用例除 latency/concurrency 外无业务断言，"
                               "正确性**未验证**（不计作答对）："
                               "仅能确认回答非空，不能确认答对"),
                    "leak": leak}
''',
    '''            return {"correct": False, "verified": False,
                    "reason": ("本（子）任务除 latency/concurrency 外"
                               "无业务断言，正确性**未验证**（不计作答对）："
                               "仅能确认回答非空，不能确认答对"),
                    "leak": leak}
''',
    "9. 无断言 reason 措辞",
)

# ── 7. 新增模块级辅助函数 ─────────────────────────────────────
apply(
    '''def _percentiles(sorted_lats: list[int]) -> dict[str, int]:
''',
    '''def _normalize_mix(task_mix: list[Any]) -> list[dict[str, Any]]:
    """把 `task_mix` 归一成逐任务描述。

    支持：
      · `"一句问句"`            → {session:[句], student_id:None, 无断言}
      · `{session:[...], ...}`  → 原样（补 label）

    ⚠ 为什么必须归一：`task_mix` 的元素可能是 `str` 或 `MixedTask`，
      而 runner 需要统一访问 `session` / `student_id` / `expect_overrides`。
    """
    out: list[dict[str, Any]] = []
    for i, item in enumerate(task_mix or []):
        if isinstance(item, str):
            if not item.strip():
                continue
            out.append({"session": [item], "student_id": None,
                        "expect_overrides": {},
                        "label": f"task{i}"})
            continue
        sess = list(getattr(item, "session", []) or [])
        if not sess and isinstance(item, dict):
            sess = list(item.get("session") or [])
        sess = [s for s in sess if str(s).strip()]
        if not sess:
            continue
        if hasattr(item, "as_expect_overrides"):
            sid = getattr(item, "student_id", None)
            ov = item.as_expect_overrides()
        else:
            sid = (item or {}).get("student_id")
            ov = {k: list((item or {}).get(k) or [])
                  for k in ("contains", "conclusion_contains", "not_contains")
                  if (item or {}).get(k)}
        label = (sid or f"task{i}") if sid else f"task{i}"
        out.append({"session": sess, "student_id": sid,
                    "expect_overrides": ov, "label": str(label)})
    return out


def _per_task_stats(results: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """按任务标签汇总"提交数 / 已验证对 / 未验证 / 串号"。"""
    stats: dict[str, dict[str, int]] = {}
    for d in results:
        k = str(d.get("task_label") or "")
        s = stats.setdefault(
            k, {"n": 0, "correct": 0, "unverified": 0, "leak": 0})
        s["n"] += 1
        if d.get("correct") and d.get("verified", True):
            s["correct"] += 1
        if not d.get("verified", True):
            s["unverified"] += 1
        if d.get("leak"):
            s["leak"] += 1
    return stats


def _percentiles(vals: list[int]) -> dict[str, int]:
''',
    "10. 辅助函数",
)

open(p, "wb").write(d)
n1 = d.count(b"\r\n")
n2 = d.count(b"\r")
print(f"WROTE {len(d)} bytes  CRLF={n1} CRonly={n2 - n1}")
assert n2 == n1, "行尾被破坏"
