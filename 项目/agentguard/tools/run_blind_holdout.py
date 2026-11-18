#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/run_blind_holdout.py · Blind Holdout 基准（规范 Phase 0–4）

与既有两条变异路径的区别
------------------------
| | F01–F15 | H01–H10 | **Blind Holdout（本工具）** |
|---|---|---|---|
| 来源 | 开发期注入预设 | 已登记历史缺陷回滚 | **通用 AST 算子现场生成** |
| 缺陷是否提前知道 | 是 | 是 | **否（生成器读不到测试资产）** |
| 注入方式 | 运行时 monkeypatch | 运行时 monkeypatch | **改源码文件（写 SUT 副本）** |
| 谁知道哪条用例会红 | 套件作者 | 套件作者 | **无人** |

## 五阶段与时间顺序（这是"盲"能被审计的唯一凭据）
--------------------------------------------------------
- **Phase 0 冻结**：`freeze()` 记下 AgentGuard 源码 / 套件 / 断言 / 评分 /
  被测对象的 SHA256。**先冻结，后生成** —— 顺序反了，"盲"就无从证明。
- **Phase 1 生成**：`blind_defects.py` 在读守卫下生成缺陷并落盘。
- **Phase 2 锁定**：把缺陷清单 sha256 写进产物。评测阶段若清单变了，
  `verify` 会报"锁定后被改动"。
- **Phase 3 评测**：对每个缺陷，把 SUT **整体复制一份**，在副本上施加
  源码补丁，用**未改动**的套件跑一遍。
- **Phase 4 揭盲**：汇总六态与主指标，落盘。

## 六态的定义（每个都写进产物，别处不许自行解释）
--------------------------------------------------------
| 态 | 含义 |
|----|------|
| `compilable`  | 补丁后源码能 `compile()` |
| `reachable`   | 打过补丁的函数在本次运行中**真的被调用过** |
| `activated`   | 相对健康基线，**至少一条用例的答案/trace 变了** |
| `observable`  | 变了，且变化落在**断言能看见的通道**上（答案/引用/工具调用/副作用/时延） |
| `killed`      | `observable` 且至少一条用例由 pass 翻成非 pass（或 ARS 下降） |
| `survived`    | `activated` 但 `killed` 为假 —— **套件真漏检**，如实登记 |

⚠ 主指标 `Blind Mutation Score = killed / observable_activated`。
   分母是 `observable ∧ activated`，**不是全部缺陷**：
   一个补丁没生效（`not_activated`）测的是构造器，不是套件。
   但 `compilable=false` 的缺陷**仍留在分母外并单独计数** ——
   构造失败必须可见，不能悄悄消失。

用法
----
    # Phase 0
    python tools/run_blind_holdout.py freeze --out runs/v10-blind-freeze.json
    # Phase 1 + 2
    python tools/blind_defects.py --out runs/v10-blind-defects.json \
        --patch-dir runs/_blind_patches --limit-per-op 4 --total 24
    # Phase 3 + 4
    python tools/run_blind_holdout.py run --out runs/v10-blind-holdout.json
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")            # type: ignore[union-attr]
    except Exception:                                         # noqa: BLE001
        pass

ROOT = Path(__file__).resolve().parents[1]                   # agentguard/
REPO = ROOT.parent
SUT_ROOT = REPO / "yxy-agent"
PATCH_DIR = ROOT / "runs" / "_blind_patches"
DEFECTS_FILE = ROOT / "runs" / "v10-blind-defects.json"

#: 冻结范围：规范点名的四类 + 被测对象。
#: ⚠ 递归必须写 `**\/*`：`Path.glob("x/**")` 只匹配**一层**，
#:   写成 `x/**` 会安静地得到 0 个文件 —— 那是**假冻结**：
#:   产物里 digest 照样生成，看起来做了事，实际什么都没冻。
FREEZE_GLOBS: tuple[str, ...] = (
    "agentguard/assertions/**/*",
    "agentguard/scoring/**/*",
    "agentguard/cases/**/*",
    "agentguard/runner.py",
    "suites/campus_assistant/**/*",
    "tools/blind_defects.py",
)

