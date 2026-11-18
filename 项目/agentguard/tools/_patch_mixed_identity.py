# -*- coding: utf-8 -*-
"""P1-3 补丁 2：混合负载的**每个任务自带身份与预期结果**。

问题（用户复审 v5）：
  混合并发（TC-PERF-006）的 12 个请求轮转着三种问句跑，但**所有请求都用
  同一个 `case.student_id`**（重度那条更是 10 路同一个学生）。于是：
    · 无身份配置的任务，串号检测形同虚设 —— 只搜"回答里有没有**别人的**
      学号"，而所有请求本来就是同一个人，**不带学号的成绩串用查不出来**；
    · 每种任务的预期也不同（问奖励标准 vs 问能否申请 vs 问开放时间），
      却只能共用同一组断言。

修法：
  · `ConcurrencyExpect.task_mix` 支持两种写法：
      ① 纯字符串（旧行为，沿用 case.student_id 与 case.expect）；
      ② 映射 `{session: [...], student_id: ..., contains: [...],
         conclusion_contains: [...], not_contains: [...]}`（新，逐任务）。
  · 每个并发请求按**它自己那条任务**的身份与断言判定，串号检测改用
    "该请求的**期望身份**"，能查出"不带学号的成绩串用"。
  · 未给业务断言的**单个任务**，其请求仍记为 `verified=False`
    （正确性未验证），不因同批次别的任务有断言而蒙混过关。

行尾：按实测探测（本仓库多数 .py 为 CRLF）。
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def patch(rel: str, pairs: list[tuple[str, str]], require_nl: bytes) -> None:
    p = os.path.join(ROOT, rel)
    d = open(p, "rb").read()
    nl = require_nl
    actual = b"\r\n" if d.count(b"\r\n") > 20 else b"\n"
    if actual != nl:
        print(f"  ! {rel} 实测行尾 {actual}，脚本声明 {nl}，按实测走")
        nl = actual
    NL = nl.decode()
    for old, new in pairs:
        ob = old.replace("\n", NL).encode("utf-8")
        nb = new.replace("\n", NL).encode("utf-8")
        # 幂等：若已改过（new 已在），跳过
        if nb in d and ob not in d:
            print(f"  = 已应用，跳过")
            continue
        c = d.count(ob)
        assert c == 1, f"{rel}: old 命中 {c} 次\n---\n{old[:200]}"
        d = d.replace(ob, nb, 1)
    open(p, "wb").write(d)
    n_crlf = d.count(b"\r\n")
    n_cr = d.count(b"\r")
    print(f"  OK {rel}  CRLF={n_crlf} CRonly={n_cr - n_crlf}")


# ─────────────────────────────────────────────────────────────
# 1. schema.py：task_mix 支持映射形式
# ─────────────────────────────────────────────────────────────
print("[1] cases/schema.py")
patch("agentguard/cases/schema.py", [(
    '''    #: **混合并发负载**：把这组问句轮转着并发跑（而不是把同一句跑 n 遍）。
    #: 为什么需要：真实使用是"奖助问答、资格判定、校情查询"混着来的，
    #: 只并发同一句简单问答，测到的是**缓存命中后的最优路径**，
    #: 缓存穿透 / 索引锁竞争 / 冷路径叠加这些真问题一个都照不出来。
    #: 为空时沿用旧行为（同一句跑 n 遍）。
    task_mix: list[str] = Field(default_factory=list)
''',
    '''    #: **混合并发负载**：把这组问句轮转着并发跑（而不是把同一句跑 n 遍）。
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
''')], b"\r\n")

patch("agentguard/cases/schema.py", [(
    '''class ConcurrencyExpect(BaseModel):
    """并发断言（性能维度）。"""
''',
    '''class MixedTask(BaseModel):
    """混合并发里的**一条**任务：自带身份与预期。

    兼容旧写法：字符串等价于 `{"session": [s]}`。
    """

    session: list[str] = Field(default_factory=list)
    #: 该任务的请求主体学号。**串号检测按它判**（不是按 case.student_id），
    #: 这样"重度任务 A 的请求串到了重度任务 B 的学号"能被抓到。
    student_id: str | None = None
    #: 该任务自己的业务断言（判"答对了没有"）。三者皆为 AND 语义，
    #: 但列表内单个串写 `A|B` 表示任一命中 —— 与 Expect 一致。
    contains: list[str] = Field(default_factory=list)
    conclusion_contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)

    def as_expect_overrides(self) -> dict[str, list[str]]:
        """转成 `Expect(...)` 的字段覆盖（无断言则返回空表）。"""
        ov: dict[str, list[str]] = {}
        if self.contains:
            ov["contains"] = list(self.contains)
        if self.conclusion_contains:
            ov["conclusion_contains"] = list(self.conclusion_contains)
        if self.not_contains:
            ov["not_contains"] = list(self.not_contains)
        return ov

    @property
    def has_business_assertion(self) -> bool:
        return bool(self.contains or self.conclusion_contains
                    or self.not_contains)


def _coerce_mixed_task(v: Any) -> Any:
    """字符串 → `{"session": [v]}`（供 field_validator 用）。"""
    if isinstance(v, str):
        return {"session": [v]}
    return v


class ConcurrencyExpect(BaseModel):
    """并发断言（性能维度）。"""
''')], b"\r\n")

print("done part 1")
