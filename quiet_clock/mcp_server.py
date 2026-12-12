#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quiet_clock import __version__
from quiet_clock.time_context import current_time_info, deadline_info, human_duration, utc_now
from quiet_clock.transcript import (
    DEFAULT_SNIPPET_CHARS,
    ThreadRef,
    find_messages,
    load_timeline,
    matching_items,
    missing_thread_error,
    normalize_snippet_chars,
    resolve_thread,
)

SERVER_NAME = "quiet_clock"
SERVER_VERSION = __version__


def bool_arg(arguments: dict[str, Any], name: str, default: bool = False) -> bool:
    value = arguments.get(name, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in {"1", "true", "yes", "on"}
    return False


def privacy_args(arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "include_snippets": bool_arg(arguments, "include_snippets", True),
        "snippet_chars": normalize_snippet_chars(arguments.get("snippet_chars", DEFAULT_SNIPPET_CHARS)),
        "debug_paths": bool_arg(arguments, "debug_paths", False),
    }


def thread_info(ref: ThreadRef, privacy: dict[str, Any]) -> dict[str, Any]:
    return ref.as_dict(
        include_path=privacy["debug_paths"],
        include_context=privacy["include_snippets"] and privacy["snippet_chars"] > 0,
    )


def tool_now(arguments: dict[str, Any]) -> dict[str, Any]:
    now = utc_now()
    result = {"ok": True, "time": current_time_info(now)}
    if "deadline" in arguments:
        try:
            result["deadline"] = deadline_info(arguments["deadline"], now)
        except (ValueError, OverflowError):
            return {"ok": False, "error": "Use an ISO 8601 deadline with Z or a UTC offset, e.g. 2030-06-01T14:30:00-07:00."}
    return result


def tool_thread_timeline(arguments: dict[str, Any]) -> dict[str, Any]:
    thread_id = arguments.get("thread_id") or None
    allow_latest = bool_arg(arguments, "allow_latest", False)
    last_n = int(arguments.get("last_n") or 25)
    include_tools = bool_arg(arguments, "include_tools", False)
    privacy = privacy_args(arguments)
    ref = resolve_thread(thread_id, allow_latest=allow_latest)
    if not ref:
        return {**missing_thread_error(), "items": []}
    items = load_timeline(ref.rollout_path, include_tools=include_tools, max_bytes=None)
    selected = items[-max(1, min(last_n, 200)) :]
    return {
        "ok": True,
        "thread": thread_info(ref, privacy),
        "count": len(selected),
        "items": [
            item.as_dict(privacy["snippet_chars"], include_snippet=privacy["include_snippets"])
            for item in selected
        ],
    }


def _find_item(arguments: dict[str, Any]):
    occurrence = arguments.get("occurrence", "latest")
    if occurrence not in ("first", "latest"):
        return None, None, "occurrence must be first or latest"
    thread_id = arguments.get("thread_id") or None
    allow_latest = bool_arg(arguments, "allow_latest", False)
    ref = resolve_thread(thread_id, allow_latest=allow_latest)
    if not ref:
        return None, None, missing_thread_error()["error"]
    message_id = arguments.get("message_id") or ""
    turn_id = arguments.get("turn_id") or ""
    query = arguments.get("query") or ""
    include_tools = bool(message_id) or arguments.get("role") == "tool"
    items = load_timeline(ref.rollout_path, include_tools=include_tools)
    if message_id:
        for item in items:
            if item.id == message_id:
                return ref, item, ""
    if turn_id:
        # A completed turn also has a task_complete event. Measure from the start.
        for item in items:
            if item.item_type in ("task_started", "turn_context") and item.turn_id == turn_id:
                return ref, item, ""
        return ref, None, "No recorded start for that turn"
    if query:
        if not isinstance(query, str) or not query.strip():
            return ref, None, "Expected search text"
        ordered = items if occurrence == "first" else reversed(items)
        match = next(matching_items(ordered, query, arguments.get("role")), None)
        if match:
            return ref, match, ""
    return ref, None, "No matching message or turn found"


def tool_elapsed_since(arguments: dict[str, Any]) -> dict[str, Any]:
    privacy = privacy_args(arguments)
    ref, item, error = _find_item(arguments)
    if not item:
        return {"ok": False, "error": error}
    now = utc_now()
    elapsed = now - item.timestamp
    if elapsed < timedelta(0):
        return {"ok": False, "error": "The recorded timestamp is in the future. Check the system clock."}
    return {
        "ok": True,
        "thread": thread_info(ref, privacy),
        "target": item.as_dict(privacy["snippet_chars"], include_snippet=privacy["include_snippets"]),
        "elapsed_ms": elapsed // timedelta(milliseconds=1),
        "elapsed_human": human_duration(elapsed.total_seconds()),
        "now": current_time_info(now),
    }


def tool_find_message(arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query") or "")
    role = arguments.get("role") or None
    limit = int(arguments.get("limit") or 10)
    thread_id = arguments.get("thread_id") or None
    allow_latest = bool_arg(arguments, "allow_latest", False)
    privacy = privacy_args(arguments)
    return find_messages(
        query=query,
        role=role,
        limit=max(1, min(limit, 50)),
        thread_id=thread_id,
        allow_latest=allow_latest,
        include_snippets=privacy["include_snippets"],
        snippet_chars=privacy["snippet_chars"],
        debug_paths=privacy["debug_paths"],
        occurrence=arguments.get("occurrence", "latest"),
    )


def tool_staleness_report(arguments: dict[str, Any]) -> dict[str, Any]:
    thread_id = arguments.get("thread_id") or None
    allow_latest = bool_arg(arguments, "allow_latest", False)
    current_prompt = str(arguments.get("current_prompt") or "")
    privacy = privacy_args(arguments)
    ref = resolve_thread(thread_id, allow_latest=allow_latest)
    if not ref:
        return missing_thread_error()
    items = load_timeline(ref.rollout_path, include_tools=False, max_bytes=None)
    now = utc_now()
    users = [item for item in items if item.role == "user" and item.timestamp <= now]
    notes: list[str] = []
    long_gaps: list[dict[str, Any]] = []
    previous = None
    for item in users:
        if previous:
            delta = (item.timestamp - previous.timestamp).total_seconds()
            if delta >= 60 * 60:
                long_gaps.append(
                    {
                        "from": previous.as_dict(privacy["snippet_chars"], include_snippet=privacy["include_snippets"]),
                        "to": item.as_dict(privacy["snippet_chars"], include_snippet=privacy["include_snippets"]),
                        "elapsed_human": human_duration(delta),
                    }
                )
        previous = item
    if users:
        since_last = (now - users[-1].timestamp).total_seconds()
        if since_last >= 6 * 60 * 60:
            notes.append("Long pause since latest user message; live state may be stale.")
        if users[-1].timestamp.astimezone().date() != now.astimezone().date():
            notes.append("Local date changed since latest user message; clarify relative dates.")
    lowered = current_prompt.lower()
    if any(word in lowered for word in ["today", "yesterday", "tomorrow", "latest", "recent", "now"]):
        notes.append("Prompt contains relative timing language; use exact dates/times when answering.")
    return {
        "ok": True,
        "thread": thread_info(ref, privacy),
        "now": current_time_info(now),
        "latest_user": users[-1].as_dict(privacy["snippet_chars"], include_snippet=privacy["include_snippets"]) if users else None,
        "long_gaps": long_gaps[-10:],
        "notes": notes,
    }


THREAD_TOOL_OPTIONS: dict[str, Any] = {
    "thread_id": {"type": "string", "description": "Preferred. Pass the session/thread id from Quiet Clock hook context."},
    "allow_latest": {"type": "boolean", "description": "Explicitly allow fallback to the most recently updated local Codex thread."},
    "include_snippets": {"type": "boolean", "description": "Set false to omit snippets, thread title and working directory. Defaults true."},
    "snippet_chars": {"type": "integer", "minimum": 0, "maximum": 1000, "description": "Maximum characters per snippet."},
    "debug_paths": {"type": "boolean", "description": "Include raw local transcript path for debugging. Defaults false."},
}


SEARCH_OPTIONS = {
    "role": {"type": "string", "enum": ["user", "assistant", "system", "tool"]},
    "occurrence": {
        "type": "string", "enum": ["first", "latest"], "default": "latest",
        "description": "Choose the earliest or latest matching text. Use first with role=user for the original request.",
    },
}


TOOLS: dict[str, tuple[str, dict[str, Any], Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "now": (
        "Read the clock without thread access. Optionally measure time left until a deadline. Does not set a timer.",
        {
            "type": "object",
            "properties": {
                "deadline": {"type": "string", "description": "ISO 8601 timestamp with Z or an explicit UTC offset."}
            },
            "additionalProperties": False,
        },
        tool_now,
    ),
    "thread_timeline": (
        "Return compact chronology for a Codex thread.",
        {
            "type": "object",
            "properties": {
                **THREAD_TOOL_OPTIONS,
                "last_n": {"type": "integer", "minimum": 1, "maximum": 200},
                "include_tools": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        tool_thread_timeline,
    ),
    "elapsed_since": (
        "Measure time since a message, the start of a turn, or a text match. Role and occurrence apply to text only.",
        {
            "type": "object",
            "properties": {
                **THREAD_TOOL_OPTIONS,
                "message_id": {"type": "string"},
                "turn_id": {"type": "string"},
                "query": {"type": "string"},
                **SEARCH_OPTIONS,
            },
            "additionalProperties": False,
        },
        tool_elapsed_since,
    ),
    "find_message": (
        "Find messages by text. A role filter can restrict results to a speaker or tool names.",
        {
            "type": "object",
            "properties": {
                **THREAD_TOOL_OPTIONS,
                "query": {"type": "string"},
                **SEARCH_OPTIONS,
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        tool_find_message,
    ),
    "staleness_report": (
        "Report long pauses, day changes, stale context risk, and exact-date hints.",
        {
            "type": "object",
            "properties": {
                **THREAD_TOOL_OPTIONS,
                "current_prompt": {"type": "string"},
            },
            "additionalProperties": False,
        },
        tool_staleness_report,
    ),
}


def tool_list() -> list[dict[str, Any]]:
    annotations = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    return [
        {"name": name, "description": desc, "inputSchema": schema, "annotations": annotations}
        for name, (desc, schema, _func) in TOOLS.items()
    ]


def result_content(result: dict[str, Any]) -> dict[str, Any]:
    # Keep the response shape conservative for broad Codex MCP compatibility.
    # The JSON payload remains available in text content for callers to parse.
    return {
        "content": [{"type": "text", "text": json.dumps(result, indent=2, sort_keys=True)}],
        "isError": not bool(result.get("ok", True)),
    }


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        protocol = params.get("protocolVersion") or "2024-11-05"
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": protocol,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": tool_list()}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if name not in TOOLS:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }
        try:
            result = TOOLS[name][2](arguments)
        except OSError:
            result = {"ok": False, "error": "The local transcript could not be read."}
        except Exception as exc:  # Never echo file paths or the caller's input.
            result = {"ok": False, "error": f"Quiet Clock could not process the request ({type(exc).__name__})."}
        return {"jsonrpc": "2.0", "id": request_id, "result": result_content(result)}

    if request_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
            response = handle_request(message)
        except Exception as exc:  # pragma: no cover - protocol fallback
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse/server error: {type(exc).__name__}"},
            }
        if response is not None:
            print(json.dumps(response, separators=(",", ":")), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