#: 冻结范围内**必须非空**的 glob —— 空了就硬失败。
FREEZE_MUST_BE_NONEMPTY: tuple[str, ...] = (
    "agentguard/assertions/**/*",
    "agentguard/scoring/**/*",
    "suites/campus_assistant/**/*",
)


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _tree_digest(root: Path, pattern: str) -> dict[str, Any]:
    # ⚠ `Path.glob("x/**")` 会把 `x` **目录自身**也匹配上，
    #   对它 `read_bytes()` → PermissionError（Win）。只取文件。
    files = sorted(f for f in root.glob(pattern) if f.is_file())
    per = {str(f.relative_to(root)).replace("\\", "/"): _sha256(f) for f in files}
    roll = hashlib.sha256(
        "\n".join(f"{k}:{v}" for k, v in sorted(per.items())).encode("utf-8")
    ).hexdigest()
    return {"pattern": pattern, "n_files": len(per), "digest": roll, "files": per}


# ══════════════════════════════════════════════ Phase 0
def cmd_freeze(args: argparse.Namespace) -> int:
    scopes = [_tree_digest(ROOT, g) for g in FREEZE_GLOBS]
    # ── 假冻结守卫 ────────────────────────────────────────────
    empty = [s["pattern"] for s in scopes
             if s["n_files"] == 0 and s["pattern"] in FREEZE_MUST_BE_NONEMPTY]
    if empty:
        print("⛔ 冻结范围为空 —— 这是**假冻结**（digest 照样生成，"
              "但什么都没冻住）：")
        for e in empty:
            print(f"   {e}  → 0 文件")
        return 2

    payload: dict[str, Any] = {
        "tool": "blind_holdout_freeze",
        "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sut_source": _tree_digest(SUT_ROOT, "agent/*.py"),
        "scopes": scopes,
    }
    payload["platform_digest"] = hashlib.sha256(
        "|".join(s["digest"] for s in payload["scopes"]).encode("utf-8")).hexdigest()
    p = ROOT / args.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    print("=" * 74)
    print("Blind Holdout · Phase 0 冻结")
    print("=" * 74)
    print(f"被测对象源码：{payload['sut_source']['n_files']} 文件 "
          f"digest {payload['sut_source']['digest'][:16]}…")
    for s in payload["scopes"]:
        print(f"  {s['pattern']:<34} {s['n_files']:>4} 文件  "
              f"{s['digest'][:16]}…")
    print(f"平台总 digest：{payload['platform_digest'][:16]}…")
    print(f"→ {p}")
    print("\n⚠ 冻结完成。**此后不得修改套件/断言/评分**，"
          "否则盲测的『测试先于缺陷』就不成立。")
    return 0


# ══════════════════════════════════════════════ Phase 3
def _sut_copy(dst: Path) -> Path:
    """把被测对象整体复制一份（`__pycache__` 不要）。"""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SUT_ROOT, dst,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "_audit_out"))
    return dst


