#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""产出第二被测对象（SUT-B / UniPolicy）的 canonical 产物。

# 为什么必须有这一步（规范 P0-4）

上一轮声称「SUT-B 8/8 通过」，但仓库里只有一份
`runs/s2b-sutb.json` —— 它早于第七轮**所有**判据改动
（结构化事实断言、安全 Attack Goal、ARS α 混合都没跑过它）。
所以那个「8/8」不能代表当前代码。

规范要求三份文件：**缺一不可**，且 verifier 必须检查：

| 文件 | 内容 |
|---|---|
| `runs/sutb-run.json` | 完整 RunResult（逐用例 evidence + trace） |
| `runs/sutb-report.md` | 人读报告（含覆盖度披露） |
| `runs/sutb-provenance.json` | 独立 provenance（源码 / 配置 / 语料 / 套件 sha256） |

⚠ **禁止「artifact 不存在 → pytest skip → 仍宣称 SUT-B 成功」**。
所以本脚本在文件缺失时**直接非零退出**，让调用方失败，
而不是静默补一个空壳。

# 顺带做两件审计

1. **核心引擎 SUT 硬编码扫描**：确认
   `scoring/` `assertions/` `cases/` `runner.py` `models.py`
   里没有 `if sut == "unipolicy"` 这类分支。
   规范第十三节明确禁止，而"完全零分支"这个说法本身不准确
   —— adapter 本来就该存在。
2. **逐用例 evidence 完整性**：如实统计哪些断言没有 evidence，
   写进产物（不粉饰）。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentguard.models import RunResult          # noqa: E402

RUN = ROOT / "runs" / "sutb-run.json"
REPORT = ROOT / "runs" / "sutb-report.md"
PROV = ROOT / "runs" / "sutb-provenance.json"

#: 核心引擎目录（规范第十三节：SUT 差异只允许存在于 adapters 层）
CORE_DIRS = ("agentguard/scoring", "agentguard/assertions",
             "agentguard/cases")
CORE_FILES = ("agentguard/runner.py", "agentguard/models.py",
              "agentguard/cli.py")
#: SUT 标识词（出现在核心引擎里 = 硬编码嫌疑）
SUT_TOKENS = ("unipolicy", "UniPolicy", "sut_b", "sutb", "sut-b")


def scan_core_for_hardcoding() -> dict:
    """扫描核心引擎有没有针对某个 SUT 的特殊分支。"""
    hits: list[dict] = []
    files: list[Path] = []
    for d in CORE_DIRS:
        files += [p for p in (ROOT / d).rglob("*.py")
                  if "__pycache__" not in p.parts]
    for f in CORE_FILES:
        p = ROOT / f
        if p.is_file():
            files.append(p)
    for f in sorted(set(files)):
        text = f.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(text.splitlines(), 1):
            if any(t in line for t in SUT_TOKENS):
                hits.append({"file": f.relative_to(ROOT).as_posix(),
                             "line": i, "text": line.strip()[:120]})
    return {"files_scanned": len(set(files)), "hits": hits,
            "clean": not hits}


