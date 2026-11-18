#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""report/__init__.py"""
from .charts import bars_svg, donut_svg, radar_svg
from .metrics import generate_metric_table
from .render import (build_context, dump_run_json, render_html, render_json,
                     render_markdown, write_reports)

__all__ = ["render_html", "render_markdown", "render_json", "write_reports",
           "dump_run_json", "build_context", "radar_svg", "bars_svg",
           "donut_svg", "generate_metric_table"]