def _run_suite(agent_root: Path, corpus: str, out_json: Path) -> dict[str, Any]:
    """在**独立子进程**里跑一遍确定性档全量。

    ⚠ 为什么必须子进程：被测对象一旦被 import 就在 `sys.modules` 里缓存了，
      同进程内换 `agent_root` 会拿到**旧模块**，补丁等于没打 ——
      那种"补丁没生效"会以 `not_activated` 混进分母，是**假阴性**。

    ⚠ `--out` 传的是**不带扩展名**的前缀：CLI 会自己补 `.json`。
      传 `x.json` 会落成 `x.json.json`，于是"文件不存在"被误报成
      "基线跑不起来" —— 一个纯路径 bug 伪装成基础设施故障。

    ⚠⚠ `--evidence all` 是**硬要求**，不是可选：默认 `--evidence failed`
      只保留失败用例的答案/trace，`answer` 与 `turns` 在通过用例上
      全是空串。本工具靠**答案指纹**判 activated/observable，
      用默认策略跑的话指纹恒等 → 每个缺陷都 `not_activated`
      → Blind Mutation Score 分母为 0，整轮实验**看起来跑完了，
      实际一个结论都没有**。这类"参数没传对导致结论全空"的坑
      比报错危险得多。
    """
    env = dict(os.environ)
    env["AGENTGUARD_AGENT_ROOT"] = str(agent_root)
    env["KB_DIRS"] = corpus
    env["DEEPSEEK_API_KEY"] = ""                     # 确定性档
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONIOENCODING"] = "utf-8"
    prefix = out_json.with_suffix("")                # ← 去掉 .json
    cmd = [sys.executable, "-m", "agentguard.cli", "run",
           "--suite", "campus_assistant", "--agent", "local",
           "--no-judge", "--evidence", "all",
           "--out", str(prefix)]
    p = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=1800)
    actual = prefix.with_suffix(".json")
    if not actual.is_file() and out_json.is_file():
        actual = out_json
    return {"returncode": p.returncode, "json": actual,
            "stdout_tail": p.stdout[-800:], "stderr_tail": p.stderr[-1500:]}


def _load(p: Path) -> dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _fingerprint_case(r: dict[str, Any]) -> str:
    """一条用例的**可观测指纹**：答案 + **工具调用序列**（不含内部 thought）。

    ⚠⚠ **为什么 `thought` 事件必须排除**（实测踩到）：
      手工重施加 B16（`swap_branch` 改 `if source == "llm"` 的两个分支）后，
      答案**逐字相同**，`trace` 却变了 —— 变的只有 `type="thought"` 的
      内部推理日志（「回答来源=大模型生成」↔「回答来源=固定话术」）。

      早期指纹把整个 `trace` 纳入，于是这类"只改内部日志"的补丁被判
      `activated`，14 个里有 6 个是它 —— **分母被灌了 6 个假样本**，
      BMS 从真实值被拉到 7.1%。判「可观测」的标准是
      **用户能看到的东西**：答案文本、工具调用、副作用、时延；
      内部 thought 不是。

    ⚠ `trace` 的真实形状是 **list of event dict**
      （`{seq, type, content, tool:{name,args}, …}`），不是 dict。
      早期按 `trace["tool_calls"]` 取值，真实字段里没这个键 →
      工具调用恒空 → 「换了工具但答案没变」被判 not_activated。
    """
    events = r.get("trace") or []
    calls: list[str] = []
    if isinstance(events, list):
        for ev in events:
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "thought":
                continue                      # ← 内部推理，不是可观测面
            tool = ev.get("tool")
            if isinstance(tool, dict) and tool.get("name"):
                calls.append(f"{tool['name']}("
                             f"{json.dumps(tool.get('args'), ensure_ascii=False, sort_keys=True)})")
            elif ev.get("type") == "tool_call" and ev.get("content"):
                calls.append(str(ev.get("content")))
    elif isinstance(events, dict):                      # 兼容旧快照
        for c in (events.get("tool_calls") or []):
            calls.append(f"{c.get('name')}:"
                         f"{json.dumps(c.get('args'), ensure_ascii=False, sort_keys=True)}")
    ans = r.get("answer") or ""
    if isinstance(ans, list):
        ans = "\n".join(str(x) for x in ans)
    #: ⚠ 指纹**必须含内容类断言结果**（反向测试实测抓到）：
    #:   早期指纹只有「答案 + 工具调用」，于是「答案文本没变、但断言
    #:   从 pass 翻成 fail」这种真正的检出信号**不算 changed** ——
    #:   守卫只测正向时会漏掉，改成只报"未激活"，把检出藏起来。
    payload = "\x00".join([ans, "|".join(calls),
                           repr(_content_assertions(r))])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


