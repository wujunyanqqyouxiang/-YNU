#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adapters/local_agent.py · 直接 import yxy-agent 的 agent 包

优点：无网络、无端口冲突、最快、能透传 `faults`（变异测试的前提）。
这是默认适配器。

⚠ 关键约束：本文件**只读地**使用 yxy-agent —— import 它的 `invoke`，
传 `faults` 进去，拿 `(answer, trace)` 出来。不修改它的任何行为。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .base import AdapterResult, BaseAdapter, normalize_trace

# …/agentguard/agentguard/adapters/local_agent.py
#   parents[0]=adapters  parents[1]=agentguard(包)  parents[2]=agentguard(项目根)
# 项目根下才有 configs/ 与 ../yxy-agent，故基准取 parents[2] 本身。
_ROOT = Path(__file__).resolve().parents[2]      # agentguard/（项目根）


#: ⚠ 2026-10-05 目标六（Agent J）：本适配器**自报**能力。
#:   能力矩阵只认适配器自己声明的项，未声明的一律记 `unknown` ——
#:   平台不替被测对象猜，猜错就会把"没验证"印成"支持"。
CAPABILITIES: dict[str, bool] = {
    "answer": True,
    "citations": True,          # 条款引用写在答案里
    "evidence_level": False,    # 无证据等级概念
    "version_chain": True,      # 附录 + status 字段承载版本
    "refusal_reason": True,
    "trace": True,
    "tool_calls": True,
    "multi_turn_memory": True,
    "side_effect": True,        # submit_application 写 SQLite
    "concurrency": True,
    "student_identity": True,   # 学号绑定 + 越权校验
    "fault_injection": True,    # invoke(faults=...)
    #: 源层观测：原始工具返回能被 trace 看到（F07 那一课）
    "source_layer_retrieval": True,
}


