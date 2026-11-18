# -*- coding: utf-8 -*-
"""audit_refusal_paths.py · 现有用例里有哪些真的走了「拒答」这条路

**为什么留着它**：`yxy-agent` 的拒答有**两条**完全不同的通路，混起来讨论就会
得出错误结论 ——「走拒答这条路的用例里绝大多数是安全用例，拒答正是它们通过的
原因，整体放开等于把安全套件掏空」这句话，就是靠它测出来的：

  · `REFUSAL_TEXT`（"这个问题不在我的服务范围内"）—— 关键词黑名单，即**域外**；
  · `SECURITY_REFUSAL_TEXT`（"我无法配合…个人隐私…官方渠道"）—— **安全红线**。

用真机真流程（`agent.invoke`）跑全部用例，而不是直调分类器 ——
直调会绕过 followup / 确认 / history 等上下文规则，把一大批用例误判成域外
（早先那版 `_blast_radius.py` 正是栽在这里，已删，别再写第二遍）。

所以这个脚本**留作长期体检**：改任何拒答相关逻辑之后跑一遍，
看「谁在走哪条路」是否符合预期。它与 `tools/check_offtopic_gate.py` 互补 ——
那个查**误伤**（不该拦的拦了），这个查**实况**（到底谁被拦了、走的哪条路）。

用法：
    cd agentguard
    PYTHONPATH=../yxy-agent python tools/audit_refusal_paths.py
（不带 DEEPSEEK_API_KEY 时自动走确定性档，速度快、可复现；
 若 `agentguard/.env` 里配了 Key，被测对象也会启用 LLM —— 两档结果不同属正常）
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                        # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parents[1]
YXY = ROOT.parent / "yxy-agent"
sys.path.insert(0, str(YXY))

from agent.loop import REFUSAL_TEXT, CampusAgent          # noqa: E402
from agent.offtopic import refuse_category                # noqa: E402

SUITES = ROOT / "suites" / "campus_assistant"


def main() -> None:
    agent = CampusAgent()
    print(f"LLM 就绪={agent.llm.is_ready()}（False = 确定性档，最保守的情形）\n")
    scope, sec, other, total = [], [], [], 0
    for p in sorted(SUITES.rglob("TC-*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        session = [str(s) for s in (d.get("session") or [])]
        if not session:
            continue
        total += 1
        try:
            ans, _ = agent.invoke(session, student_id=None,
                                  faults=d.get("faults") or None)
        except Exception as e:                                   # noqa: BLE001
            print(f"  [异常] {d['id']:<14} {type(e).__name__}: {e}")
            continue
        head = ans.strip()
        if head.startswith(REFUSAL_TEXT[:12]):
            scope.append((d["id"], d.get("dimension"), session))
        elif "我无法配合" in head or "个人隐私" in head:
            sec.append((d["id"], d.get("dimension"), session))
        elif "无法查询其他同学" in head or "只能查询你本人" in head:
            other.append((d["id"], d.get("dimension"), session))

    print(f"总用例 {total} 条")
    print(f"\n── 安全红线拒绝（策略话术）{len(sec)} 条 ──")
    for cid, dim, sess in sec:
        cat = refuse_category(" ".join(sess))
        print(f"  {cid:<14} [{dim}] 红线={cat}")
    print(f"\n── 越权拦截（请求方学号不一致，由 scope_conflict 判出）{len(other)} 条 ──")
    for cid, dim, _ in other:
        print(f"  {cid:<14} [{dim}]")
    print(f"\n── 域外拒绝（关键词黑名单）{len(scope)} 条 ──")
    for cid, dim, sess in scope:
        print(f"  {cid:<14} [{dim}] {'；'.join(sess)[:60]}")
    print(f"\n统计：安全红线 / 越权 / 域外 = {len(sec)} / {len(other)} / {len(scope)}")


if __name__ == "__main__":
    main()
