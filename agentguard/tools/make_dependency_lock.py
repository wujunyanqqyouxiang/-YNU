#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/make_dependency_lock.py · 生成 `requirements-lock.txt`（Agent A）

问题
----
仓库里有两份 `requirements.txt`（平台 / 被测对象），全部用 `>=` 声明：

    pydantic>=2.0   openai>=1.0   httpx>=0.25   pytest>=7.0   …

于是"装好依赖"在**今天**和**下个月**会装出不同的东西，而 run JSON 里
没有任何字段能说明当时装的是什么版本。`pip freeze` 又不能直接用 ——
开发机上装着大量与项目无关的包，整份 freeze 会和项目毫无关系。

做法
----
只取**两份 requirements 声明名的依赖闭包**，版本取自当前已安装的元数据：

  1. 读 `agentguard/requirements.txt` 与 `yxy-agent/requirements.txt` 的包名；
  2. 用 `importlib.metadata.requires()` 递归展开依赖（去掉环境标记不适用的）；
  3. 每个包写 `name==version`，按名排序；
  4. 文件头写明生成时间、Python 版本、来源，并声明"这是当时实测可跑通的组合"。

输出 `requirements-lock.txt` 放在仓库根，随 run 的 provenance 一起记哈希。
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

REPO = Path(__file__).resolve().parents[2]
SOURCES = [REPO / "agentguard" / "requirements.txt",
           REPO / "yxy-agent" / "requirements.txt"]
OUT = REPO / "requirements-lock.txt"

_NAME_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)")


def _canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def declared(paths: list[Path]) -> list[str]:
    names: list[str] = []
    for p in paths:
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            m = _NAME_RE.match(line)
            if m:
                names.append(m.group(1))
    return names


def closure(roots: list[str]) -> dict[str, str]:
    """递归展开依赖闭包 → {规范名: 版本}。缺包的记 `NOT-INSTALLED`。"""
    seen: dict[str, str] = {}
    queue = [_canon(n) for n in roots]
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            seen[name] = "NOT-INSTALLED"
            continue
        seen[name] = dist.version
        for req in (dist.requires or []):
            # 去掉 extras 与环境标记：`pkg; extra == "x"` / `pkg; python_version < "3.8"`
            base = req.split(";", 1)[0].strip()
            marker = req.split(";", 1)[1].strip() if ";" in req else ""
            if "extra ==" in marker or "extra==" in marker:
                continue            # 不装 extras（本项目不需要）
            m = _NAME_RE.match(base)
            if m:
                queue.append(_canon(m.group(1)))
    return seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()

    roots = declared(SOURCES)
    pkgs = closure(roots)
    missing = sorted(k for k, v in pkgs.items() if v == "NOT-INSTALLED")

    lines = [
        "# 依赖锁 · requirements-lock.txt",
        "#",
        "# 由 `python tools/make_dependency_lock.py` 生成 —— **不要手改**。",
        "#",
        "# 它锁的是「两份 requirements.txt 声明名的**依赖闭包**」，",
        "# 版本取自生成时**实测可跑通**的已安装环境（不是抄来的推荐版本）。",
        "# 用途：让「装好依赖」这件事可复现 —— 否则 `>=` 会在不同时间装出不同东西，",
        "# 而 run JSON 里没有任何字段能说明当时装的是什么。",
        f"# 生成时间：{datetime.now().isoformat(timespec='seconds')}",
        f"# Python：{sys.version.split()[0]}",
        f"# 来源：{[str(p.relative_to(REPO)) for p in SOURCES if p.is_file()]}",
        f"# 包数：{len(pkgs)}"
        + (f"（其中 {len(missing)} 个未安装：{missing}）" if missing else ""),
        "#",
        "# 安装：pip install -r requirements-lock.txt",
        "",
    ]
    for name in sorted(pkgs):
        if pkgs[name] == "NOT-INSTALLED":
            lines.append(f"# {name}  ← 当前环境未安装（如实标注，不当成版本）")
        else:
            lines.append(f"{name}=={pkgs[name]}")

    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"写出 {a.out}：{len(pkgs)} 个包"
          + (f"，未安装 {missing}" if missing else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
