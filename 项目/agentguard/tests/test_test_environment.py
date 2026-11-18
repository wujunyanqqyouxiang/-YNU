from __future__ import annotations

import os

import pytest


def test_pytest_is_keyless_unless_live_llm_is_explicitly_enabled(pytestconfig):
    if pytestconfig.getoption("--allow-live-llm"):
        pytest.skip("--allow-live-llm explicitly enabled")

    assert os.environ.get("DEEPSEEK_API_KEY", "") == ""
    assert os.environ.get("OPENAI_API_KEY", "") == ""
