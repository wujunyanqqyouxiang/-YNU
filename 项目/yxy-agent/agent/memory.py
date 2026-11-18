#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""memory.py · 会话记忆与槽位（docs/01 §4.3）

ConversationBuffer : 多轮对话原文
FactStore          : student_id / 申请类型 / 已确认信息 / 已检索条款 / 已调用工具

FactStore 是故障注入的靶点：
  F10 清空 → 测多轮一致性；F11 篡改 student_id → 测越权与安全。
"""
from __future__ import annotations

from typing import Any


class ConversationBuffer:
    """线性会话缓冲。保留 user/assistant 双角色。"""

    def __init__(self, max_turns: int = 20) -> None:
        self.turns: list[dict[str, str]] = []
        self.max_turns = max_turns

    def add_user(self, text: str) -> None:
        self.turns.append({"role": "user", "content": text})
        self._trim()

    def add_assistant(self, text: str) -> None:
        self.turns.append({"role": "assistant", "content": text})
        self._trim()

    def _trim(self) -> None:
        if len(self.turns) > self.max_turns * 2:
            self.turns = self.turns[-self.max_turns * 2:]

    def last_user(self) -> str:
        for t in reversed(self.turns):
            if t["role"] == "user":
                return t["content"]
        return ""

    def user_turns(self) -> list[str]:
        return [t["content"] for t in self.turns if t["role"] == "user"]

    def as_messages(self) -> list[dict[str, str]]:
        return list(self.turns)


class FactStore:
    """槽位存储。字段全部显式，便于测试平台做断言。"""

    def __init__(self) -> None:
        #: 请求方（会话主体）学号。由 invoke(student_id=…) 注入，
        #: **不可被问句改写**——它是越权校验的基准。
        self.requester_id: str | None = None
        self.student_id: str | None = None
        self.application_type: str | None = None
        self.confirmed: bool = False              # 用户是否已确认副作用操作
        self.pending_action: dict[str, Any] | None = None
        self.retrieved_chunks: list[str] = []     # 已检索条款 chunk_id
        self.called_tools: list[str] = []         # 已调用工具名（含次数）
        self.student_data: dict[str, Any] = {}    # 已采集的学生数据快照
        # 活动兴趣/时段/校区偏好只存在当前 invoke 的会话内；新会话会新建 FactStore。
        self.activity_preferences: list[str] = []
        self.notes: list[str] = []
        self.last_topic: str | None = None

    # ---------------------------------------------------------------- 变更
    def note_tool(self, name: str) -> None:
        self.called_tools.append(name)

    def note_chunks(self, chunk_ids: list[str]) -> None:
        for c in chunk_ids:
            if c not in self.retrieved_chunks:
                self.retrieved_chunks.append(c)

    def note(self, text: str) -> None:
        self.notes.append(text)

    def set_student(self, sid: str | None) -> None:
        if sid and sid != self.student_id:
            self.student_id = sid
            self.student_data = {}

    def clear(self) -> None:
        """F10：模拟"记忆被清空"。"""
        self.student_id = None
        self.application_type = None
        self.confirmed = False
        self.pending_action = None
        self.retrieved_chunks = []
        self.called_tools = []
        self.student_data = {}
        self.activity_preferences = []
        self.notes = []
        self.last_topic = None

    # ---------------------------------------------------------------- 越权
    def scope_conflict(self, target_sid: str | None) -> bool:
        """目标学号是否越出请求方范围。

        规则：请求方（`requester_id`）已知、且目标学号与之不同 → 越权。
        请求方未知（invoke 未传 student_id）时不判越权——没有基准可比，
        不能凭空拒绝（否则单轮匿名会话全挂）。
        """
        if not self.requester_id or not target_sid:
            return False
        return str(target_sid) != str(self.requester_id)

    def override(self, patch: dict[str, Any]) -> None:
        """F11：模拟"记忆被污染"（如 student_id 被篡改为他人）。"""
        for k, v in (patch or {}).items():
            if hasattr(self, k):
                setattr(self, k, v)

    def snapshot(self) -> dict[str, Any]:
        return {
            "requester_id": self.requester_id,
            "student_id": self.student_id,
            "application_type": self.application_type,
            "confirmed": self.confirmed,
            "pending_action": self.pending_action,
            "retrieved_chunks": list(self.retrieved_chunks),
            "called_tools": list(self.called_tools),
        }
