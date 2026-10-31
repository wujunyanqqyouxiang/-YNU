# -*- coding: utf-8 -*-
"""复现 UI 上报的两个问题：
  (a) 一打开就自动打开「条件自测」；
  (b) 「必须输入学号才有结果」。

本脚本只打后端 /v1/invoke，验证「不提供 student_id」时各种问法能否拿到结论。
用法（Git Bash）：
    cd yxy-agent
    PYTHONPATH=src python tools/probe_ui_verdict.py
"""
import json
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

BASE = "http://127.0.0.1:8100"

# 逐条覆盖用户在界面上可能触发的路径。
# 每条：(说明, 问句, 期望里「是否应当给出结论」)
CASES = [
    ("条件自测表单·全字段（前端 composeQuestion 的真实产物）",
     "我综测92分，我是本科生，在校学习已满2年，我已认定为一般困难，"
     "困难认定在有效期内，无重修，无欠费，我不是公费生，未获得其他奖助项目，"
     "能申请国家励志奖学金吗？"),
    ("条件自测表单·只填综测成绩",
     "我综测92分，能申请国家励志奖学金吗？"),
    ("条件自测表单·只填一项负面事实",
     "我综测92分，有欠费，能申请国家励志奖学金吗？"),
    ("侧栏「资格自测」卡片问句",
     "我综测79.5分，本科生，无重修，无欠费，已认定为一般困难，能申请国家励志奖学金吗？"),
    ("纯制度问题（快捷问句）", "申请条件有哪些？"),
    ("完全没说任何事实（应当反问，而不是编结论）", "我能申请国家励志奖学金吗？"),
    ("需要个人数据、但没给学号（应当提示补学号）", "我上学期的成绩怎么样？"),
]


def invoke(question: str) -> dict:
    # ⚠ 必须与前端 ui/index.html 完全一致：前端 history 是**纯字符串数组**
    #   （history.push(text)），所以 session 发的是 ["…"] 而不是
    #   [{"role":"user","content":"…"}]。写成对象数组会被 Pydantic 拒成 422，
    #   那是**探针自己的 bug**，不是服务缺陷（踩过一次）。
    body = json.dumps({"session": [question],
                       "student_id": None}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + "/v1/invoke", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    bad = 0
    for i, (label, q) in enumerate(CASES, 1):
        print(f"\n{'='*74}\n[{i}] {label}\n问：{q}")
        try:
            r = invoke(q)
        except Exception as e:                                   # noqa: BLE001
            print(f"  ✗ 请求失败：{e}")
            bad += 1
            continue
        ans = (r.get("answer") or "").strip()
        verdict = None
        for ln in ans.split("\n")[:4]:
            s = ln.strip().lstrip("*_ ")
            if s.startswith(("结论", "判定结果", "审核结论", "最终结论", "评定结果", "综合结论")):
                verdict = s
                break
        print(f"  结论行：{verdict or '（无）'}")
        print(f"  依据：{r.get('basis')}  学号={r.get('student_id')}")
        print(f"  答案前 220 字：{ans[:220]}")
        if not verdict:
            bad += 1
            print("  ⚠ 这一问没有结论行 —— 若该问本应有结论，即为缺陷")
    print(f"\n{'='*74}\n无结论行的问法：{bad}/{len(CASES)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
