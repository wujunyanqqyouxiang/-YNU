#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/check_no_secrets.py · 交付前密钥自检（命中即不合格）

    python tools/check_no_secrets.py <目录 | .zip>

为什么需要它
------------
本项目有一条硬约束「真实院校标识绝不进入产物」，对应
`unipolicy/tools/check_no_real_data.py`。但**密钥是另一类泄漏**，而且更致命：
校名泄露是合规问题，Key 泄露是**账户被盗刷**。

于是单独做这一条，判据与真实标识那一条完全独立，互不替代。

⚠ **扫描器自身的纪律：只打印掩码，绝不打印原文。**
一个泄漏检查工具如果把密钥原样打在终端上，它就变成了新的泄漏源
（终端回滚、CI 日志、截图分享都会带走）。所以下面所有输出都走 `_mask()`。

判据
----
  A. 文件名：`.env` / `.env.*`（`.env.example` 是模板，豁免）
  B. 文件内容：`sk-xxxx` 形态的 Key、`api_key=xxx` 形态的赋值、
     `Authorization: Bearer xxx`
  C. 不该出现在交付包里的目录：`.judge_cache/` `__pycache__/` `.pytest_cache/`
     `.rerun_backup_*/`（不是密钥，但同样是"内部产物混入交付"）

退出码：0 干净 / 1 命中 / 2 用法错误。可直接挂 CI 与打包脚本。
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                        # noqa: BLE001
    pass

#: 内容判据
CONTENT_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("DeepSeek / OpenAI 形态 Key", re.compile(r"sk-[A-Za-z0-9_\-]{16,}")),
    ("密钥赋值", re.compile(
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|password)"
        r"\s*[=:]\s*[\"']?([A-Za-z0-9_\-]{12,})")),
    ("Authorization 头", re.compile(
        r"(?i)authorization\s*[:=]\s*bearer\s+[A-Za-z0-9._\-]{12,}")),
]

#: 文件名判据（精确名 / 前缀）
BAD_NAMES = {".env", ".env.local", ".env.production", "credentials",
             "secrets.yaml", "secrets.yml", "secrets.json"}
BAD_SUFFIX = (".pem", ".key", ".p12", ".pfx")

#: 不该进包的内部目录（不是密钥，但同样属于"内部产物混入"）
BAD_DIRS = {".judge_cache", "__pycache__", ".pytest_cache", ".git", ".venv"}
BAD_DIR_PREFIX = (".rerun_backup_",)

SCAN_EXT = {".md", ".json", ".yaml", ".yml", ".py", ".js", ".ts", ".txt",
            ".html", ".cfg", ".ini", ".toml", ".env", ".sh", ".ps1", ".bat"}
MAX_BYTES = 4 * 1024 * 1024


def _mask(s: str) -> str:
    """只留前 3 位与长度——足够定位，不足以复用。"""
    s = s.strip()
    if len(s) <= 6:
        return f"{s[0]}***(len={len(s)})"
    return f"{s[:3]}***{s[-1:]}(len={len(s)})"


def scan_bytes(text: str, where: str, hits: list[tuple[str, str, str]]) -> None:
    for label, rx in CONTENT_PATTERNS:
        for m in rx.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            hits.append((f"{where}:{line}", label, _mask(m.group(0))))


def scan_path(root: Path, hits: list[tuple[str, str, str]],
              notes: list[str]) -> None:
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in BAD_DIRS or part.startswith(BAD_DIR_PREFIX)
               for part in rel.parts):
            if p.is_dir() and (p.name in BAD_DIRS
                               or p.name.startswith(BAD_DIR_PREFIX)):
                notes.append(f"内部目录混入：{rel}/（{p.name}）")
            continue
        if not p.is_file():
            continue
        if p.name in BAD_NAMES or p.name.endswith(BAD_SUFFIX):
            hits.append((str(rel), "敏感文件名", p.name))
            continue
        if p.name.startswith(".env.") and p.name != ".env.example":
            hits.append((str(rel), "敏感文件名", p.name))
            continue
        if p.suffix.lower() not in SCAN_EXT and p.name != ".env":
            continue
        if p.stat().st_size > MAX_BYTES:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:                                # noqa: BLE001
            continue
        scan_bytes(text, str(rel), hits)


def scan_zip(zp: Path, hits: list[tuple[str, str, str]],
             notes: list[str]) -> None:
    with zipfile.ZipFile(zp) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            parts = Path(info.filename).parts
            if any(x in BAD_DIRS or x.startswith(BAD_DIR_PREFIX)
                   for x in parts):
                continue
            if name in BAD_NAMES or (name.startswith(".env.")
                                     and name != ".env.example"):
                hits.append((info.filename, "敏感文件名", name))
                continue
            if Path(name).suffix.lower() not in SCAN_EXT:
                continue
            if info.file_size > MAX_BYTES:
                continue
            try:
                text = z.read(info).decode("utf-8", errors="ignore")
            except Exception:                            # noqa: BLE001
                continue
            scan_bytes(text, info.filename, hits)


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：python tools/check_no_secrets.py <目录 | .zip>")
        return 2
    target = Path(sys.argv[1])
    if not target.exists():
        print(f"✗ 不存在：{target}")
        return 2

    hits: list[tuple[str, str, str]] = []
    notes: list[str] = []
    if target.is_dir():
        scan_path(target, hits, notes)
    elif target.suffix.lower() == ".zip":
        scan_zip(target, hits, notes)
    else:
        print(f"✗ 只支持目录或 .zip：{target}")
        return 2

    print(f"扫描：{target}")
    print(f"内容判据 {len(CONTENT_PATTERNS)} 条 ｜ 文件名判据 "
          f"{len(BAD_NAMES) + 1} 类 ｜ 内部目录 {len(BAD_DIRS)} 类\n")

    for where, label, snip in hits:
        print(f"  ❌ {where}\n     {label}：{snip}")
    for n in notes:
        print(f"  ⚠  {n}")

    if hits:
        print(f"\n❌ 命中 {len(hits)} 处 —— **不合格**，交付前必须清掉。")
        print("   注：只显示掩码。清掉后请去服务商后台**轮换**该密钥——")
        print("       泄漏过一次就无法撤回，删除文件不等于收回。")
        return 1
    if notes:
        print(f"\n⚠ 无密钥泄漏，但有 {len(notes)} 处内部目录混入，建议一并清理。")
        return 0
    print("✅ 未发现密钥或内部产物混入，可以交付。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