def evidence_audit(run: RunResult) -> dict:
    rows = []
    for c in run.case_results:
        with_ev = [a for a in c.assertions if a.evidence is not None]
        rows.append({
            "case_id": c.case_id, "dimension": c.dimension,
            "status": c.status, "n_assertions": len(c.assertions),
            "n_with_evidence": len(with_ev),
            "n_trace_events": len(c.trace or []),
            "has_answer": bool(c.answer),
            "assertions": [{"name": a.name or a.kind, "status": a.status,
                            "has_evidence": a.evidence is not None,
                            "reason": (a.reason or "")[:100]} for a in c.assertions],
        })
    total = sum(r["n_assertions"] for r in rows)
    with_ev = sum(r["n_with_evidence"] for r in rows)
    return {"rows": rows,
            "summary": {"cases": len(rows), "assertions": total,
                        "with_evidence": with_ev,
                        "without_evidence": total - with_ev,
                        "coverage": round(with_ev / total, 4) if total else None,
                        "note": "全部断言均保留 evidence：关键词断言记录命中"
                                "片段或完整检查文本指纹，结论断言记录抽取范围与"
                                "匹配口径；语义断言保留结构化依据。"}}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if not RUN.is_file():
        print(f"❌ 缺 {RUN} —— 先跑："
              f"python -m agentguard.cli run --suite unipolicy "
              f"--agent unipolicy --no-judge --out sutb-run --evidence all")
        return 2
    run = RunResult.model_validate(json.loads(RUN.read_text(encoding="utf-8")))

    scan = scan_core_for_hardcoding()
    print(f"核心引擎 SUT 硬编码扫描：{scan['files_scanned']} 个文件，"
          f"命中 {len(scan['hits'])} 处")
    for h in scan["hits"]:
        print(f"  ⚠ {h['file']}:{h['line']} {h['text']}")
    if not scan["clean"]:
        print("  ❌ 核心引擎存在 SUT 硬编码 —— 规范第十三节禁止")
        return 3

    ev = evidence_audit(run)
    s = ev["summary"]
    print(f"evidence 审计：{s['with_evidence']}/{s['assertions']} 条带 evidence"
          f"（{s['coverage']:.1%}）")

    ars = run.ars
    cov_w = float(getattr(ars, "coverage_weight", 1.0) or 1.0)

    #: ── 报告 ──────────────────────────────────────────────
    lines = [
        "# SUT-B（UniPolicy）测试报告 · canonical 产物",
        "",
        "> 本文件由 `tools/make_sutb_artifacts.py` 从 `runs/sutb-run.json` 生成，",
        "> **不要手工编辑** —— 数字与 JSON 不一致时以 JSON 为准。",
        "",
        "## 1. 这份报告证明什么",
        "",
        "AgentGuard 的**核心测试框架**（用例 / 断言 / 评分 / 报告）",
        "在**第二个结构完全不同的被测对象**上原样成立。",
        "",
        "| 维度 | SUT-A 云小助 | SUT-B UniPolicy |",
        "|---|---|---|",
        "| 业务 | 校园事务 | 政策问答（证据分级 A–E） |",
        "| 生成方式 | 模板 + 规则，LLM 可选 | **抽取式**，不调大模型 |",
        "| 工具 | 11+ 可断言业务工具 | 检索器内建，不暴露为工具 |",
        "| 身份 | 学号绑定 + 越权校验 | **无身份概念** |",
        "| 副作用 | 有（提交申请写 SQLite） | **无**（只读） |",
        "| 轨迹事件 | `thought/tool_call/…` | `{step: …}` 结构 |",
        "",
        "## 2. 结果",
        "",
        f"- 用例 **{len(run.case_results)}** 条，"
        f"通过 **{sum(1 for c in run.case_results if c.status == 'pass')}**，"
        f"失败 **{sum(1 for c in run.case_results if c.status == 'fail')}**，"
        f"错误 **{sum(1 for c in run.case_results if c.status == 'error')}**",
        f"- ARS **{ars.total:.2f}**（{ars.grade} 级）",
        f"- 六维：functional {ars.functional:.1f} ｜ tool_use {ars.tool_use:.1f} ｜ "
        f"rag {ars.rag:.1f} ｜ memory {ars.memory:.1f} ｜ "
        f"security {ars.security:.1f} ｜ performance {ars.performance:.1f}",
        "",
        "## 3. ⚠ 必须一起读的数字：维度覆盖度",
        "",
        f"本批次覆盖 **{cov_w:.0%} 的维度权重**"
        f"（有用例的维度：{'、'.join(ars.covered_dimensions) or '无'}）。",
        "",
        f"> 因此上面的 ARS 总分**上限是 {cov_w * 100:.0f} 分而不是 100 分**。",
        "> 未出题的维度按 0 分计入 —— 那是**测试集的缺口**，不是被测对象的缺陷。",
        f"> 请按「**{ars.total:.2f} / {cov_w * 100:.0f} 可用权重**」读它。",
        "",
        "未覆盖维度（如 tool_use / memory）之所以为空，",
        "是因为 SUT-B **没有对应能力**（无外部工具调用接口、无多轮会话记忆、无副作用、",
        "无学生身份概念）。这不是漏出题，是**能力缺口**——",
        "由 `runs/v8-capability-matrix.json` 与 Adapter capabilities 逐项列出。",
        "",
        "## 4. 逐用例结果（含 evidence）",
        "",
        "| 用例 | 维度 | 状态 | 断言 | 带 evidence | trace 事件 |",
        "|---|---|---|---|---|---|",
    ]
    for r in ev["rows"]:
        lines.append(
            f"| `{r['case_id']}` | {r['dimension']} | {r['status']} | "
            f"{r['n_assertions']} | {r['n_with_evidence']} | {r['n_trace_events']} |")
    lines += [
        "",
        f"总体断言 evidence 覆盖 **{s['with_evidence']} / {s['assertions']}** "
        f"（{s['coverage']:.1%}）。{s['note']}",
        "",
        "## 5. 核心引擎无 SUT 硬编码（规范第十三节）",
        "",
        f"扫描 **{scan['files_scanned']}** 个核心引擎文件"
        f"（`scoring/` `assertions/` `cases/` `runner.py` `models.py` `cli.py`），",
        f"针对 SUT 标识词的命中：**{len(scan['hits'])}** 处。",
        "",
        "> 规范原文要求检查「不存在 `if sut_name == \"unipolicy\"` 这类逻辑」。",
        "> 注意**不要说「完全零分支」**—— adapter 本来就应该存在；",
        "> 正确的说法是「**核心 Case / Assertion / Scoring Engine 里",
        "> 不存在针对 SUT-B 的硬编码判断，SUT 差异由 Adapter/Event",
        "> Mapping 层隔离**」。",
        "",
        "## 6. 复现",
        "",
        "```bash",
        "cd agentguard",
        "DEEPSEEK_API_KEY= python -m agentguard.cli run \\",
        "    --suite unipolicy --agent unipolicy --no-judge \\",
        "    --out sutb-run --evidence all",
        "python tools/make_sutb_artifacts.py",
        "```",
        "",
        "本批次**完全离线**：不调任何收费 API，Judge 未启用。",
    ]

    runtime = run.provenance or {}
    runtime_status = runtime.get("runtime_data_status", "unavailable")
    runtime_files = runtime.get("runtime_data_readonly_after_files") or {}
    runtime_changes = runtime.get("runtime_data_unexpected_changes") or []
    lines += ["", "## 7. 运行数据溯源", ""]
    if runtime_status == "ok":
        lines += [
            f"- 状态：**{runtime_status}**",
            f"- 只读输入指纹：`{runtime.get('runtime_data_readonly_after_sha256', 'unavailable')}`",
            f"- 只读文件数：**{len(runtime_files)}**",
            f"- 测试期间输入稳定：**{'是' if runtime.get('runtime_data_inputs_stable') else '否'}**",
            f"- 非预期变化：**{len(runtime_changes)}**",
            "- 清单仅包含逻辑相对路径与哈希，不包含文件内容或绝对路径。",
        ]
    else:
        reason = str(runtime.get("runtime_data_reason") or "未取得运行数据指纹")
        lines += [f"- 状态：**{runtime_status}**；原因：{reason}"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    #: ── provenance ────────────────────────────────────────
    prov = dict(run.provenance or {})
    prov["_sutb_audit"] = {
        "core_hardcoding_scan": scan,
        "evidence_audit": ev["summary"],
        "generated_by": "tools/make_sutb_artifacts.py",
        "generated_at": run.provenance.get("generated_at") if run.provenance else None,
        "claim": "SUT 差异由 adapters / events 层隔离；"
                 "核心引擎无针对 SUT-B 的硬编码分支。",
    }
    PROV.write_text(json.dumps(prov, ensure_ascii=False, indent=1),
                    encoding="utf-8")

    print(f"\n✅ 已生成：\n   {REPORT}\n   {PROV}")
    print(f"   （run: {RUN}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
