#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_release.py · 一键构建交付包（ZIP）

作用
----
把「评审机解压即可跑」所需的东西收进一个 ZIP，并在**打包后**自动跑合规自检。

包含：
  yxy-agent/           智能体全部源码、配置、提示词、脚本
  方案/知识库/          7 份精编制度（事实基准，脱敏）
  知识库-脱敏/          全量脱敏语料（版本图与扩展域检索）
  README.md / 实现说明.md / stage3_faults_notes.md

收录策略：**白名单优先**。只复制 INCLUDE_TOPLEVEL 里明确列出的三个目录；
仓库内其它一切（内部真实语料、采集原始材料、真实标识词表等）默认不进包——
这样连"不该进包"的目录名都不必写进源码，避免合规扫描命中脚本自身。

在此之上再排除：
  _脱敏校验报告.json      脱敏审计产物，正文含真实校名字面量
  .env / __pycache__ / .pyc / _audit_out / .git / campus.db（可重建）
  语料目录下的 00-/97-/98-/README/_ 前缀文件（检索层同样跳过）
  yxy-agent/tools/        构建与审计脚本（内部工具）

用法：
  python yxy-agent/tools/build_release.py                 # 默认输出到 dist/
  python yxy-agent/tools/build_release.py --out 交付物/    # 指定输出目录
  python yxy-agent/tools/build_release.py --no-zip        # 只整理目录，不打 ZIP

退出码：0=成功且合规自检通过；1=合规自检命中；2=用法/环境错误
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # 仓库根

# ── 收录策略：**白名单优先**（安全默认值）──
# 只复制下面明确列出的三个顶层目录，仓库里其它一切（含内部真实语料、
# 采集原始材料、标识词表等）**默认不进交付包**。
#
# 为什么不写 FORBIDDEN 黑名单：黑名单必须把内部目录名写进源码，
# 而本脚本自身也会被合规扫描命中。白名单天然不需要列举那些名字。
INCLUDE_TOPLEVEL = [
    "yxy-agent",          # 智能体源码（其 tools/ 子目录另行排除）
    "方案/知识库",         # 7 份精编制度（事实基准，脱敏）
    "知识库-脱敏",         # 全量脱敏语料
]

# 各类缓存与构建产物（不含任何标识名，可安全内置）
FORBIDDEN_DIRS = {".git", "__pycache__", "_audit_out", "node_modules", ".venv", "venv"}
FORBIDDEN_FILES = {
    ".env",                       # 可能含 API Key
    "_脱敏校验报告.json",           # 脱敏审计产物：正文写着真实校名字面量
}
# 知识库目录下的内部文件前缀（与 rag.py 的 skip_name_prefixes 一致，
# 检索层也跳过它们，所以排除不影响功能）
KB_INTERNAL_PREFIX = ("00-", "97-", "98-", "README", "_")
FORBIDDEN_SUFFIX = {".pyc", ".pyo", ".db", ".log", ".zip"}

# ── 必须打进包的内容 ──
REQUIRED = [
    "yxy-agent/agent",
    "yxy-agent/configs",
    "yxy-agent/prompts",
    "yxy-agent/scripts",
    "yxy-agent/data/build_mock_db.py",
    "yxy-agent/data/campus_activities.json",
    "yxy-agent/server.py",
    "yxy-agent/cli.py",
    "yxy-agent/requirements.txt",
    "yxy-agent/README.md",
    "yxy-agent/实现说明.md",
    "yxy-agent/stage3_faults_notes.md",
]


def _copied_count(build_dir: Path) -> int:
    return sum(1 for _ in build_dir.rglob("*") if _.is_file())


