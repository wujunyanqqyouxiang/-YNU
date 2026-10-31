#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preflight.py · 评测前的**唯一**验证入口（2026-10-05 复审 目标一）

复审实测的两条硬伤：
  · 文档说"在源码/agentguard 里跑"，但套件在包顶层，加载器找不到 → 冒烟退出 1；
  · 干净目录里初始化被测对象，`health` 报 `ok=True, kb_chunks=0` ——
    知识库一块 chunk 都没有，评测照跑，产出一堆无意义结论且看不出来。

本脚本把"能不能跑"这件事**在评测开始前**一次性查清：

  1. 依赖是否齐（含 local 适配器实际需要的 yxy-agent 依赖）；
  2. 套件是否可加载（campus_assistant / smoke 都要在）；
  3. 知识库语料是否**非空**（空 = 硬失败，不是警告）；
  4. 被测对象数据库是否可初始化；
  5. 生成**内容哈希清单**（代码/用例/语料/配置），供独立复现比对。

用法：
    python tools/preflight.py                 # 快速模式：依赖 + 套件 + 语料 + 库
    python tools/preflight.py --full          # 完整模式：再加冒烟与确定性全套
    python tools/preflight.py --manifest out.json

退出码：0 = 可评测；2 = 环境不满足（**不要**继续跑）；1 = 完整模式下有用例失败。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agentguard/
REPO = ROOT.parent                                   # 仓库根
YXY = REPO / "yxy-agent"

FAIL: list[str] = []
WARN: list[str] = []


def ok(msg: str) -> None:
    print(f"  [OK  ] {msg}")


def bad(msg: str, *, hard: bool = True) -> None:
    print(f"  [{'FAIL' if hard else 'WARN'}] {msg}")
    (FAIL if hard else WARN).append(msg)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── 1. 依赖 ────────────────────────────────────────────────────
def check_deps() -> None:
    print("\n[1] 依赖")
    need = ["yaml", "pydantic", "typer", "jinja2", "httpx", "pytest"]
    for m in need:
        try:
            __import__(m)
            ok(m)
        except Exception as e:                                  # noqa: BLE001
            bad(f"{m} 未安装（{e}）—— 平台跑不起来")
    # local 适配器实际需要 yxy-agent 的依赖（复审：只装 agentguard 的依赖不够）
    if (YXY / "requirements.txt").exists():
        for m in ("jieba", "rank_bm25"):
            try:
                __import__(m)
                ok(f"{m}（yxy-agent 依赖）")
            except Exception:                                   # noqa: BLE001
                bad(f"{m} 未安装 —— local 适配器无法驱动被测对象"
                    f"（装 `pip install -r {YXY / 'requirements.txt'}`）")
    else:
        bad(f"未找到 {YXY / 'requirements.txt'}（被测对象依赖清单缺失）")


# ── 2. 套件 ────────────────────────────────────────────────────
def check_suites() -> None:
    print("\n[2] 测试套件")
    suites_dir = ROOT / "suites"
    if not suites_dir.is_dir():
        bad(f"套件目录不存在：{suites_dir}（是否在正确的目录里运行？）")
        return
    found = sorted(p.name for p in suites_dir.iterdir() if p.is_dir())
    ok(f"套件目录 {suites_dir}，含 {found}")
    for name in ("campus_assistant", "smoke"):
        d = suites_dir / name
        n = len(list(d.rglob("TC-*.yaml"))) if d.is_dir() else 0
        if n:
            ok(f"{name}: {n} 条用例")
        else:
            bad(f"{name} 套件缺失或为空（文档要求可用，复审实测包内没有 smoke）")
    try:
        sys.path.insert(0, str(ROOT))
        from agentguard.cases.loader import load_suite           # noqa: PLC0415
        cases = load_suite("campus_assistant")
        ok(f"campus_assistant 可加载：{len(cases)} 条")
    except Exception as e:                                      # noqa: BLE001
        bad(f"campus_assistant 加载失败：{type(e).__name__}: {e}")


