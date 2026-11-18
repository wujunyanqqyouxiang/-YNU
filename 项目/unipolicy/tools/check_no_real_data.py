# -*- coding: utf-8 -*-
"""交付前合规自检：扫描目标目录，确认不含任何真实院校标识。

    python tools/check_no_real_data.py <待提交目录>

命中即不合格。用于防止真实语料混入 public/ demo/ submission/ release/。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PATTERNS = [
    ("真实校名", re.compile(r"云南大学|云大〔|云大教|云大研|云大学|云大监|云大财|云大招采")),
    ("真实域名", re.compile(r"ynu\.edu\.cn")),
    ("真实地名", re.compile(r"呈贡校区|东陆校区|昆明市")),
    ("内部路径", re.compile(r"知识库-原始")),
    # 本机绝对路径：含用户名，交到评审机器上无意义，且泄露本地环境
    ("本机路径", re.compile(r"[A-Za-z]:\\+Users\\+[^\\/\s\"']+")),
]
SCAN_EXT = {".md", ".json", ".yaml", ".yml", ".py", ".js", ".ts", ".txt", ".html"}
MAX_BYTES = 4 * 1024 * 1024


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print("用法：python tools/check_no_real_data.py <待提交目录>")
        return 2
    root = Path(sys.argv[1])
    if not root.exists():
        print(f"目录不存在：{root}")
        return 2

    hits = []
    self_name = Path(__file__).name
    for p in root.rglob("*"):
        if p.name == self_name:
            continue          # 检测规则本身就含这些字面量，跳过自身
        if not p.is_file() or p.suffix.lower() not in SCAN_EXT:
            continue
        if p.stat().st_size > MAX_BYTES:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for label, rx in PATTERNS:
            m = rx.search(text)
            if m:
                line = text[: m.start()].count("\n") + 1
                ctx = text[max(0, m.start() - 30): m.start() + 40].replace("\n", " ")
                hits.append((label, str(p.relative_to(root)), line, m.group(0), ctx))

    if not hits:
        print(f"✅ 未发现真实院校标识：{root}")
        return 0
    print(f"❌ 发现 {len(hits)} 处真实标识，禁止提交：")
    for label, f, line, kw, ctx in hits[:50]:
        print(f"   [{label}] {f}:{line}  命中「{kw}」  …{ctx}…")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
