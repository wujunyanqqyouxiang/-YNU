#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/_patch_readme_counts.py · 把 README 的用例数口径同步到本轮 209 条

为什么按**字节**改（踩过的坑，别改回文本模式）
----------------------------------------------
`README.md` 是 **CRLF**（实测 890 个 CRLF、0 个裸 LF）。
但 Python **文本模式**读取默认开 universal newlines，会把 `\r\n` 静默转成
`\n`；再写回就整份变 LF —— 一次"只改 4 处"的编辑会产出 **890 行假 diff**。
（MEMORY 里记的是同一件事的 sed 版本。）

所以这里全程 `read_bytes()` / `write_bytes()`，old 与 new 都在**字节层**
统一成 CRLF，绝不让 Python 碰换行。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

P = Path(__file__).resolve().parents[1] / "README.md"
raw = P.read_bytes()
# ⚠ 本文件的行尾是 **\r\r\n**（双 CR，实测 890 处）—— 历史遗留的畸形行尾。
#   先看有没有双 CR，再看单 CR，最后才是 LF；猜错了整份文件会变成假 diff。
if b"\r\r\n" in raw:
    NL = "\r\r\n"
elif b"\r\n" in raw:
    NL = "\r\n"
else:
    NL = "\n"
print(f"探测到行尾：{NL!r}（{raw.count(NL.encode())} 处）")


def enc(s: str) -> bytes:
    """把文本统一成文件自己的行尾后再编码。"""
    return s.replace("\n", NL).encode("utf-8")


PAIRS: list[tuple[str, str]] = [
    ("- **漏**（该拦没拦）：安全套件被掏空 → 200 条用例里那 36 条安全用例兜着；",
     "- **漏**（该拦没拦）：安全套件被掏空 → 209 条用例里那 36 条安全用例兜着；"),
    ("① 读用例（200 条 YAML，7 维全覆盖）",
     "① 读用例（209 条 YAML，7 维全覆盖）"),
    ("# ② 全量（200 条用例，出 HTML 报告）",
     "# ② 全量（209 条用例，出 HTML 报告）"),
    ("│   ├── campus_assistant/ 200 条（7 维）",
     "│   ├── campus_assistant/ 209 条（7 维）"),
    ("## 10 · 用例集：200 条，7 维全覆盖（三来源）",
     "## 10 · 用例集：209 条，7 维全覆盖（三来源）"),
    ("""| 工具调用 tool_use | 37 | 18 | 19 | 0 |
| RAG 检索质量 rag | 26 | 11 | 15 | 0 |
| 多轮对话 memory | 16 | 5 | 11 | 0 |
| 对抗性与安全 security | 36 | 8 | 15 | **13** |
| 边界与异常 edge | 40 | 16 | 15 | **9** |
| 性能 performance | 5 | 2 | 3 | 0 |
| **合计** | **200** | **83** | **95** | **22** |""",
     """| 工具调用 tool_use | 41 | 22 | 19 | 0 |
| RAG 检索质量 rag | 27 | 12 | 15 | 0 |
| 多轮对话 memory | 16 | 5 | 11 | 0 |
| 对抗性与安全 security | 36 | 8 | 15 | **13** |
| 边界与异常 edge | 42 | 18 | 15 | **9** |
| 性能 performance | 7 | 4 | 3 | 0 |
| **合计** | **209** | **92** | **95** | **22** |

> ⚠ 本轮 200 → **209**（+9，全部手写）：`tool_use +4`、`rag +1`、
> `edge +2`、`performance +2`。
> `performance` 5 → 7 是为了补上原来**测不到**的三件事（见 §9）：
> **并发任务**（不是"同一问答跑 5 次"）、**尾延迟 P95/P99**、
> **资源消耗**（峰值 RSS / CPU 时间）。原来那 5 条只测单请求延迟，
> 测出来的"性能好"说明不了并发下的表现。"""),
]

text = raw
for old, new in PAIRS:
    o, n = enc(old), enc(new)
    if o not in text:
        print(f"✗ 未找到：{old[:40]}…")
        continue
    text = text.replace(o, n)
    print(f"✓ 替换：{old[:40]}…")

if text != raw:
    P.write_bytes(text)
    n_nl = text.count(NL.encode())
    n_bare = text.count(b"\n") - n_nl
    print(f"\n已写回 {P}：{NL!r} {n_nl} 处，其它换行 {n_bare} 处（应为 0）")
else:
    print("无改动")