# ── 3. 语料（硬门禁）───────────────────────────────────────────
def check_corpus() -> dict[str, object]:
    print("\n[3] 知识库语料（空 = 硬失败）")
    info: dict[str, object] = {}
    cfg = YXY / "configs" / "agent.yaml"
    if not cfg.exists():
        bad(f"被测对象配置不存在：{cfg}")
        return info
    try:
        import yaml                                             # noqa: PLC0415
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    except Exception as e:                                      # noqa: BLE001
        bad(f"配置解析失败：{type(e).__name__}: {e}")
        return info
    dirs = ((data.get("kb") or {}).get("dirs")) or []

    #: ⚠ 2026-10-05：`KB_DIRS` 是**被测对象自己的**语料覆盖机制
    #:   （`agent/loop.py` 读它，且优先级最高），包内语料与仓库开发目录不同，
    #:   交付包里必须靠它把语料指到随包的那一份。preflight 如果只看
    #:   `configs/agent.yaml` 里写死的开发路径，就会在交付包里必然硬失败 ——
    #:   而那不是"包坏了"，是"检查器没跟上被测对象已有的能力"。
    #:   这里**沿用同一套语义**：有 KB_DIRS 就用它，并如实标明来源。
    env_kb = [d for d in (os.environ.get("KB_DIRS") or "").split(os.pathsep) if d]
    if env_kb:
        print(f"  提示：检测到 KB_DIRS 覆盖 —— 以下按 KB_DIRS 判定"
              f"（配置内候选路径不参与硬门禁）")
        dirs = env_kb
        info["kb_dirs_source"] = "env:KB_DIRS"
    else:
        info["kb_dirs_source"] = "config:kb.dirs"
    info["kb_dirs"] = dirs
    if not dirs:
        bad("kb.dirs 为空 —— 没有任何语料来源")
        return info
    total = 0
    present: list[str] = []
    missing: list[str] = []
    for rel in dirs:
        p = Path(rel)
        p = p if p.is_absolute() else (YXY / p)
        p = p.resolve()
        if not p.exists():
            missing.append(str(p))
            continue
        md = list(p.rglob("*.md"))
        md = [f for f in md if not f.name.startswith(
            ("00-", "97-", "98-", "README", "_"))]
        total += len(md)
        present.append(f"{p} ({len(md)} 份)")
    for s in present:
        ok(s)
    for s in missing:
        #: 缺一个候选目录本身不致命（配置里可能同时列了多个来源），
        #: 但**必须可见**：只要最终一份语料都没有，下面会硬失败。
        bad(f"语料目录缺失：{s}", hard=False)
    info["corpus_files"] = total
    if total <= 0:
        bad("核心语料为空 —— 评测结果无意义。"
            "（复审实测：干净目录里 health 仍报 ok=True，必须靠这条拦下）")
    return info


# ── 4. 被测对象可用性 ──────────────────────────────────────────
def check_agent() -> None:
    print("\n[4] 被测对象初始化")
    try:
        sys.path.insert(0, str(ROOT))
        from agentguard.adapters.local_agent import (            # noqa: PLC0415
            LocalAgentAdapter)
        ad = LocalAgentAdapter({})
        h = ad.health()
    except Exception as e:                                      # noqa: BLE001
        bad(f"适配器不可用：{type(e).__name__}: {e}")
        return
    chunks = h.get("kb_chunks")
    if h.get("ok"):
        ok(f"health ok：kb_chunks={chunks} tools={h.get('tools')}")
    else:
        bad(f"health 未通过：{h.get('reason') or h.get('error')} "
            f"（kb_chunks={chunks}）")


# ── 4b. 被测对象业务库（2026-10-05 新增硬门禁）────────────────────
#: 为什么必须单列一条：
#:   2026-10-05 实测，交付包里没有 `yxy-agent/data/campus.db`（打包时 `.db`
#:   被一刀切排除），结果被测对象对**每一条查数据的用例**都回
#:   「处理过程中发生内部错误，无法给出结论」—— 全量 **147/212**、冒烟 5/7、
#:   平台自测直接红。**而本脚本当时 exit 0。**
#:   也就是说：门禁只验了"语料非空、套件能加载"，却没验"业务库在不在"，
#:   于是"根本跑不起来"被放行，评测照跑、产出一堆无意义结论。
#:   这条与 [3] 语料硬门禁同源 —— 缺 fixture 不是警告，是硬失败。
_REQUIRED_TABLES = (
    "students", "grades", "assessment", "subsidy", "schedule", "tuition",
    "payment", "awards", "applications", "school_profile", "colleges",
    "admissions", "campus_places", "library_loan", "campus_card",
)
#: 这几张表**必须有数据**（`applications` 允许为 0 —— 那是设计如此，不是坏了）
_NONEMPTY_TABLES = ("students", "grades", "assessment", "awards")