def _copy_tree(src: Path, dst: Path, *, is_kb: bool = False,
               skip_subdir: str | None = None) -> int:
    n = 0
    dst.mkdir(parents=True, exist_ok=True)
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if any(part in FORBIDDEN_DIRS for part in rel.parts):
            continue
        if skip_subdir and skip_subdir in rel.parts[:-1]:
            continue
        if p.is_dir():
            continue
        if p.name in FORBIDDEN_FILES or p.suffix.lower() in FORBIDDEN_SUFFIX:
            continue
        if is_kb and (p.name.startswith(KB_INTERNAL_PREFIX)
                      or any(part.startswith(KB_INTERNAL_PREFIX) for part in rel.parts[:-1])):
            # 语料目录下的索引/说明/审计文件：检索层同样跳过，排除不影响功能
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)
        n += 1
    return n


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="构建云小助交付包")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="输出目录（默认 dist/）")
    ap.add_argument("--name", default="云小助-被测智能体", help="ZIP 文件名前缀")
    ap.add_argument("--no-zip", action="store_true", help="只整理目录，不打 ZIP")
    args = ap.parse_args()

    out_dir = Path(args.out)
    build_dir = out_dir / args.name
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("云小助 · 交付包构建")
    print("=" * 70)

    total = 0
    # 1) 智能体源码（**不含 tools/**：构建与审计脚本是内部工具，
    #    且其 FORBIDDEN_DIRS 里写着真实目录名，不能进交付物）
    total += _copy_tree(ROOT / "yxy-agent", build_dir / "yxy-agent",
                        skip_subdir="tools")
    print(f"  ✅ yxy-agent/            （{_copied_count(build_dir / 'yxy-agent')} 文件"
          f"，已排除内部 tools/）")

    # 2) 脱敏语料（知识库），取自白名单
    for sub in INCLUDE_TOPLEVEL[1:]:
        src = ROOT / sub
        if not src.exists():
            print(f"  ⚠️  跳过（不存在）：{sub}")
            continue
        dst = build_dir / sub
        n = _copy_tree(src, dst, is_kb=True)
        print(f"  ✅ {sub}/  （{n} 文件，已排除内部索引/审计文件）")
        total += n

    # 3) 缺件检查
    print("\n[缺件检查]")
    missing = [r for r in REQUIRED if not (build_dir / r).exists()]
    if missing:
        for m in missing:
            print(f"  ❌ 缺少：{m}")
        return 2
    print(f"  ✅ 必需项 {len(REQUIRED)} 项齐全")

    # 4) 合规自检（**打包之后**跑，最真实）
    print("\n[合规自检] 真实院校标识 / 内部路径")
    checker = ROOT / "tools" / "check_no_real_data.py"
    if not checker.exists():
        checker = ROOT / "unipolicy" / "tools" / "check_no_real_data.py"
    if checker.exists():
        import subprocess
        r = subprocess.run([sys.executable, str(checker), str(build_dir)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        print("  " + (r.stdout or "").strip().replace("\n", "\n  "))
        if r.returncode != 0:
            print("\n❌ 合规自检命中，交付包已生成但**禁止提交**。")
            return 1
    else:
        print("  ⚠️  未找到 check_no_real_data.py，跳过（请手工确认）")

    # 5) 打 ZIP
    zip_path = None
    if not args.no_zip:
        zip_path = out_dir / f"{args.name}.zip"
        if zip_path.exists():
            zip_path.unlink()
        shutil.make_archive(str(zip_path.with_suffix("")), "zip",
                            root_dir=build_dir)
        size_mb = zip_path.stat().st_size / 1024 / 1024
        print(f"\n[打包] {zip_path}  （{size_mb:.1f} MB，{total} 文件）")

    print("\n" + "=" * 70)
    print("构建完成。评审机解压后：")
    print("  pip install -r yxy-agent/requirements.txt")
    print("  python yxy-agent/data/build_mock_db.py")
    print("  python yxy-agent/server.py            # FastAPI @ 127.0.0.1:8100")
    print("  python yxy-agent/scripts/smoke.py     # 22 断言")
    print("  python yxy-agent/scripts/stage2_tools.py   # 17 断言")
    print("  python yxy-agent/scripts/stage3_faults.py  # 变异测试 DR")
    print("  python yxy-agent/scripts/e2e_service.py    # 服务层 31 断言")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
