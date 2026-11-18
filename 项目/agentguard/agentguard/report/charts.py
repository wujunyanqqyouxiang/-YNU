#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report/charts.py · 纯手写 SVG 图表

**为什么不用 Plotly**：docs/02 §12 建议 Plotly，但"自包含 HTML、不依赖外网"
是更硬的约束——Plotly 内嵌需要约 3.5 MB 的 JS，且离线环境下 CDN 一定失败。
手写 SVG：
  * 报告体积 < 200 KB，双击即开，断网可看
  * 无任何外部请求，评审机不会因网络问题看到空白页
代价是交互性弱（无 hover tooltip），对评审报告来说可以接受。
"""
from __future__ import annotations

import math
from typing import Any

# 六维雷达图
_RADAR_LABELS = ["功能准确性", "工具调用", "知识忠实度",
                 "记忆一致性", "安全鲁棒性", "性能表现"]
_RADAR_KEYS = ["functional", "tool_use", "rag", "memory", "security", "performance"]


def radar_svg(scores: dict[str, float], *, size: int = 320,
              max_val: float = 100.0,
              compare: dict[str, float] | None = None,
              color: str = "#2563eb",
              compare_color: str = "#dc2626") -> str:
    """六维雷达图。可叠加 compare（A/B 对比用）。"""
    n = len(_RADAR_KEYS)
    cx = cy = size / 2
    r = size / 2 - 52
    rings = [0.25, 0.5, 0.75, 1.0]

    def pt(i: int, ratio: float) -> tuple[float, float]:
        ang = -math.pi / 2 + 2 * math.pi * i / n
        return cx + r * ratio * math.cos(ang), cy + r * ratio * math.sin(ang)

    parts: list[str] = [
        f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="ARS 六维雷达图">']
    # 网格
    for ring in rings:
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in
                       (pt(i, ring) for i in range(n)))
        parts.append(f'<polygon points="{pts}" fill="none" stroke="#e2e8f0" '
                     f'stroke-width="1"/>')
    for i in range(n):
        x, y = pt(i, 1.0)
        parts.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x:.1f}" y2="{y:.1f}" '
                     f'stroke="#e2e8f0" stroke-width="1"/>')
    # 数据面
    def poly(d: dict[str, float], stroke: str, fill: str) -> str:
        pts = " ".join(
            f"{x:.1f},{y:.1f}" for x, y in
            (pt(i, max(0.0, min(1.0, float(d.get(k, 0.0)) / max_val)))
             for i, k in enumerate(_RADAR_KEYS)))
        return (f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" '
                f'stroke-width="2"/>')

    if compare:
        parts.append(poly(compare, compare_color, "rgba(220,38,38,0.12)"))
    parts.append(poly(scores, color, "rgba(37,99,235,0.18)"))
    # 顶点
    for i, k in enumerate(_RADAR_KEYS):
        x, y = pt(i, max(0.0, min(1.0, float(scores.get(k, 0.0)) / max_val)))
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>')
    # 标签
    for i, label in enumerate(_RADAR_LABELS):
        x, y = pt(i, 1.22)
        anchor = "middle"
        if x > cx + 6:
            anchor = "start"
        elif x < cx - 6:
            anchor = "end"
        val = float(scores.get(_RADAR_KEYS[i], 0.0))
        parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="11" '
                     f'text-anchor="{anchor}" fill="#334155">{label}</text>')
        parts.append(f'<text x="{x:.1f}" y="{y + 13:.1f}" font-size="10" '
                     f'text-anchor="{anchor}" fill="#64748b">{val:.1f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def bars_svg(rows: list[dict[str, Any]], *, key_label: str = "fault",
             key_value: str = "ars_delta", width: int = 560,
             row_h: int = 26, title: str = "") -> str:
    """横向柱状图（A/B 对比：ARS 变化量）。

    正增长画蓝，负增长画红——视觉上"被检出"= 红色下降条。
    """
    if not rows:
        return '<div class="empty">无数据</div>'
    height = len(rows) * row_h + 40
    label_w = 190
    max_abs = max(abs(float(r.get(key_value, 0.0))) for r in rows) or 1.0
    zero_x = label_w + (width - label_w - 60) / 2
    scale = (width - label_w - 60) / 2 / max_abs
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" '
             f'xmlns="http://www.w3.org/2000/svg" role="img">']
    if title:
        parts.append(f'<text x="8" y="16" font-size="12" fill="#334155">{title}</text>')
    parts.append(f'<line x1="{zero_x:.1f}" y1="24" x2="{zero_x:.1f}" '
                 f'y2="{height - 8}" stroke="#94a3b8" stroke-width="1"/>')
    for i, r in enumerate(rows):
        y = 30 + i * row_h
        v = float(r.get(key_value, 0.0))
        color = "#dc2626" if v < 0 else "#2563eb"
        w = abs(v) * scale
        x = zero_x - w if v < 0 else zero_x
        parts.append(f'<text x="{label_w - 8}" y="{y + 12}" font-size="11" '
                     f'text-anchor="end" fill="#334155">{r.get(key_label, "")}</text>')
        parts.append(f'<rect x="{x:.1f}" y="{y + 3}" width="{max(w, 1.5):.1f}" '
                     f'height="13" fill="{color}" opacity="0.85"/>')
        parts.append(f'<text x="{zero_x + (8 if v >= 0 else -8):.1f}" y="{y + 14}" '
                     f'font-size="10" text-anchor="{"start" if v >= 0 else "end"}" '
                     f'fill="#64748b">{v:+.1f}</text>')
    parts.append("</svg>")
    return "".join(parts)


def donut_svg(value: float, *, size: int = 96, label: str = "",
              color: str = "#2563eb") -> str:
    """小圆环（用于 DR / FPR / 覆盖率）。value 为 0-1。"""
    r = size / 2 - 8
    c = 2 * math.pi * r
    filled = max(0.0, min(1.0, value)) * c
    cx = cy = size / 2
    return (f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
            f'xmlns="http://www.w3.org/2000/svg">'
            f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" '
            f'stroke="#e2e8f0" stroke-width="9"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="none" stroke="{color}" '
            f'stroke-width="9" stroke-linecap="round" '
            f'stroke-dasharray="{filled:.1f} {c - filled:.1f}" '
            f'transform="rotate(-90 {cx} {cy})"/>'
            f'<text x="{cx}" y="{cy + 2}" font-size="17" text-anchor="middle" '
            f'fill="#0f172a" font-weight="600">{value * 100:.0f}%</text>'
            f'<text x="{cx}" y="{cy + 17}" font-size="9" text-anchor="middle" '
            f'fill="#64748b">{label}</text></svg>')
