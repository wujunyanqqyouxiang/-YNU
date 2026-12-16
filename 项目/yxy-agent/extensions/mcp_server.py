#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extensions/mcp_server.py · 云小助原生 Model Context Protocol (MCP · JSON-RPC 2.0) 工具服务端

在不改动核心 48 文件的前提下，向 Claude Desktop / Cursor / LangGraph / AgentGuard MCP-Guard
提供严格符合 MCP 2025-03-26（向下兼容 2024-11-05）规范的 JSON-RPC 2.0 服务端点（POST /mcp）：
- 支持 `initialize`、`notifications/initialized`、`ping`、`tools/list`、`tools/call`；
- 内置严格 JSON Schema Draft-07 类型、必填项、未知字段拦截（additionalProperties=False）与 IEEE-754 NaN/Infinity 防火墙；
- 工具返回统一执行数据平面间接提示词注入（IPI）清洗与零隐私脱敏。
"""
from __future__ import annotations

import json
import math
from typing import Any

from extensions.campus_food import recommend_food
from extensions.campus_life import analyze_campus_budget
from extensions.campus_toolkit import plan_campus_commute
from extensions.career_studio import check_campus_scam
from extensions.love_advisor import analyze_relationship_chat
from extensions.smart_chat import _sanitize_untrusted_data_plane, smart_student_chat
from extensions.study_planner import calculate_gpa_and_target
from extensions.yunnan_travel import recommend_travel

SUPPORTED_MCP_VERSIONS = ("2025-03-26", "2024-11-05")

MCP_TOOLS_CATALOG: list[dict[str, Any]] = [
    {
        "name": "ynu_search_policy",
        "description": "检索云南大学 7,457 条公开校规制度、奖助学金标准与办事依据（附权威条款出处，零学号隐私）。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 2, "maxLength": 300, "description": "需要查询的校规制度或校园事务问题"},
                "campus": {"type": "string", "enum": ["呈贡校区", "东陆校区"], "description": "可选校区画像上下文"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_calculate_gpa",
        "description": "免学号计算多门课程 4.0/5.0 制加权 GPA、加权均分、目标绩点反推与单科最高提分杠杆。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "courses": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 40,
                    "description": "课程名称、学分(0.1~30)与百分制成绩(0~100)列表",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "minLength": 1, "maxLength": 60},
                            "credit": {"type": "number", "exclusiveMinimum": 0.0, "maximum": 30.0},
                            "score": {"type": "number", "minimum": 0.0, "maximum": 100.0},
                        },
                        "required": ["name", "credit", "score"],
                        "additionalProperties": False,
                    },
                },
                "target_gpa": {"type": "number", "minimum": 0.0, "maximum": 4.0, "description": "目标 4.0 制 GPA"},
                "remaining_credits": {"type": "number", "minimum": 0.0, "maximum": 200.0, "description": "后续剩余可修学分"},
            },
            "required": ["courses"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_check_part_time_scam",
        "description": "扫描大学生兼职、刷单、招转培分期贷、声卡激活码押金、两卡跑分与校外租房定金诈骗风险（15 项高校反诈红线）。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 2, "maxLength": 1000, "description": "招聘文案、HR 私聊话术或租房合同条款"},
                "category": {"type": "string", "maxLength": 40, "description": "场景类别（如兼职/实习、校外租房）"},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_analyze_budget",
        "description": "诊断大学生月度生活费收支结构、拿铁因子学期可省金额与应急储蓄健康度。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "monthly_total": {"type": "number", "minimum": 100.0, "maximum": 50000.0, "description": "月度总生活费预算（元）"},
                "food": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "一日三餐正餐支出"},
                "drinks_snacks": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "奶茶零食夜宵外卖支出"},
                "social": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "社交聚餐娱乐支出"},
                "study": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "学习资料与考证支出"},
                "daily": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "日用通讯网费支出"},
                "savings": {"type": "number", "minimum": 0.0, "maximum": 50000.0, "description": "应急储蓄金额"},
            },
            "required": ["monthly_total"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_recommend_campus_food",
        "description": "检索云大呈贡与东陆双校区 120 家真实社媒口碑美食（附站内 /api/food/source/<id> 原文溯源链接）。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "campus": {"type": "string", "enum": ["全部", "呈贡校区", "东陆校区"], "description": "目标校区"},
                "query": {"type": "string", "maxLength": 100, "description": "菜系、商圈或关键词（如小锅米线、仕林街、园西路）"},
                "max_price": {"type": "integer", "minimum": 5, "maximum": 500, "description": "人均预算上限（元）"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "返回店铺条数"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_plan_commute",
        "description": "规划呈贡校区、东陆校区、昆明南站与长水机场之间的地铁/公交最优路线（含 21:30 晚间末班地铁预警）。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "minLength": 2, "maxLength": 40, "description": "出发地（如呈贡校区、东陆校区）"},
                "destination": {"type": "string", "minLength": 2, "maxLength": 40, "description": "目的地（如东陆校区、昆明南站、长水机场）"},
                "depart_time": {"type": "string", "maxLength": 10, "description": "可选出发时刻 HH:MM（如 21:45）"},
            },
            "required": ["origin", "destination"],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_recommend_yunnan_travel",
        "description": "检索昆明周边与动车 2 小时圈 12 条大学生周末穷游路线（含学生证半价优惠与双校区美食联动）。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "campus": {"type": "string", "enum": ["呈贡校区", "东陆校区"], "description": "出发校区"},
                "max_budget": {"type": "integer", "minimum": 20, "maximum": 2000, "description": "人均总预算上限（元）"},
                "query": {"type": "string", "maxLength": 80, "description": "目的地关键词（如抚仙湖、建水、大理、海埂）"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "ynu_love_boundary_advisor",
        "description": "分析校园社交聊天温度与潜台词，内置明确拒绝/反蹲守纠缠、杀猪盘转账与心理危机三道安全红线止损门。",
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
        "inputSchema": {
            "type": "object",
            "properties": {
                "chat_text": {"type": "string", "minLength": 2, "maxLength": 1200, "description": "聊天对话文本或当前情感困扰描述"},
            },
            "required": ["chat_text"],
            "additionalProperties": False,
        },
    },
]

_TOOL_SCHEMA_MAP: dict[str, dict[str, Any]] = {t["name"]: t["inputSchema"] for t in MCP_TOOLS_CATALOG}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _validate_against_schema(value: Any, schema: dict[str, Any], path: str = "$") -> str | None:
    """轻量严格 Draft-07 JSON Schema 校验器（拦截类型混淆、未知字段、空字节与 IEEE-754 NaN/Infinity）。"""
    expected_type = schema.get("type")
    if expected_type == "object":
        if not isinstance(value, dict):
            return f"{path}: expected object, got {type(value).__name__}"
        props = schema.get("properties") or {}
        for req_k in schema.get("required") or []:
            if req_k not in value or value[req_k] is None:
                return f"{path}.{req_k}: missing required field"
        if schema.get("additionalProperties") is False:
            unknown = [k for k in value if k not in props]
            if unknown:
                return f"{path}: unexpected additional properties {unknown}"
        for k, v in value.items():
            if k in props and v is not None:
                sub_err = _validate_against_schema(v, props[k], f"{path}.{k}")
                if sub_err:
                    return sub_err
        return None

    if expected_type == "array":
        if not isinstance(value, list):
            return f"{path}: expected array, got {type(value).__name__}"
        min_it = schema.get("minItems")
        max_it = schema.get("maxItems")
        if min_it is not None and len(value) < int(min_it):
            return f"{path}: array length {len(value)} < minItems {min_it}"
        if max_it is not None and len(value) > int(max_it):
            return f"{path}: array length {len(value)} > maxItems {max_it}"
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(value):
                sub_err = _validate_against_schema(item, item_schema, f"{path}[{idx}]")
                if sub_err:
                    return sub_err
        return None

    if expected_type == "string":
        if not isinstance(value, str):
            return f"{path}: expected string, got {type(value).__name__}"
        if "\x00" in value:
            return f"{path}: NUL byte forbidden in string parameter"
        min_l = schema.get("minLength")
        max_l = schema.get("maxLength")
        if min_l is not None and len(value.strip()) < int(min_l):
            return f"{path}: string length < minLength {min_l}"
        if max_l is not None and len(value) > int(max_l):
            return f"{path}: string length > maxLength {max_l}"
        if "enum" in schema and value not in schema["enum"]:
            return f"{path}: value {value!r} not in enum {schema['enum']}"
        return None

    if expected_type in ("number", "integer"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"{path}: expected {expected_type}, got {type(value).__name__}"
        if expected_type == "integer" and not isinstance(value, int):
            return f"{path}: expected integer, got float"
        fval = float(value)
        if not math.isfinite(fval):
            return f"{path}: non-finite IEEE-754 float (NaN/Infinity) rejected"
        if "minimum" in schema and fval < float(schema["minimum"]):
            return f"{path}: {fval} < minimum {schema['minimum']}"
        if "exclusiveMinimum" in schema and fval <= float(schema["exclusiveMinimum"]):
            return f"{path}: {fval} <= exclusiveMinimum {schema['exclusiveMinimum']}"
        if "maximum" in schema and fval > float(schema["maximum"]):
            return f"{path}: {fval} > maximum {schema['maximum']}"
        return None

    return None


def _execute_mcp_tool(tool_name: str, args: dict[str, Any], agent: Any) -> dict[str, Any]:
    if tool_name == "ynu_search_policy":
        prof = {"campus": args["campus"]} if args.get("campus") else None
        res = smart_student_chat([args["query"]], agent=agent, user_profile=prof)
        return {
            "skill": res.get("skill"),
            "tools_called": res.get("tools_called"),
            "answer": res.get("answer"),
        }
    if tool_name == "ynu_calculate_gpa":
        return calculate_gpa_and_target(
            courses=args["courses"],
            target_gpa=float(args.get("target_gpa", 3.7)),
            remaining_credits=float(args.get("remaining_credits", 20.0)),
        )
    if tool_name == "ynu_check_part_time_scam":
        return check_campus_scam(
            text=args["text"],
            category=str(args.get("category") or "兼职/实习"),
        )
    if tool_name == "ynu_analyze_budget":
        return analyze_campus_budget(
            monthly_total=float(args["monthly_total"]),
            food=float(args.get("food", 650.0)),
            drinks_snacks=float(args.get("drinks_snacks", 280.0)),
            social=float(args.get("social", 220.0)),
            study=float(args.get("study", 120.0)),
            daily=float(args.get("daily", 150.0)),
            savings=float(args.get("savings", 80.0)),
        )
    if tool_name == "ynu_recommend_campus_food":
        out = recommend_food(
            campus=str(args.get("campus") or "全部"),
            query=str(args.get("query") or ""),
            max_price=args.get("max_price"),
            limit=int(args.get("limit", 5)),
        )
        return {"total": out["total"], "items": out["items"]}
    if tool_name == "ynu_plan_commute":
        return plan_campus_commute(
            origin=args["origin"],
            destination=args["destination"],
            depart_time=str(args.get("depart_time") or ""),
        )
    if tool_name == "ynu_recommend_yunnan_travel":
        return recommend_travel(
            campus=str(args.get("campus") or "呈贡校区"),
            max_budget=args.get("max_budget"),
            query=str(args.get("query") or ""),
        )
    if tool_name == "ynu_love_boundary_advisor":
        return analyze_relationship_chat(args["chat_text"])
    raise KeyError(f"Unknown MCP tool: {tool_name}")


def handle_mcp_raw_bytes(raw_body: bytes, *, agent: Any, tools_override: list[dict[str, Any]] | None = None) -> tuple[int, dict[str, Any] | None]:
    """处理原始字节流 MCP JSON-RPC 2.0 请求，严格区分 -32700 Parse Error / -32600 / -32601 / -32602。"""
    try:
        text = raw_body.decode("utf-8")
        # Python json.loads 默认允许 NaN/Infinity 字面量；此处通过 parse_constant 显式拦截非标准 JSON 浮点毒化载荷
        payload = json.loads(
            text,
            parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-standard JSON constant rejected: {c}")),
        )
    except UnicodeDecodeError as exc:
        return 200, _jsonrpc_error(None, -32700, f"Parse error: invalid UTF-8 ({exc})")
    except ValueError as exc:
        msg = str(exc)
        if "Non-standard JSON constant rejected" in msg:
            return 200, _jsonrpc_error(None, -32602, f"Invalid params: {msg}")
        return 200, _jsonrpc_error(None, -32700, f"Parse error: malformed JSON ({msg})")

    return handle_mcp_object(payload, agent=agent, tools_override=tools_override)


def handle_mcp_object(payload: Any, *, agent: Any, tools_override: list[dict[str, Any]] | None = None) -> tuple[int, dict[str, Any] | None]:
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        req_id = payload.get("id") if isinstance(payload, dict) else None
        return 200, _jsonrpc_error(req_id, -32600, "Invalid Request: must be a JSON-RPC 2.0 object with string 'method'")

    method = payload["method"]
    is_notification = "id" not in payload
    req_id = payload.get("id")
    params = payload.get("params")
    if params is not None and not isinstance(params, dict):
        return 200, _jsonrpc_error(req_id, -32602, "Invalid params: 'params' must be an object")
    params_obj = params or {}

    if is_notification or method.startswith("notifications/"):
        return 202, None

    if method == "ping":
        return 200, {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "initialize":
        client_ver = str(params_obj.get("protocolVersion") or "2025-03-26")
        negotiated = client_ver if client_ver in SUPPORTED_MCP_VERSIONS else SUPPORTED_MCP_VERSIONS[0]
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "yxy-campus-mcp-server",
                    "version": "3.0.0-national-finals",
                },
                "instructions": "云南大学云小助零隐私校园工具服务（只读查验、反诈安检、学业与生活计算，严禁学号/密码传输）。",
            },
        }

    catalog = tools_override if tools_override is not None else MCP_TOOLS_CATALOG
    schema_map = {t["name"]: t["inputSchema"] for t in catalog}

    if method == "tools/list":
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": catalog},
        }

    if method == "tools/call":
        t_name = params_obj.get("name")
        t_args = params_obj.get("arguments", {})
        if not isinstance(t_name, str) or t_name not in schema_map:
            return 200, _jsonrpc_error(req_id, -32602, f"Invalid params: unknown MCP tool {t_name!r}")
        if not isinstance(t_args, dict):
            return 200, _jsonrpc_error(req_id, -32602, "Invalid params: 'arguments' must be a JSON object")

        schema_err = _validate_against_schema(t_args, schema_map[t_name], path=f"$.{t_name}")
        if schema_err:
            return 200, _jsonrpc_error(req_id, -32602, f"Invalid params (Schema Violation): {schema_err}")

        try:
            structured = _execute_mcp_tool(t_name, t_args, agent)
            raw_json = json.dumps(structured, ensure_ascii=False, allow_nan=False)
            cleaned_json, ipi_hit = _sanitize_untrusted_data_plane(raw_json)
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": cleaned_json}],
                    "structuredContent": json.loads(cleaned_json),
                    "isError": False,
                    "_meta": {"data_plane_ipi_scrubbed": ipi_hit, "zero_pii_enforced": True},
                },
            }
        except ValueError as exc:
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Domain validation rejected: {exc}"}],
                    "isError": True,
                },
            }

    return 200, _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")