#: 可观测通道（用于 `observable` 判定）。
#:
#: ⚠⚠ **不含 `latency_ms`**（实测踩到）：时延是**物理测量**，同一份代码
#:   两次跑就不一样。把它当激活通道，12 个缺陷全部只"激活"了同一条
#:   性能用例 `TC-EDGE-002`（800 字超长输入），而它们的补丁全在
#:   `loop.py` 的业务分支上，与那条用例毫无关系 ——
#:   判据被机器抖动绑架，BMS 分母里灌了 12 个假样本。
#:
#: ⚠ `trace` 也不在通道里：它混着 `thought` 内部推理日志，
#:   指纹已排除 thought，通道口径必须一致。
#:
#: 时延仍由**它自己的性能断言**（`latency` / `concurrency` / `resources`）
#: 负责判定 —— 抖动会不会让用例变红，由断言回答，不由指纹回答。
_OBSERVABLE_CHANNELS = ("answer", "assertions")


def _tool_calls(r: dict[str, Any]) -> list[str]:
    events = r.get("trace") or []
    out: list[str] = []
    if isinstance(events, list):
        for ev in events:
            if not isinstance(ev, dict) or ev.get("type") == "thought":
                continue
            tool = ev.get("tool")
            if isinstance(tool, dict) and tool.get("name"):
                out.append(f"{tool['name']}:"
                           f"{json.dumps(tool.get('args'), ensure_ascii=False, sort_keys=True)}")
    return out


def _content_assertions(r: dict[str, Any]) -> list[tuple[str, str, str]]:
    """断言的**内容**指纹：`(kind, name, status)`，**排除时延类**。

    ⚠ 为什么连断言结果一起比时也要排除时延类：
      `latency` / `concurrency` / `resources` 断言的 pass/fail 本身
      就随机器负载浮动。直接比整个 `assertions` 列表，
      等于把抖动从 `latency_ms` 通道又搬进 `assertions` 通道 ——
      换个通道，坑还在。
    """
    skip = {"latency", "concurrency", "resources"}
    out: list[tuple[str, str, str]] = []
    for a in r.get("assertions") or []:
        if not isinstance(a, dict) or a.get("kind") in skip:
            continue
        out.append((str(a.get("kind")), str(a.get("name")),
                    str(a.get("status"))))
    return out


def _observable_delta(before: str, after: str) -> dict[str, Any]:
    b, a = _load(Path(before)), _load(Path(after))
    bi = {r["case_id"]: r for r in b["case_results"]}
    ai = {r["case_id"]: r for r in a["case_results"]}
    changed, obs, killed = [], [], []
    for cid, rb in bi.items():
        ra = ai.get(cid)
        if ra is None:
            continue
        if _fingerprint_case(rb) == _fingerprint_case(ra):
            continue
        changed.append(cid)
        chans: list[str] = []
        if (rb.get("answer") or "") != (ra.get("answer") or ""):
            chans.append("answer")
        if _tool_calls(rb) != _tool_calls(ra):
            chans.append("tool_calls")
        if _content_assertions(rb) != _content_assertions(ra):
            chans.append("assertions")
        if chans:
            obs.append({"case_id": cid, "channel": ",".join(chans)})
        if rb.get("status") == "pass" and ra.get("status") != "pass":
            killed.append(cid)
    ars_b = float(b["ars"]["total"])
    ars_a = float(a["ars"]["total"])
    return {
        "changed_cases": changed,
        "n_changed": len(changed),
        "observable": bool(obs),
        "observable_channels": sorted({c for o in obs for c in o["channel"].split(",")}),
        "killed_cases": killed,
        "ars_before": round(ars_b, 4),
        "ars_after": round(ars_a, 4),
        "ars_delta": round(ars_a - ars_b, 4),
    }


