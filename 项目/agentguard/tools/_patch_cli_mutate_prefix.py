#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 `mutate` 命令加 --out-prefix。

原先 `mutate --fault F12` 把产物硬编码写成 `runs/healthy.json` + `runs/F12.json`
—— 与 `mutate-all` 的 `v2-mut-` 之类前缀产物完全不是一回事，却会互相覆盖：
v2-llm-F12 就是这么"看起来有、实际对不上"的（复审 P1-4）。
统一成与 `mutate-all` 一致的 `--out-prefix`。
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "agentguard" / "cli.py"
d = P.read_bytes()
n = 0

OLD1 = (
    '    no_judge: bool = typer.Option(False, "--no-judge"),\r\n'
    '):\r\n'
    '    """注入单个故障，与健康版对比。"""\r\n'
).encode()
NEW1 = (
    '    no_judge: bool = typer.Option(False, "--no-judge"),\r\n'
    '    out_prefix: str = typer.Option(\r\n'
    '        "", "--out-prefix",\r\n'
    '        help="产物文件名前缀（如 v5-llm-）。**不要留空** —— 默认名 healthy/F12 "\r\n'
    '             "会覆盖既有基线，让 Δ 的分子分母来自不同版本（复审 P1-4）。"),\r\n'
    '):\r\n'
    '    """注入单个故障，与健康版对比。"""\r\n'
).encode()
assert d.count(OLD1) == 1, f"OLD1 命中 {d.count(OLD1)} 次"
d = d.replace(OLD1, NEW1); n += 1

OLD2 = (
    '    _dump_run(healthy, _out_dir(platform, "runs_dir"), "healthy")\r\n'
    '    _dump_run(variant, _out_dir(platform, "runs_dir"), fault)\r\n'
).encode()
NEW2 = (
    '    _dump_run(healthy, _out_dir(platform, "runs_dir"), f"{out_prefix}healthy")\r\n'
    '    _dump_run(variant, _out_dir(platform, "runs_dir"), f"{out_prefix}{fault}")\r\n'
).encode()
assert d.count(OLD2) == 1, f"OLD2 命中 {d.count(OLD2)} 次"
d = d.replace(OLD2, NEW2); n += 1

# 报告名同样跟随前缀，否则报告与 JSON 又对不上
OLD3 = (
    '        write_reports(healthy, _out_dir(platform, "reports_dir"),\r\n'
    '                      name="healthy", formats=fmts)\r\n'
).encode()
NEW3 = (
    '        write_reports(healthy, _out_dir(platform, "reports_dir"),\r\n'
    '                      name=f"{out_prefix}healthy", formats=fmts)\r\n'
).encode()
c3 = d.count(OLD3)
assert c3 == 1, f"OLD3 命中 {c3} 次"
d = d.replace(OLD3, NEW3); n += 1

OLD4 = (
    '                                name=fault, formats=fmts, mutation=rows,\r\n'
).encode()
NEW4 = (
    '                                name=f"{out_prefix}{fault}", formats=fmts,\r\n'
    '                                mutation=rows,\r\n'
).encode()
c4 = d.count(OLD4)
assert c4 == 1, f"OLD4 命中 {c4} 次"
d = d.replace(OLD4, NEW4); n += 1

P.write_bytes(d)
print(f"patched cli.py ({n} 处)")
