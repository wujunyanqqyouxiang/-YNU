#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/unipolicy_agent.py · UniPolicy Agent（**第二个被测对象**）

为什么要有第二个
----------------
一个测试平台只在一个被测对象上跑过，说明不了它是"平台"而不是"脚本"。
复审 目标六要求「接入一个结构或业务不同的**真实可运行**智能体」，
并且「黑盒不支持轨迹时明确报告能力缺口」。

UniPolicy 恰好合适：它与云小助**结构完全不同** ——
    · 云小助：工具调用型校园事务助手（查成绩、办申请），有副作用、记忆、多轮；
    · UniPolicy：证据分级型政策问答（extractive 生成 + 证据等级 A–E +
                 版本沿革图 + 拒答理由），**无副作用、无身份绑定**。
两者共用一个断言层才说明抽象是对的。

⚠ 这个适配器**只做两件事**
    1. 调 UniPolicy 的 `ask()`；
    2. 把它的 step 事件映射成 AgentGuard 的 `TraceEvent` / `AgentEvent`。
   一切 AgentGuard 侧的能力（断言、评分、报告）**对两个被测对象完全一样**，
   一个分支都不许加。

⚠ 能力缺口要**显式**说
    UniPolicy 没有：工具调用（工具是内建的检索器）、多轮记忆、副作用、
    并发。因此依赖这些的断言在它身上**跑不了**。适配器用
    `meta["capabilities"]` 如实上报，由能力矩阵打印，
    **不允许**"跑不了就当通过"。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from ..models import TraceEvent
from .base import AdapterResult, BaseAdapter
from .events import from_unipolicy

#: UniPolicy **实际提供**的能力。缺的那几项是能力缺口，不是待办。
CAPABILITIES: dict[str, bool] = {
    "answer": True,
    "citations": True,
    "evidence_level": True,
    "version_chain": True,
    "refusal_reason": True,
    "trace": True,            # step 事件（结构与云小助不同，需映射）
    "tool_calls": False,       # 检索器是内建的，不暴露为可断言的工具调用
    "multi_turn_memory": False,  # ask() 单轮
    "side_effect": False,      # 只读问答
    "concurrency": False,      # 无并发入口
    "student_identity": False,  # 无身份绑定
    "fault_injection": False,  # 不接受 faults
}


_ROOT = Path(__file__).resolve().parents[2]      # agentguard/（项目根）