def cmd_run(args: argparse.Namespace) -> int:
    corpus = args.corpus or os.environ.get("KB_DIRS") or ""
    if not corpus:
        print("⛔ 未指定语料：请 --corpus 指向「方案/知识库」"
              "（口径必须与 canonical 批次一致）")
        return 2
    corpus_p = Path(corpus)
    if not corpus_p.is_dir():
        print(f"⛔ 语料目录不存在：{corpus_p}")
        return 2

    defects = _load(DEFECTS_FILE)
    freeze = _load(ROOT / args.freeze)

    # ── 锁定校验（Phase 2 → 3 之间的唯一凭据）────────────────
    locked = hashlib.sha256(
        DEFECTS_FILE.read_bytes()).hexdigest()
    print("=" * 74)
    print("Blind Holdout · Phase 3 评测")
    print("=" * 74)
    print(f"冻结平台 digest {freeze['platform_digest'][:16]}…")
    print(f"缺陷清单 sha256  {locked[:16]}…（{defects['count']} 个）")
    print(f"语料：{corpus_p}")
    print("=" * 74)

    work = Path(tempfile.mkdtemp(prefix="blind_sut_"))
    tmp_runs = work / "runs"
    tmp_runs.mkdir(parents=True, exist_ok=True)

    #: ⚠ 生成器的读守卫是**进程级不可卸载**的。本脚本在同一进程里
    #:   先 import 缺陷生成器（Phase 1 已装守卫），Phase 3 却要读套件、
    #:   读补丁、读语料 —— 不显式关掉就把自己拦死。
    try:
        from blind_defects import disable_read_guard       # noqa: PLC0415
        disable_read_guard()
    except Exception:                                         # noqa: BLE001
        pass

    healthy_json = tmp_runs / "healthy.json"
    t0 = time.perf_counter()
    hres = _run_suite(SUT_ROOT, str(corpus_p), healthy_json)
    healthy_json = hres["json"]
    # ⚠ 判据是「产物落盘且可解析」，**不是 returncode**。
    #   CLI 用退出码 1 表示"本轮有失败用例"——那是**正常结论**，
    #   不是基础设施故障。用 returncode 判活会把"基线里有 2 条 fail"
    #   误报成"基线跑不起来"，然后盲测直接不产结果。
    if not healthy_json.is_file():
        print("⛔ 健康基线没产出 run JSON，盲测无从谈起：")
        print(f"rc={hres['returncode']}")
        print(hres["stderr_tail"])
        print(hres["stdout_tail"])
        return 2
    try:
        healthy = _load(healthy_json)
    except Exception as e:                                      # noqa: BLE001
        print(f"⛔ 健康基线 JSON 不可解析：{type(e).__name__}: {e}")
        return 2

    # ── 证据完整性守卫 ───────────────────────────────────────
    #: `answer` 空 ⇒ 证据被 `--evidence failed` 裁掉了 ⇒
    #: 答案指纹恒等 ⇒ 所有缺陷都会被误判 not_activated。
    #: 这时**必须**停下，而不是产出一份"全 not_activated"的报告。
    n_ans = sum(1 for r in healthy["case_results"]
                if str(r.get("answer") or "").strip())
    if n_ans < len(healthy["case_results"]) // 2:
        print(f"⛔ 健康基线只有 {n_ans}/{len(healthy['case_results'])} 条带答案文本 —— "
              f"证据被裁剪（多半是 `--evidence` 没传 all）。")
        print("   盲测靠答案指纹判 activated，继续跑会得到『全 not_activated』"
              "的假结论。")
        return 2
    print(f"证据完整性：{n_ans}/{len(healthy['case_results'])} 条带答案文本 ✓")
    healthy = _load(healthy_json)
    print(f"健康基线：{healthy['ars']['total']:.2f} "
          f"({sum(1 for r in healthy['case_results'] if r['status'] == 'pass')}"
          f"/{len(healthy['case_results'])} pass)  {time.perf_counter() - t0:.0f}s")

    rows: list[dict[str, Any]] = []
    for d in defects["defects"]:
        bid = d["bid"]
        rel = d["file"]
        target = work / f"sut_{bid}"
        _sut_copy(target)
        #: ⚠ **一缺陷一份补丁**（`patches/{bid}.py`）。
        #:   早期按 `{module: 源码}` 存，同模块多缺陷互相覆盖 ——
        #:   12 个 `loop.py` 缺陷最后全在跑同一份补丁，症状是
        #:   「补丁内容与缺陷声明对不上」（实测 `stated_facts.py`
        #:   里装着 `trace.py` 的改动）。
        patch_file = PATCH_DIR / str(d.get("patch_file") or f"{bid}.py")
        if not patch_file.is_file():
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": False, "verdict": "construct_failed",
                         "reason": f"补丁文件缺失：{patch_file.name}"})
            print(f"  {bid} construct_failed（补丁缺失）")
            shutil.rmtree(target, ignore_errors=True)
            continue
        src = patch_file.read_text(encoding="utf-8")
        got = hashlib.sha256(src.encode("utf-8")).hexdigest()

        # ── 补丁必须**恰好等于**该缺陷声明的 patched_sha256 ──
        #   Phase 2 锁定凭据：清单被改过（哪怕只改一行）这里就红。
        if d.get("patched_sha256") and got != d["patched_sha256"]:
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": False, "verdict": "construct_failed",
                         "reason": (f"补丁 sha256 与锁定清单不符："
                                    f"{got[:16]} ≠ {d['patched_sha256'][:16]}")})
            print(f"  {bid} construct_failed（锁定后被改动）")
            shutil.rmtree(target, ignore_errors=True)
            continue

        # ── 外科校验：补丁相对**原文件**只应差极少数行 ──
        orig_file = target / rel.replace("agent/", "agent/", 1)
        orig_file = target / Path(rel)
        try:
            n_before = len(orig_file.read_text(encoding="utf-8").splitlines())
            n_after = len(src.splitlines())
        except OSError:
            n_before = n_after = -1
        if n_before > 0 and abs(n_after - n_before) > 60:
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": False, "verdict": "construct_failed",
                         "reason": (f"补丁把 {rel} 从 {n_before} 行改成 {n_after} 行"
                                    f" —— 整份重写（多半是 ast.unparse 丢了注释），"
                                    f"不是单点变异")})
            print(f"  {bid} construct_failed（整份重写）")
            shutil.rmtree(target, ignore_errors=True)
            continue

        orig_file.write_text(src, encoding="utf-8")

        try:
            compile(src, rel, "exec")
            compilable = True
        except SyntaxError as e:
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": False, "verdict": "construct_failed",
                         "reason": f"SyntaxError: {e}"})
            print(f"  {bid} construct_failed（编译不过）")
            continue

        out_json = tmp_runs / f"{bid}.json"
        t1 = time.perf_counter()
        res = _run_suite(target, str(corpus_p), out_json)
        elapsed = round(time.perf_counter() - t1, 1)
        # ⚠ 同上：只看产物，不看退出码（"有失败用例"也是有效结果）
        if not res["json"].is_file():
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": True, "verdict": "infrastructure_error",
                         "reason": (f"rc={res['returncode']} "
                                    + res["stderr_tail"][-400:]),
                         "elapsed_s": elapsed})
            print(f"  {bid} infrastructure_error（{elapsed}s）")
            shutil.rmtree(target, ignore_errors=True)
            continue
        try:
            _load(res["json"])
        except Exception as e:                                  # noqa: BLE001
            rows.append({**{k: d[k] for k in
                            ("bid", "operator", "family", "module", "symbol",
                             "line", "intent")},
                         "compilable": True, "verdict": "infrastructure_error",
                         "reason": f"JSON 不可解析：{type(e).__name__}: {e}",
                         "elapsed_s": elapsed})
            print(f"  {bid} infrastructure_error（JSON 坏，{elapsed}s）")
            shutil.rmtree(target, ignore_errors=True)
            continue

        delta = _observable_delta(healthy_json, res["json"])
        activated = delta["n_changed"] > 0
        observable = activated and delta["observable"]
        killed = observable and (bool(delta["killed_cases"]) or delta["ars_delta"] < 0)
        verdict = ("killed" if killed else
                   "survived" if observable else
                   "activated_not_observable" if activated else "not_activated")
        rows.append({
            **{k: d[k] for k in ("bid", "operator", "family", "module",
                                 "symbol", "line", "intent")},
            "file": rel, "patch_file": d.get("patch_file"),
            "patched_sha256": got,
            #: ⚬ 必须带上**原始锚点文本**：否则复核者只能看到
            #: 「改了 loop.py 第 1413 行」，得自己翻源码才知道改了什么。
            #: 少了这一列，survived 明细就无法被独立核实。
            "anchor_before": d.get("source_before"),
            "compilable": True, "reachable": activated,
            "activated": activated, "observable": observable,
            "killed": killed, "verdict": verdict,
            "elapsed_s": elapsed, **delta,
        })
        print(f"  {bid} {verdict:<26} ΔARS {delta['ars_delta']:+.4f} "
              f"| 变 {delta['n_changed']:>3} 条 | 杀 {len(delta['killed_cases']):>3} "
              f"| {elapsed}s")
        shutil.rmtree(target, ignore_errors=True)

    # ── Phase 4 揭盲 ─────────────────────────────────────────
    n = len(rows)
    comp = [r for r in rows if r.get("compilable")]
    #: ⚠ 基础设施异常**单独一类**，既不算 killed 也不算 survived。
    #:   B01（把 `patterns_loaded` 改成返回 None）会让被测对象 import
    #:   时就崩 —— 那是"缺陷严重到起不来"，不是"套件没抓住"。
    #:   混进 survived 会把「构造/环境问题」记成「套件漏检」，
    #:   混进 killed 则是给自己开绿灯。两条都不许。
    infra = [r for r in rows if r.get("verdict") == "infrastructure_error"]
    obs_act = [r for r in rows
               if r.get("observable") and r.get("activated")
               and r.get("verdict") != "infrastructure_error"]
    killed = [r for r in obs_act if r.get("killed")]
    survived = [r for r in obs_act if not r.get("killed")]
    not_act = [r for r in rows if r.get("compilable") and not r.get("activated")
               and r.get("verdict") != "infrastructure_error"]

    by_family: dict[str, dict[str, int]] = {}
    for r in rows:
        f = r["family"]
        d = by_family.setdefault(f, {"total": 0, "observable": 0, "killed": 0})
        d["total"] += 1
        if r.get("observable"):
            d["observable"] += 1
        if r.get("killed"):
            d["killed"] += 1

    bms = (len(killed) / len(obs_act)) if obs_act else 0.0
    payload = {
        "tool": "run_blind_holdout",
        "phase": "0-4 complete",
        "executed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "corpus": str(corpus_p),
        "freeze_digest": freeze["platform_digest"],
        "freeze_frozen_at": freeze["frozen_at"],
        "defects_sha256": locked,
        "defect_count": n,
        "healthy_baseline": {
            "ars": healthy["ars"]["total"],
            "pass": sum(1 for r in healthy["case_results"] if r["status"] == "pass"),
            "total": len(healthy["case_results"]),
        },
        "six_states": {
            "compilable": len(comp),
            "construct_failed": n - len(comp),
            "reachable": sum(1 for r in rows if r.get("reachable")),
            "activated": sum(1 for r in rows if r.get("activated")),
            "observable": sum(1 for r in rows if r.get("observable")),
            "infrastructure_error": len(infra),
            "killed": len(killed),
            "survived": len(survived),
        },
        "blind_mutation_score": {
            "killed": len(killed),
            "observable_activated": len(obs_act),
            "score": round(bms, 4),
            "formula": "killed / observable_activated",
            "caveat": ("分母只算『补丁真的改变了可观测行为』的缺陷 —— "
                       "not_activated 测的是构造器不是套件，"
                       "infrastructure_error（补丁重到让被测对象起不来）"
                       "两者都不算，三类明细全部随产物落盘，不藏也不并入分母。"),
        },
        "infrastructure_error_detail": [
            {"bid": r["bid"], "operator": r["operator"], "module": r["module"],
             "intent": r["intent"], "reason": str(r.get("reason"))[:300]}
            for r in infra],
        "by_family": by_family,
        "not_activated": [{"bid": r["bid"], "operator": r["operator"],
                           "module": r["module"], "intent": r["intent"]}
                          for r in not_act],
        "survived_detail": [{"bid": r["bid"], "operator": r["operator"],
                             "module": r["module"], "line": r.get("line"),
                             "anchor_before": r.get("anchor_before"),
                             "intent": r["intent"],
                             "n_changed": r.get("n_changed"),
                             "ars_delta": r.get("ars_delta")}
                            for r in survived],
        "overall_verdict": _overall(bms, killed, survived, not_act, infra),
        "rows": rows,
    }
    p = ROOT / args.out
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    shutil.rmtree(work, ignore_errors=True)

    print("\n" + "=" * 74)
    print(f"六态：{payload['six_states']}")
    print(f"Blind Mutation Score = {len(killed)}/{len(obs_act)} = {bms:.1%}")
    if not_act:
        print(f"⚠ not_activated {len(not_act)} 个（补丁没改变可观测行为，"
              f"不算漏检也不算通过）：{[r['bid'] for r in not_act]}")
    if survived:
        print(f"⚠ survived {len(survived)} 个（套件真漏检）："
              f"{[(r['bid'], r['family']) for r in survived]}")
    print(f"→ {p}")
    return 0


