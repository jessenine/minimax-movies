"""Minimal MCP (Model Context Protocol) stdio server exposing safe read/planning tools.

Speaks newline-delimited JSON-RPC 2.0 on stdin/stdout: initialize, notifications/initialized,
tools/list, tools/call. Tools never render media or call ComfyUI workers; they read workspaces,
run the brief gate, preview deterministic plans and evaluate benchmark suites offline (rubric
optional, off by default). Secrets stay in the environment and are never returned.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from minimax_movies import __version__
from minimax_movies.bench.runner import evaluate_suite, load_suite
from minimax_movies.brief import check_brief, load_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.status.report import build_status

PROTOCOL_VERSION = "2025-06-18"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "movie_status",
        "description": "Report every planned shot state (planned..assembled), QA summary and final cut presence for a movie workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"movie_dir": {"type": "string", "description": "Movie workspace folder containing plan.yaml"}},
            "required": ["movie_dir"],
        },
    },
    {
        "name": "brief_check",
        "description": "Run the brief gate on a brief.yaml and return ok plus any gaps.",
        "inputSchema": {
            "type": "object",
            "properties": {"brief_path": {"type": "string", "description": "Path to a brief.yaml file"}},
            "required": ["brief_path"],
        },
    },
    {
        "name": "plan_preview",
        "description": "Compile a brief twice and return a deterministic shot-plan summary without writing files.",
        "inputSchema": {
            "type": "object",
            "properties": {"brief_path": {"type": "string", "description": "Path to a confirmed brief.yaml"}},
            "required": ["brief_path"],
        },
    },
    {
        "name": "benchmark_evaluate",
        "description": "Evaluate a benchmark suite offline (plan gates + existing rendered artifacts); optional VLM rubric is off by default.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "suite": {"type": "string", "description": "Benchmark suite folder with suite.yaml"},
                "movies_root": {"type": "string", "description": "Root holding movie workspaces (default movies)"},
                "rubric": {"type": "boolean", "description": "Score contact sheets with the VLM rubric (default false)"},
            },
            "required": ["suite"],
        },
    },
]
_TOOL_NAMES = {tool["name"] for tool in TOOLS}


class ToolError(Exception):
    """A tool call failed; returned to the client as an MCP result with isError true."""


def _tool_movie_status(args: dict[str, Any]) -> dict[str, Any]:
    movie_dir = str(args.get("movie_dir") or "")
    if not movie_dir:
        raise ToolError("movie_dir is required")
    return build_status(movie_dir)


def _tool_brief_check(args: dict[str, Any]) -> dict[str, Any]:
    brief_path = str(args.get("brief_path") or "")
    if not brief_path:
        raise ToolError("brief_path is required")
    brief = load_brief(brief_path)
    gaps = check_brief(brief, load_question_bank())
    return {"ok": not gaps, "gaps": gaps, "brief_path": brief_path}


def _tool_plan_preview(args: dict[str, Any]) -> dict[str, Any]:
    brief_path = str(args.get("brief_path") or "")
    if not brief_path:
        raise ToolError("brief_path is required")
    brief = load_brief(brief_path)
    bank = load_question_bank()
    plan = compile_plan(brief, bank)
    second = compile_plan(brief, bank)
    shots = plan.get("shots") or []
    return {
        "title": plan.get("title"),
        "deterministic": plan_yaml(plan) == plan_yaml(second),
        "shots_planned": len(shots),
        "total_duration_seconds": plan.get("total_duration_seconds"),
        "resolution": f"{(shots[0].get('width') if shots else '')}x{(shots[0].get('height') if shots else '')}"
        if shots
        else "",
        "shots": [
            {
                "id": shot.get("id"),
                "duration_seconds": shot.get("duration_seconds"),
                "prompt": shot.get("prompt"),
                "action": shot.get("action"),
                "seed": shot.get("seed"),
                "width": shot.get("width"),
                "height": shot.get("height"),
                "fps": shot.get("fps"),
                "engine": shot.get("engine"),
            }
            for shot in shots
        ],
    }


def _tool_benchmark_evaluate(args: dict[str, Any]) -> dict[str, Any]:
    suite_path = str(args.get("suite") or "")
    if not suite_path:
        raise ToolError("suite is required")
    movies_root = str(args.get("movies_root") or "movies")
    rubric = bool(args.get("rubric", False))
    suite = load_suite(suite_path)
    report = evaluate_suite(suite, movies_root=movies_root, rubric=rubric)
    return {
        "suite_id": report["suite_id"],
        "aggregate": report["aggregate"],
        "briefs": [
            {
                "id": brief["id"],
                "title": brief["title"],
                "plan_ok": brief["plan_ok"],
                "shots_planned": brief["shots_planned"],
                "rendered_shots": brief["rendered_shots"],
                "rubric_scored": brief["rubric_scored"],
            }
            for brief in report["briefs"]
        ],
    }


_DISPATCH = {
    "movie_status": _tool_movie_status,
    "brief_check": _tool_brief_check,
    "plan_preview": _tool_plan_preview,
    "benchmark_evaluate": _tool_benchmark_evaluate,
}


def _text_result(text: str, *, is_error: bool) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _error_response(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle_message(message: Any) -> dict[str, Any] | None:
    """Handle one JSON-RPC message; notifications return None."""
    if not isinstance(message, dict):
        return _error_response(None, -32600, "invalid request: expected an object")
    msg_id = message.get("id")
    method = message.get("method")
    if not isinstance(method, str) or not method:
        if "id" in message:
            return _error_response(msg_id, -32600, "invalid request: missing method")
        return None
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "minimax-movies", "version": __version__},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if not isinstance(name, str) or name not in _TOOL_NAMES:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": _text_result(f"error: unknown tool: {name}", is_error=True),
            }
        try:
            payload = _DISPATCH[name](arguments)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": _text_result(json.dumps(payload, indent=2), is_error=False),
            }
        except ToolError as exc:
            return {"jsonrpc": "2.0", "id": msg_id, "result": _text_result(f"error: {exc}", is_error=True)}
        except Exception as exc:  # tool errors are reported, never crash the server
            return {"jsonrpc": "2.0", "id": msg_id, "result": _text_result(f"error: {exc}", is_error=True)}
    if msg_id is None:
        return None
    return _error_response(msg_id, -32601, f"method not found: {method}")


def serve(in_stream: TextIO | None = None, out_stream: TextIO | None = None) -> int:
    """Serve newline-delimited JSON-RPC until EOF on the input stream."""
    reader = in_stream or sys.stdin
    writer = out_stream or sys.stdout
    for line in reader:
        text = line.strip()
        if not text:
            continue
        try:
            message = json.loads(text)
        except (TypeError, ValueError) as exc:
            response = _error_response(None, -32700, f"parse error: {exc}")
        else:
            response = handle_message(message)
        if response is not None:
            writer.write(json.dumps(response) + "\n")
            writer.flush()
    return 0