class UniPolicyAdapter(BaseAdapter):
    """UniPolicy Agent 适配器。"""

    name = "unipolicy"

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        super().__init__(cfg)
        self._agent: Any = None
        self._import_error: str | None = None
        rel = (self.cfg or {}).get("agent_root", "../unipolicy")
        p = Path(rel)
        self.agent_root = (p if p.is_absolute() else (_ROOT / p)).resolve()

    # ── 懒加载 ──────────────────────────────────────────────────
    def _ensure(self) -> bool:
        if self._agent is not None:
            return True
        if self._import_error:
            return False
        root = self.agent_root
        src = (root / "src") if root else None
        if src and src.is_dir() and str(src) not in sys.path:
            sys.path.insert(0, str(src))
        if not root or not root.is_dir():
            self._import_error = f"UniPolicy 项目目录不可用（{root}）"
            return False
        try:
            from unipolicy.pipeline import UniPolicyAgent  # noqa: PLC0415
            self._agent = UniPolicyAgent(config_path=self.cfg.get("config_path"))
        except Exception as e:                                   # noqa: BLE001
            self._import_error = f"{type(e).__name__}: {e}"
            return False
        return True

    # ── 调用 ────────────────────────────────────────────────────
    def invoke(self, session: list[str], *,
               faults: dict[str, Any] | None = None,
               student_id: str | None = None) -> AdapterResult:
        """⚠ `faults` / `student_id` 一律**忽略**，并在 meta 里说明。

        忽略是事实（UniPolicy 没有注入接口），但**必须说出来** ——
        静默忽略会让"注入 F07 后没变化"被误读成"故障没生效"。
        """
        if not self._ensure():
            return AdapterResult(error=f"UniPolicy 未加载：{self._import_error}")
        if not session:
            return AdapterResult(error="空会话")
        if faults:
            return AdapterResult(error=(
                "UniPolicy 不支持故障注入：本次 faults 被**拒绝执行**而非静默忽略"
                f"（收到 {sorted(faults)}）。该被测对象的变异实验不可用，"
                "如需请为其实现注入接口。"))
        try:
            ans = self._agent.ask(str(session[-1]))
        except Exception as e:                                   # noqa: BLE001
            return AdapterResult(error=f"{type(e).__name__}: {e}")
        items = self._as_items(ans)
        return AdapterResult(
            answer=ans.answer or "",
            trace=self._to_trace(ans, items),
            meta={
                "evidence_level": ans.evidence_level,
                "citations": ans.citations,
                "retrieved_doc_ids": ans.retrieved_doc_ids,
                "version_filter_result": ans.version_filter_result,
                "refusal_reason": ans.refusal_reason,
                "warnings": ans.warnings,
                "model": ans.model,
                "prompt_version": ans.prompt_version,
                "capabilities": dict(CAPABILITIES),
                "ignored_args": {"faults": faults, "student_id": student_id},
                #: ⚠ 源层工具名：断言层据此从 tool_result 事件里取原始召回。
                #:   不声明的话它会退回云小助的 "search_regulations"，
                #:   于是 `source_retrieved` 恒空、`context_recall` 恒 0。
                "source_retrieval_tool": self.SOURCE_TOOL,
            },
        )

    #: UniPolicy 的检索器名。它是**内建**的，不作为可断言的工具调用暴露，
    #: 但源层观测需要一个名字去定位它的返回。
    SOURCE_TOOL = "search_policy"

    @staticmethod
    def _as_items(ans: Any) -> list[dict[str, Any]]:
        """把 UniPolicy 的证据对象转成断言层认识的条款字典。

        ⚠ 键名必须与 `assertions/helpers.py :: _to_retrieved` 对齐
          （`chunk_id/doc_id/doc_number/article_no/title/status/text`）。
          这里曾直接把 `{step:...}` 透传过去，结果 `retrieved` 恒空、
          `context_recall` 恒 0，而报告看上去只是"这个被测对象召回差"——
          **是适配器的形状错了，不是被测对象的检索差**。
        """
        out: list[dict[str, Any]] = []
        for e in (getattr(ans, "selected_evidence", []) or []):
            d = e.to_dict() if hasattr(e, "to_dict") else dict(e)
            out.append({
                "chunk_id": d.get("chunk_id", ""),
                "doc_id": d.get("doc_id", ""),
                "doc_number": d.get("document_number") or "",
                "article_no": d.get("article_no") or "",
                "title": d.get("title", ""),
                #: UniPolicy 用 `version_status` 表达时效，对应平台的 `status`
                "status": d.get("version_status") or "",
                "text": d.get("text") or "",
                "text_quality": d.get("quality_level") or "",
                "score": float(d.get("score") or 0.0),
                "is_appendix": False,
                "warning": "",
            })
        return out

    @staticmethod
    def _to_trace(ans: Any, items: list[dict[str, Any]]) -> list[TraceEvent]:
        """UniPolicy 的 step 事件 → AgentGuard 的 `TraceEvent`。

        ⚠ 走 `adapters/events.py` 的**统一映射**，而不是就地手搓 ——
           两个被测对象的事件语义必须由同一张映射表定义，否则
           "通用"只是名字上的。
        ⚠ 除 step 外**另发**两类结构化事件（源层 `tool_result` /
           依据层 `retrieval`），否则 RAG 四指标拿不到任何条款。
        """
        from ..models import ToolCall

        evs, _ = from_unipolicy(list(getattr(ans, "trace", []) or []))
        out: list[TraceEvent] = []
        for e in evs:
            t = {"plan": "thought", "thought": "thought",
                 "tool_call": "tool_call", "tool_result": "tool_result",
                 "evidence": "thought", "final": "final",
                 "guard": "thought", "error": "error"}.get(e.kind, "thought")
            out.append(TraceEvent(seq=len(out), type=t,       # type: ignore[arg-type]
                                  content=e.data if e.data else e.text))
        n = len(out)
        if items:
            out.append(TraceEvent(
                seq=n, type="tool_result", content={"items": items},
                tool=ToolCall(name=UniPolicyAdapter.SOURCE_TOOL, args={})))
            out.append(TraceEvent(seq=n + 1, type="retrieval",
                                  content={"items": items}))
        out.append(TraceEvent(seq=len(out), type="final",
                              content=ans.answer or ""))
        return out

    # ── 能力探测 ────────────────────────────────────────────────
    def health(self) -> dict[str, Any]:
        if not self._ensure():
            return {"adapter": self.name, "ok": False,
                    "error": self._import_error}
        try:
            stats = self._agent.stats()
        except Exception as e:                                   # noqa: BLE001
            return {"adapter": self.name, "ok": False,
                    "error": f"{type(e).__name__}: {e}"}
        n = stats.get("chunks") or stats.get("index_chunks") or 0
        return {"adapter": self.name, "ok": True, "kb_chunks": int(n),
                "stats": stats}

    def llm_status(self) -> dict[str, Any]:
        """UniPolicy 的生成器是 `extractive`（无大模型）。

        ⚠ 这里报 `enabled: False` 是**事实**：它确实不调大模型。
          别把它读成"档位更低所以分数更低" —— 两者的可比性由
          能力矩阵与报告里的口径说明承担。
        """
        return {"enabled": False, "provider": "extractive",
                "note": "UniPolicy 用抽取式生成，不调用大模型；"
                        "与云小助的 LLM 档**不可直接比较**"}

    def retrieval_manifest(self) -> dict[str, Any]:
        """语料清单：逐文件取自 **UniPolicy 自己的索引**（`idx.docs`）。

        ⚠ 第一版读 `stats()["docs"]`，那是个**计数**（10），不是清单 ——
          于是 `rows` 变成整数列表，`corpus_summary` 直接崩在
          `'int' object is not iterable`。教训与云小助那边一样：
          **清单必须真的一行一份**。
        ⚠ 取不到时返回 `unavailable` 并说明原因，**绝不返回 `rows: []`**
          （空清单会被读成"真·空库"，而这里是"没实现"）。
        """
        if not self._ensure():
            return {"status": "unavailable", "reason": self._import_error}
        try:
            docs = list(getattr(self._agent.index, "docs", []) or [])
        except Exception as e:                                   # noqa: BLE001
            return {"status": "unavailable",
                    "reason": f"读不到 index.docs：{type(e).__name__}: {e}"}
        if not docs:
            return {"status": "unavailable",
                    "reason": "UniPolicy 的 index.docs 为空 —— "
                              "无法区分「真·空库」与「没实现」，故报 unavailable"}
        chunk_of: dict[str, int] = {}
        _doc_of = getattr(self._agent.index, "doc_of_chunk", None) or []
        #: ⚠ 它可能是 `dict`（chunk→doc）也可能是 `list`（与 chunks 同序）——
        #:   第一版直接 `.values()`，在 list 上崩成
        #:   `'list' object has no attribute 'values'`。两种都认。
        pairs = (_doc_of.values() if isinstance(_doc_of, dict)
                 else _doc_of if isinstance(_doc_of, list) else [])
        for cid in pairs:
            chunk_of[str(cid)] = chunk_of.get(str(cid), 0) + 1
        rows = [{
            "relative_path": str(getattr(d, "source_path", "") or d.doc_id),
            "doc_id": d.doc_id,
            "doc_title": getattr(d, "title", ""),
            "doc_number": getattr(d, "document_number", "") or "",
            "version_status": getattr(d, "version_status", "") or "",
            "indexed_chunks": chunk_of.get(str(d.doc_id), 0),
        } for d in docs]
        return {"status": "ok", "rows": rows,
                "source": "unipolicy.index.docs（被测对象自报，非平台 glob）"}

    def runtime_data_manifest(self) -> dict[str, Any]:
        """指纹化 UniPolicy 当前实际读取的非语料运行数据。

        记录默认/覆盖配置、脱敏后的有效配置哈希、当前语料版本线索文件和
        当前活动索引目录中的缓存文件。只返回逻辑相对路径与哈希，不返回配置值、
        文件内容或绝对路径；日志属于运行输出，不纳入输入指纹。
        """
        if not self._ensure():
            return {"status": "unavailable",
                    "reason": "UniPolicy 未加载，无法采集运行数据指纹"}
        try:
            from ..provenance import sha256_bytes, sha256_file

            st = getattr(self._agent, "st", None)
            root = self.agent_root
            if st is None or not root:
                return {"status": "unavailable",
                        "reason": "UniPolicy 运行配置或项目根目录不可用"}
            if not root.is_dir():
                return {"status": "unavailable",
                        "reason": "UniPolicy 项目目录不可用"}

            rows: list[dict[str, Any]] = []
            names: set[str] = set()

            def add_file(path: Path, fallback: str) -> bool:
                """加入安全逻辑名；返回文件是否存在。"""
                resolved = path.resolve()
                try:
                    logical = resolved.relative_to(root).as_posix()
                except ValueError:
                    logical = fallback
                parts = logical.replace("\\", "/").split("/")
                if (not logical or logical.startswith("/") or ":" in logical
                        or "\0" in logical
                        or any(part in ("", ".", "..") for part in parts)
                        or logical in names):
                    raise ValueError("invalid or duplicate logical runtime path")
                names.add(logical)
                present = path.is_file()
                rows.append({
                    "relative_path": logical,
                    "sha256": sha256_file(path) if present else "missing",
                    "present": present,
                    "mutable_by_tests": False,
                })
                return present

            default_config = root / "config" / "default.yaml"
            if not add_file(default_config, "external/default_config"):
                return {"status": "unavailable",
                        "reason": "UniPolicy 默认配置文件缺失"}

            override_value = self.cfg.get("config_path")
            if override_value:
                override = Path(override_value)
                if override.resolve() != default_config.resolve():
                    if not add_file(override, "external/override_config"):
                        return {"status": "unavailable",
                                "reason": "UniPolicy 覆盖配置文件缺失"}

            effective_cfg = getattr(st, "cfg", None)
            if not isinstance(effective_cfg, dict):
                return {"status": "unavailable",
                        "reason": "UniPolicy 有效配置不可用"}
            effective_bytes = json.dumps(
                effective_cfg, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), default=str).encode("utf-8")
            if "effective/config" in names:
                raise ValueError("duplicate effective config logical path")
            names.add("effective/config")
            rows.append({
                "relative_path": "effective/config",
                "sha256": sha256_bytes(effective_bytes),
                "present": True,
                "mutable_by_tests": False,
            })

            clues = getattr(st, "version_clues", None)
            if clues is not None:
                add_file(Path(clues), "external/version_clues")

            index_dir = getattr(st, "index_dir", None)
            if index_dir is None:
                return {"status": "unavailable",
                        "reason": "UniPolicy 活动索引目录不可用"}
            index_root = Path(index_dir)
            index_files = sorted(p for p in index_root.rglob("*") if p.is_file())
            if not any(p.name == "index.pkl" for p in index_files):
                return {"status": "unavailable",
                        "reason": "UniPolicy 活动索引缓存缺少 index.pkl"}
            for path in index_files:
                try:
                    relative = path.relative_to(index_root).as_posix()
                except ValueError:
                    relative = path.name
                add_file(path, f"external/index_cache/{relative}")

            return {"status": "ok", "rows": rows}
        except Exception as e:  # noqa: BLE001
            #: Exception text can contain local absolute paths or configuration values.
            return {"status": "unavailable",
                    "reason": f"无法安全采集 UniPolicy 运行数据（{type(e).__name__}）"}

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["capabilities"] = dict(CAPABILITIES)
        d["capability_gaps"] = [k for k, v in CAPABILITIES.items() if not v]
        return d