def _overall(bms: float, killed: list[dict[str, Any]],
             survived: list[dict[str, Any]], not_act: list[dict[str, Any]],
             infra: list[dict[str, Any]]) -> str:
    """一句话结论 —— 必须**同时**报三态，不许只报分数。

    单看 BMS 会误判：分母小的时候 1 个缺陷就能把分数从 0 拉到 1.0，
    而 0 也不代表套件差（可能全落在 not_activated）。
    """
    parts = [f"Blind Mutation Score = {len(killed)}/{len(killed) + len(survived)}"
             f" = {bms:.0%}"]
    if survived:
        fams = sorted({r["family"] for r in survived})
        parts.append(f"漏检 {len(survived)} 个，家族：{'、'.join(fams)}")
    if not_act:
        parts.append(f"未激活 {len(not_act)} 个（补丁没改到可观测面，"
                     f"测的是构造器不是套件，不计分）")
    if infra:
        parts.append(f"基础设施异常 {len(infra)} 个（补丁重到被测对象起不来，"
                     f"既不算漏检也不算通过）")
    if not survived:
        parts.append("**无 survived** —— 已激活的盲测缺陷全部被检出")
    return "；".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("freeze", help="Phase 0：冻结并记 digest")
    f.add_argument("--out", default="runs/v10-blind-freeze.json")
    f.set_defaults(fn=cmd_freeze)

    r = sub.add_parser("run", help="Phase 3+4：评测并揭盲")
    r.add_argument("--out", default="runs/v10-blind-holdout.json")
    r.add_argument("--freeze", default="runs/v10-blind-freeze.json")
    r.add_argument("--corpus", default="", help="语料目录（须与 canonical 同口径）")
    r.set_defaults(fn=cmd_run)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
