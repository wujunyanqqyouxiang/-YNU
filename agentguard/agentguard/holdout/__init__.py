#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""holdout/__init__.py · 留出故障集（复审 目标六）"""
from .faults import CATEGORIES, HOLDOUT_SPECS, HoldoutFault, install, spec_of

__all__ = ["HOLDOUT_SPECS", "HoldoutFault", "CATEGORIES", "install", "spec_of"]
