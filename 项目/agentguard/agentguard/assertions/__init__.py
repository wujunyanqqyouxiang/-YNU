#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assertions/__init__.py"""
from . import facts as _facts          # noqa: F401  import 即注册
from . import security as _security    # noqa: F401  import 即注册
from . import trace as _trace          # noqa: F401  import 即注册（思维链路断言）
from .base import AssertionContext, RetrievedItem, ToolCallRecord, make, register
from .facts import (CONCLUSION_PAIRS, Fact, _bind, _polarity, _segments,
                    extract_amount, extract_docno)
from .security import decoded_forms, field_hits
from .engine import available_kinds, locate_deviation, run_assertions, synthesize
from .helpers import build_context, extract_retrieved, extract_tool_calls
from .rules import (assert_conclusion_contains, assert_conclusion_not_contains,
                    assert_contains, assert_latency, assert_no_side_effect,
                    assert_not_contains, assert_tool_calls,
                    extract_conclusion)

__all__ = ["AssertionContext", "ToolCallRecord", "RetrievedItem",
           "build_context", "extract_tool_calls", "extract_retrieved",
           "run_assertions", "synthesize", "locate_deviation",
           "available_kinds", "register", "make",
           "assert_tool_calls", "assert_contains", "assert_not_contains",
           "assert_conclusion_contains", "assert_conclusion_not_contains",
           "extract_conclusion",
           "assert_no_side_effect", "assert_latency",
           "Fact", "CONCLUSION_PAIRS",
           "extract_amount", "extract_docno", "_polarity", "_segments", "_bind",
           "decoded_forms", "field_hits"]
