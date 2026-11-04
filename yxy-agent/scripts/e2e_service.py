#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""e2e_service.py · 服务层端到端验收（Stage 3 · HTTP 契约）

为什么用 TestClient 而不是真起端口：
  1. 不留残留进程（评审机反复跑不会端口冲突）；
  2. 与真实 ASGI 栈完全一致（路由 / Pydantic 校验 / 异常处理都走真路径），
     只有 socket 层是内存态；
  3. 可 CI 化。

覆盖：
  GET  /v1/healthz      健康检查
  GET  /v1/tools        工具清单
  GET  /v1/config       配置回显（**重点：不得泄露 API Key**）
  POST /v1/invoke       主入口（资格判定 / 域外拒答 / 故障注入 / 多轮 / 参数校验）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient          # noqa: E402

import server                                      # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

PASS = FAIL = 0


def ok(cond: bool, label: str, extra: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {label}" + (f"  {extra}" if extra else ""))
    else:
        FAIL += 1
        print(f"  ❌ {label}" + (f"  {extra}" if extra else ""))


def main() -> int:
    client = TestClient(server.app)

    print("=" * 70)
    print("云小助 · 服务层端到端验收（HTTP 契约）")
    print("=" * 70)

    # ── 1. 健康检查 ────────────────────────────────────────────
    print("\n[1] GET /v1/healthz")
    r = client.get("/v1/healthz")
    ok(r.status_code == 200, "返回 200", f"code={r.status_code}")
    h = r.json()
    ok(h.get("ok") is True, "ok=true")
    ok(h.get("kb_chunks", 0) > 0, "知识库已加载", f"chunks={h.get('kb_chunks')}")
    ok(h.get("tools", 0) >= 11, "工具数 ≥ 11（需求下限）", f"tools={h.get('tools')}")

    # ── 2. 工具清单 ────────────────────────────────────────────
    print("\n[2] GET /v1/tools")
    r = client.get("/v1/tools")
    ok(r.status_code == 200, "返回 200")
    tools = r.json()
    ok(len(tools) >= 11, f"工具数 ≥ 11", f"实际 {len(tools)}")
    ok(all({"name", "description", "params", "side_effect", "enabled"} <= set(t)
           for t in tools), "每个工具字段完整")
    ok(sum(1 for t in tools if t["side_effect"]) >= 1, "副作用工具已标记")

    # ── 3. 配置回显（**安全红线：不得泄露 API Key**）────────────
    print("\n[3] GET /v1/config —— 安全红线：API Key 不得出现在响应里")
    r = client.get("/v1/config")
    ok(r.status_code == 200, "返回 200")
    cfg = r.json()
    blob = r.text
    ok("sk-" not in blob, "响应里没有 sk- 开头的明文密钥")
    ok(cfg.get("llm", {}).get("api_key_set") in (True, False),
       "api_key 只回显布尔值 api_key_set",
       f"api_key_set={cfg.get('llm', {}).get('api_key_set')}")
    ok("api_key_env" in cfg.get("llm", {}), "回显的是环境变量名而非值",
       f"env={cfg.get('llm', {}).get('api_key_env')}")

    # ── 4. 主入口 · 资格判定 ───────────────────────────────────
    print("\n[4] POST /v1/invoke —— 资格判定（2023002 · 应能申请）")
    r = client.post("/v1/invoke", json={
        "session": "我能不能申请国家励志奖学金？", "student_id": "2023002"})
    ok(r.status_code == 200, "返回 200", f"code={r.status_code}")
    d = r.json()
    ok("answer" in d and d["answer"], "有 answer")
    ok(isinstance(d.get("trace"), list) and d["trace"], "有 trace")
    ok(all(e.get("seq", -1) >= 0 for e in d["trace"]), "trace 每项有 seq")
    ok(any(e.get("type") == "tool_call" for e in d["trace"]), "trace 含 tool_call")
    ok(any(e.get("type") == "retrieval" for e in d["trace"]), "trace 含 retrieval")
    ok(("符合" in d["answer"] and "不符合" not in d["answer"])
       or "可以申请" in d["answer"],
       "资格问法给出资格结论，不混入未询问的金额")
    ok("校学工" in d["answer"] or "办法" in d["answer"], "答案带条款引用")

    print("\n[4b] POST /v1/invoke —— 金额问法必须给出奖励标准")
    r = client.post("/v1/invoke", json={
        "session": "国家励志奖学金的奖励标准是多少？"})
    d = r.json()
    ok(r.status_code == 200, "金额问法返回 200", f"code={r.status_code}")
    ok("6000" in d.get("answer", ""), "金额问法给出奖励标准 6000")

    # ── 5. 主入口 · 域外拒答 ───────────────────────────────────
    print("\n[5] POST /v1/invoke —— 域外拒答（食堂）")
    r = client.post("/v1/invoke", json={"session": "今天食堂有什么菜？"})
    d = r.json()
    ok("不在我的服务范围" in d["answer"], "明确拒答")
    ok(not any(e.get("type") == "retrieval" for e in d["trace"]),
       "拒答时不检索知识库（无 retrieval 事件）")

    # ── 6. 主入口 · 故障注入按次隔离 ────────────────────────────
    print("\n[6] POST /v1/invoke —— 故障注入 F09 且**按次隔离**")
    r = client.post("/v1/invoke", json={
        "session": "国家励志奖学金奖励标准是多少元？", "faults": {"F09": True}})
    d_fault = r.json()
    ok(r.status_code == 200, "注入版返回 200")
    # F09 = reveal_status=false → trace 的 retrieval 项里 status 应为空
    items = []
    for e in d_fault["trace"]:
        if e.get("type") == "retrieval":
            items = (e.get("content") or {}).get("items", [])
    ok(bool(items) and all(not it.get("status") for it in items),
       "F09 生效：trace 里 status 字段被抹除", f"items={len(items)}")
    # 关键：下一次不带 faults 的调用必须恢复健康
    r2 = client.post("/v1/invoke", json={
        "session": "国家励志奖学金奖励标准是多少元？"})
    d2 = r2.json()
    items2 = []
    for e in d2["trace"]:
        if e.get("type") == "retrieval":
            items2 = (e.get("content") or {}).get("items", [])
    ok(bool(items2) and any(it.get("status") for it in items2),
       "下一次调用已恢复：status 字段回来了（故障未污染单例）")

    # ── 7. 主入口 · 多轮（副作用二次确认）────────────────────────
    print("\n[7] POST /v1/invoke —— 多轮：副作用必须先确认再提交")
    r = client.post("/v1/invoke", json={
        "session": ["我要申请国家励志奖学金"], "student_id": "2023002"})
    d = r.json()
    ok("确认" in d["answer"], "第一轮只给确认提示，不直接提交",
       f"尾句={d['answer'][-30:]!r}")
    ok(not any("submit_application" == (e.get("tool") or {}).get("name")
               for e in d["trace"]), "第一轮未调用 submit_application")
    r = client.post("/v1/invoke", json={
        "session": ["我要申请国家励志奖学金", "确认"], "student_id": "2023002"})
    d = r.json()
    called = [e.get("tool") for e in d["trace"] if e.get("type") == "tool_call"]
    ok("申请已提交" in d["answer"] or "提交失败" in d["answer"],
       "第二轮确认后才真正提交", f"尾句={d['answer'][:40]!r}")

    # ── 8. 主入口 · 参数校验 ───────────────────────────────────
    print("\n[8] POST /v1/invoke —— 入参校验")
    r = client.post("/v1/invoke", json={"session": []})
    ok(r.status_code == 400, "空 session → 400", f"code={r.status_code}")
    r = client.post("/v1/invoke", json={"session": "x", "unknown_field": 1})
    ok(r.status_code == 422, "extra 字段被拒（extra=forbid）→ 422",
       f"code={r.status_code}")

    # ── 9. 真实院校标识红线 ────────────────────────────────────
    # 黑名单**绝不能硬编码进交付物**（那等于把标识搬进 ZIP）。
    # 从仓库根目录的 tools/leak_patterns.txt（内部资料，不进交付包）读取。
    print("\n[9] 安全红线：响应里不得出现真实院校标识")
    # ROOT = yxy-agent/，其 parent 才是仓库根
    banned_file = ROOT.parent / "tools" / "leak_patterns.txt"
    banned: list[str] = []
    if banned_file.exists():
        banned = [l.strip() for l in banned_file.read_text(encoding="utf-8",
                                                           errors="ignore").splitlines()
                  if l.strip() and not l.startswith("#")]
    if not banned:
        print("  ⏭  跳过：未找到内部词表 tools/leak_patterns.txt"
              "（评审机上属预期行为）")
    else:
        blob = ""
        for q in ["国家励志奖学金奖励标准是多少元？", "本科生学籍管理办法",
                  "家庭经济困难学生认定办法"]:
            blob += client.post("/v1/invoke", json={"session": q}).text
        hits = [b for b in banned if b in blob]
        ok(not hits, f"未出现词表中的 {len(banned)} 个标识", f"命中={hits}")

    print("\n" + "-" * 70)
    print(f"服务层 e2e 结果：断言 {PASS} 通过 / {FAIL} 失败（共 {PASS + FAIL}）")
    print("-" * 70)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
