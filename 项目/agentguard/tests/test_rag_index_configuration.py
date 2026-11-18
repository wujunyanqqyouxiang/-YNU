from __future__ import annotations

import sys
from pathlib import Path

import pytest

YXY = Path(__file__).resolve().parents[2] / "yxy-agent"
if str(YXY) not in sys.path:
    sys.path.insert(0, str(YXY))

from agent.rag import RegulationIndex


def test_missing_configured_knowledge_directory_fails_fast(tmp_path: Path) -> None:
    missing = tmp_path / "required-kb"

    with pytest.raises(FileNotFoundError, match=r"kb\.dirs"):
        RegulationIndex({"dirs": [str(missing)]}).build()


def test_configured_knowledge_path_must_be_a_directory(tmp_path: Path) -> None:
    not_a_directory = tmp_path / "kb.md"
    not_a_directory.write_text("placeholder", encoding="utf-8")

    with pytest.raises(NotADirectoryError, match=r"kb\.dirs"):
        RegulationIndex({"dirs": [str(not_a_directory)]}).build()