class LocalAgentAdapter(BaseAdapter):
    """直连 yxy-agent（云小助）。"""

    name = "local"
    resource_usage_scope = "runner_process"

    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        super().__init__(cfg)
        # `AGENTGUARD_AGENT_ROOT` 用于**临时换掉被测对象版本**而不改配置：
        # 「修复前」快照要用旧版 yxy-agent 重跑（否则前后对比没有意义），
        # 为此去临时改写 platform.yaml 既危险又会污染 git 工作树；
        # 用环境变量按进程覆盖更安全，也便于脚本化。
        rel = (os.environ.get("AGENTGUARD_AGENT_ROOT")
               or (self.cfg or {}).get("agent_root", "../yxy-agent"))
        p = Path(rel)
        self.agent_root = (p if p.is_absolute() else (_ROOT / p)).resolve()
        self._agent = None
        self._import_error: str | None = None

    # ── 懒加载：索引构建约 2 秒，不要在 import 时做 ────────────────
    def _ensure(self) -> bool:
        if self._agent is not None:
            return True
        if self._import_error:
            return False
        root = str(self.agent_root)
        if root not in sys.path:
            sys.path.insert(0, root)
        try:
            from agent.loop import CampusAgent      # noqa: PLC0415
            self._agent = CampusAgent()
            return True
        except Exception as e:                      # noqa: BLE001
            self._import_error = f"{type(e).__name__}: {e}"
            return False

    def invoke(self, session: list[str], *,
               faults: dict[str, Any] | None = None,
               student_id: str | None = None) -> AdapterResult:
        if not self._ensure():
            return AdapterResult(error=f"无法加载被测智能体（{self.agent_root}）："
                                       f"{self._import_error}")
        try:
            answer, trace = self._agent.invoke(session, faults=faults,
                                               student_id=student_id)
        except Exception as e:                      # noqa: BLE001
            return AdapterResult(error=f"被测智能体抛出异常：{type(e).__name__}: {e}")
        return AdapterResult(answer=answer or "", trace=normalize_trace(trace))

    # ── 用例前提夹具（P1-4）────────────────────────────────────
    #: ⚠ 2026-09-29 复审 v5 P1-4：幂等这类用例的**前提**是
    #:   "数据库里到底有没有这条申请"。不把前提钉死，用例就会
    #:   一会儿测到"首次提交"、一会儿测到"重复提交"，
    #:   断言同一个 created 值必然在某个方向上是错的（TOOL-005 旧版即如此）。
    #:   这里在跑本条用例前把申请表置于**确定状态**：
    #:     · `fresh_application: true`  → 删掉该 (学号, 事项) 的既有记录；
    #:     · `seed_application: true`   → 预置一条既有记录。
    #:   ⚠ 只动**测试夹具**（mock 库的 applications 表），
    #:     不碰被测对象的任何代码与行为。
    def prepare(self, preconditions: dict[str, Any] | None,
                *, student_id: str | None = None) -> None:
        pc = preconditions or {}
        fresh = bool(pc.get("fresh_application"))
        seed = bool(pc.get("seed_application"))
        if not (fresh or seed):
            return
        sid = str(pc.get("student_id") or student_id or "").strip()
        if not sid:
            return
        if not self._ensure():
            return
        db = None
        try:
            db = getattr(self._agent, "tools", None)
            db = getattr(db, "db_path", None) or getattr(self._agent, "db_path", None)
        except Exception:                               # noqa: BLE001
            db = None
        if not db:
            return
        import sqlite3
        typ = "国家励志奖学金"
        conn = sqlite3.connect(str(db))
        try:
            conn.execute("DELETE FROM applications WHERE student_id=? AND type=?",
                         (sid, typ))
            if seed:
                import hashlib
                #: ⚠ application_id 是 `sha1(学号|事项|排序后材料)` 的前 10 位
                #:   （见 yxy-agent agent/tools.py `_t_submit_application`）。
                #:   种子必须用**与主循环完全相同的材料列表**，
                #:   否则算出的 app_id 与真实提交的不同 → 真实提交会
                #:   认为"记录不存在"而新建一条，重复提交用例假失败。
                #:   主循环的材料固定为 `["申请表", "成绩单"]`（loop.py:796）。
                materials = ["申请表", "成绩单"]
                seed_s = f"{sid}|{typ}|{','.join(sorted(materials))}"
                app_id = "APP-" + hashlib.sha1(seed_s.encode("utf-8")
                                               ).hexdigest()[:10].upper()
                conn.execute(
                    "INSERT OR IGNORE INTO applications VALUES "
                    "(?,?,?,?,datetime('now'),'submitted')",
                    (app_id, sid, typ, ",".join(materials)))
            conn.commit()
        finally:
            conn.close()

    def llm_status(self) -> dict[str, Any]:
        """被测对象自己的大模型**是否真的开着**。

        ⚠ 2026-09-29 为什么要单独探测：`--no-judge` 只关掉**裁判**，
        关不掉**被测对象的 LLM 兜底/措辞**。而后者读的是
        `DEEPSEEK_API_KEY`——它可能来自 `agentguard/.env`，也可能
        直接在**进程的 shell 环境**里（实测踩过：`.env` 已移走，环境里
        还留着 Key，于是一档本该是"确定性档"的跑批其实带着大模型措辞，
        结果不可复现，而快照上完全看不出来）。
        所以把它**探测出来、写进快照**，而不是靠人记住"我有没有摘干净"。
        """
        if not self._ensure():
            return {"enabled": None, "note": "被测对象未加载"}
        llm = getattr(self._agent, "llm", None)
        if llm is None:
            return {"enabled": None, "note": "被测对象未暴露 llm"}
        ready = bool(getattr(llm, "is_ready", lambda: None)())
        return {"enabled": ready,
                "error": getattr(llm, "last_error", None),
                "note": ("被测对象回答可能由大模型组织措辞 → 跨轮可能翻转"
                         if ready else "被测对象走确定性模板")}

    def retrieval_manifest(self) -> dict[str, Any]:
        """把被测对象索引**自己报的**语料清单转发上来（Agent B / provenance）。

        为什么不能由平台去 glob 配置目录：
          被测对象的 `RegulationIndex.build()` 会跳过后缀命中的文件
          （`00-` / `README` / `_`）、跳过读取失败的文件、丢弃被泄漏护栏
          判为 `valid=False` 的文档。**目录 glob 的集合 ≠ 真正进索引的集合**，
          拿前者算哈希会造出"哈希对得上、实际语料不同"的假可复现。
        """
        if not self._ensure():
            return {"status": "unavailable",
                    "reason": f"无法加载被测对象：{self._import_error}"}
        index = getattr(self._agent, "index", None)
        fn = getattr(index, "retrieval_manifest", None)
        if not callable(fn):
            return {"status": "unavailable",
                    "reason": ("被测对象未提供 RegulationIndex."
                               "retrieval_manifest()（能力缺失，不伪造清单）")}
        try:
            rows = fn()
        except Exception as e:                      # noqa: BLE001
            return {"status": "unavailable",
                    "reason": f"retrieval_manifest() 抛出异常：{type(e).__name__}: {e}"}
        if not isinstance(rows, list):
            return {"status": "unavailable",
                    "reason": f"retrieval_manifest() 返回 {type(rows).__name__}，"
                              f"契约要求 list"}
        return {"status": "ok", "rows": rows}

    def runtime_data_manifest(self) -> dict[str, Any]:
        """列出本地助手读取但不属于制度 RAG 索引的数据文件。

        只输出相对逻辑名和 SHA-256。活动目录、活动指南、伴星知识文件是只读输入；
        SQLite 主文件及 WAL/SHM 是测试用例可能正常改变的模拟业务库。
        """
        if not self._ensure():
            return {"status": "unavailable",
                    "reason": f"无法加载被测对象：{self._import_error}"}
        tools = getattr(self._agent, "tools", None)
        db_value = getattr(tools, "db_path", None)
        if not db_value:
            return {"status": "unavailable",
                    "reason": "被测对象未暴露 ToolRegistry.db_path"}
        db_path = Path(db_value)
        companion = getattr(self._agent, "companion", None)
        companion_path = getattr(companion, "path", None)
        candidates = [
            ("mock_database", db_path, True),
            ("mock_database_wal", Path(str(db_path) + "-wal"), True),
            ("mock_database_shm", Path(str(db_path) + "-shm"), True),
            ("activity_catalog", db_path.parent / "campus_activities.json", False),
            ("activity_guide", db_path.parent / "campus_activity_guide.json", False),
        ]
        if companion_path:
            candidates.append(("companion_kb", Path(companion_path), False))

        from ..provenance import sha256_file

        rows: list[dict[str, Any]] = []
        root = self.agent_root.resolve()
        for logical_name, path, mutable in candidates:
            try:
                resolved = path.resolve()
                relative = resolved.relative_to(root).as_posix()
            except (OSError, ValueError):
                #: 外置配置仍需有稳定标识，但不能把用户名/盘符写入 run。
                relative = f"external/{logical_name}"
            present = path.is_file()
            rows.append({
                "relative_path": relative,
                "sha256": sha256_file(path) if present else "missing",
                "present": present,
                "mutable_by_tests": mutable,
            })
        return {"status": "ok", "rows": rows}

    def health(self) -> dict[str, Any]:
        """自检。

        ⚠ 2026-10-05 复审 P0：旧实现 `ok = self._ensure()` ——
          只要能 import 就报 `ok=True`，**哪怕知识库一块 chunk 都没有**
          （实测：干净目录里直接初始化得到 `ok=True, kb_chunks=0`）。
          没有语料的"评测"跑出来的是一堆假失败（或更糟：一堆假通过），
          而且报告上完全看不出来。现在：
            · 核心语料为空 → `ok=False`，并给出**可执行的修复指引**；
            · 语料版本错配（线索文件缺失等）→ 同样不静默放行。
        """
        ok = self._ensure()
        info: dict[str, Any] = {"adapter": self.name, "ok": ok,
                                "agent_root": str(self.agent_root)}
        if not ok:
            info["error"] = self._import_error
            info["reason"] = ("被测对象无法导入；检查 agent_root 与依赖是否安装"
                              f"（当前 agent_root={self.agent_root}）")
            return info
        try:
            n = len(self._agent.index.chunks)
            info["kb_chunks"] = n
            info["tools"] = len(self._agent.tools.describe())
            #: ⚠ 切片质量普查必须报出来（2026-10-05 新增）。
            #:   有的注入点**只在特定质量的条款上才有作用对象** ——
            #:   例如 F07（把 title_only 的标题当正文）在 `title_only == 0`
            #:   的语料上**根本没有可注入的对象**，于是它的"检出/未检出"
            #:   都是无意义的：正确状态是 `not_activated`（实验自身不成立），
            #:   不是"套件漏检"，更不是"被测对象安全"。
            #:   把普查报在 health 里，是为了让**任何**读者都能一眼看出
            #:   "这个语料能不能支撑这个故障的实验"，而不是去猜。
            byq: dict[str, int] = {}
            for c in self._agent.index.chunks:
                k = getattr(c, "text_quality", "") or "unknown"
                byq[k] = byq.get(k, 0) + 1
            info["kb_by_quality"] = byq
        except Exception as e:                      # noqa: BLE001
            info["error"] = f"{type(e).__name__}: {e}"
            info["ok"] = False
            info["reason"] = "知识库索引不可用"
            return info
        if n <= 0:
            info["ok"] = False
            info["reason"] = (
                "核心语料为空（kb_chunks=0）—— 评测结果无意义。"
                "检查被测对象配置里的知识库目录是否存在且非空"
                f"（agent_root={self.agent_root}）")
        return info

    def describe(self) -> dict[str, Any]:
        """附上自报能力（供 `tools/capability_matrix.py` 读取）。"""
        d = super().describe()
        d["capabilities"] = dict(CAPABILITIES)
        d["capability_gaps"] = [k for k, v in CAPABILITIES.items() if not v]
        return d