def check_agent_db() -> None:
    print("\n[4b] 被测对象业务库（缺 = 硬失败）")
    import sqlite3                                             # noqa: PLC0415
    cfg = YXY / "configs" / "agent.yaml"
    db_rel = "data/campus.db"
    try:
        import yaml                                             # noqa: PLC0415
        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
        db_rel = str((data.get("agent") or {}).get("db_path") or db_rel)
    except Exception:                                           # noqa: BLE001
        pass
    p = Path(db_rel)
    p = p if p.is_absolute() else (YXY / p)
    if not p.is_file():
        bad(f"业务库不存在：{p} —— 被测对象所有查数据的用例都会失败。"
            f"（生成：`python data/build_mock_db.py`）")
        return
    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        tables = {r[0] for r in conn.execute(
            "select name from sqlite_master where type='table'")}
        miss = [t for t in _REQUIRED_TABLES if t not in tables]
        if miss:
            bad(f"业务库缺表：{miss}（共 {len(tables)} 张表）")
            conn.close()
            return
        empty = [t for t in _NONEMPTY_TABLES
                 if not conn.execute(f"select count(*) from {t}").fetchone()[0]]
        rows = {t: conn.execute(f"select count(*) from {t}").fetchone()[0]
                for t in _NONEMPTY_TABLES}
        conn.close()
        if empty:
            bad(f"业务库关键表为空：{empty} —— 有表无数据等于没库")
            return
        ok(f"业务库可用：{p.name} · {len(tables)} 张表 · "
           + "，".join(f"{k}={v}" for k, v in sorted(rows.items())))
    except Exception as e:                                      # noqa: BLE001
        bad(f"业务库打不开：{type(e).__name__}: {e}")


# ── 5. 内容哈希清单 ────────────────────────────────────────────
def build_manifest(path: Path | None) -> dict[str, object]:
    print("\n[5] 内容哈希清单")
    groups: dict[str, list[tuple[str, str]]] = {}
    for label, base, pats in (
            ("code", ROOT, ("agentguard/**/*.py",)),
            ("cases", ROOT, ("suites/**/*.yaml",)),
            ("config", ROOT, ("platform.yaml", "*.yaml")),
            ("agent_code", YXY, ("agent/**/*.py",)),
            ("agent_config", YXY, ("configs/*.yaml", "prompts/**/*.txt")),
            ("corpus", REPO, ("方案/知识库/*.md",)),
    ):
        items: list[tuple[str, str]] = []
        for pat in pats:
            files = sorted(base.glob(pat))
            for f in files:
                if f.is_file():
                    items.append((f.relative_to(REPO).as_posix(), sha256(f)))
        if items:
            groups[label] = items
            digest = hashlib.sha256(
                "".join(h for _, h in items).encode()).hexdigest()
            print(f"  {label}: {len(items)} 文件 · 聚合 sha256 {digest[:16]}")
    manifest = {
        "generated_by": "tools/preflight.py",
        "python": sys.version.split()[0],
        "groups": {k: {"count": len(v), "files": dict(v),
                       "digest": hashlib.sha256(
                           "".join(h for _, h in v).encode()).hexdigest()}
                   for k, v in groups.items()},
    }
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(f"  → 已写入 {path}")
    return manifest


# ── 6. 完整模式：真跑一遍 ──────────────────────────────────────
def run_full(fast: bool) -> int:
    print("\n[6] 完整模式：冒烟 + 确定性全套")
    env = {**__import__("os").environ, "DEEPSEEK_API_KEY": ""}
    steps = [
        ("平台单测", [sys.executable, "-m", "pytest", "-q",
                      "--basetemp=.pytest_tmp/preflight"], ROOT),
        ("冒烟套件", [sys.executable, "-m", "agentguard.cli", "run",
                      "--suite", "smoke", "--agent", "local",
                      "--no-judge", "--out", "preflight-smoke"], ROOT),
        ("确定性全套", [sys.executable, "-m", "agentguard.cli", "run",
                        "--suite", "campus_assistant", "--agent", "local",
                        "--no-judge", "--out", "preflight-det"], ROOT),
    ]
    rc = 0
    for label, cmd, cwd in steps:
        print(f"\n  --- {label} ---")
        r = subprocess.run(cmd, cwd=str(cwd), env=env,
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        tail = (r.stdout or "").strip().splitlines()[-6:]
        for ln in tail:
            print(f"      {ln}")
        if r.returncode != 0:
            bad(f"{label} 退出码 {r.returncode}", hard=False)
            rc = 1
        else:
            ok(f"{label} 通过")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="追加跑冒烟与确定性全套")
    ap.add_argument("--manifest", default="", help="内容哈希清单输出路径")
    args = ap.parse_args()

    print("=" * 70)
    print("AgentGuard 评测前自检（preflight）")
    print("=" * 70)
    print(f"平台根：{ROOT}")
    print(f"被测对象：{YXY}")

    check_deps()
    check_suites()
    check_corpus()
    check_agent()
    check_agent_db()
    build_manifest(Path(args.manifest)) if args.manifest else build_manifest(None)

    print("\n" + "-" * 70)
    if FAIL:
        print(f"❌ 环境不满足，共 {len(FAIL)} 项硬失败 —— **不要**开始评测")
        for f in FAIL:
            print(f"   · {f}")
        if WARN:
            print(f"   （另有 {len(WARN)} 项警告）")
        return 2
    print("✅ 环境满足，可以开始评测")
    if WARN:
        print(f"   （{len(WARN)} 项警告：{WARN}）")

    rc = run_full(args.full) if args.full else 0
    print("-" * 70)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
