# -*- coding: utf-8 -*-
"""执行日志：每次问答落一条 JSONL，字段覆盖后续自动化测试所需。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = [
    "ts", "query", "retrieved_doc_ids", "retrieval_scores", "selected_evidence",
    "version_filter_result", "evidence_level", "final_answer", "citations",
    "latency_ms", "model", "prompt_version",
]


class TraceLogger:
    def __init__(self, log_dir: Path, run_id: str | None = None):
        self.run_id = run_id or time.strftime("%Y%m%d-%H%M%S")
        self.path = log_dir / f"trace-{self.run_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict) -> None:
        rec = {k: record.get(k) for k in REQUIRED_FIELDS}
        rec.update({k: v for k, v in record.items() if k not in REQUIRED_FIELDS})
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def read_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").split("\n") if l.strip()]

    @property
    def as_dict_list(self) -> list[dict]:
        return self.read_all()


def now_ms(t0: float) -> float:
    return round((time.time() - t0) * 1000, 2)
