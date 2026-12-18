"""MCP stdio surface: JSON-RPC server exposing safe read/planning tools."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.cli import main
from minimax_movies.mcp.server import handle_message, serve

REPO = Path(__file__).resolve().parents[2]
EXAMPLE_BRIEF = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _rpc(method, params=None, msg_id=1):
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if msg_id is not None:
        msg["id"] = msg_id
    return msg


def _call_tool(name, arguments):
    response = handle_message(
        _rpc("tools/call", {"name": name, "arguments": arguments}, msg_id=7)
    )
    assert response["id"] == 7
    result = response["result"]
    text = result["content"][0]["text"]
    return result, text


def test_initialize_advertises_tools_capability():
    response = handle_message(
        _rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    )
    assert response["jsonrpc"] == "2.0"
    result = response["result"]
    assert result["protocolVersion"]
    assert result["capabilities"]["tools"] == {}
    assert result["serverInfo"]["name"] == "minimax-movies"
    assert result["serverInfo"]["version"] == "0.2.0"


def test_initialized_notification_gets_no_response():
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_tools_list_names_safe_read_only_tools_with_schemas():
    response = handle_message(_rpc("tools/list", msg_id=2))
    tools = response["result"]["tools"]
    by_name = {tool["name"]: tool for tool in tools}
    assert set(by_name) == {"movie_status", "brief_check", "plan_preview", "benchmark_evaluate"}
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
    assert by_name["movie_status"]["inputSchema"]["required"] == ["movie_dir"]
    assert by_name["brief_check"]["inputSchema"]["required"] == ["brief_path"]
    assert by_name["plan_preview"]["inputSchema"]["required"] == ["brief_path"]
    assert by_name["benchmark_evaluate"]["inputSchema"]["required"] == ["suite"]


def test_brief_check_tool_reports_ok_and_gaps(tmp_path):
    result, text = _call_tool("brief_check", {"brief_path": str(EXAMPLE_BRIEF)})
    assert result.get("isError") is False
    data = json.loads(text)
    assert data["ok"] is True
    assert data["gaps"] == []

    bad = tmp_path / "bad.yaml"
    brief = yaml.safe_load(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
    brief["movie"]["title"] = ""
    bad.write_text(yaml.safe_dump(brief, sort_keys=False), encoding="utf-8")
    result, text = _call_tool("brief_check", {"brief_path": str(bad)})
    assert result.get("isError") is False
    data = json.loads(text)
    assert data["ok"] is False
    assert data["gaps"]


def test_plan_preview_tool_returns_deterministic_plan_summary():
    result, text = _call_tool("plan_preview", {"brief_path": str(EXAMPLE_BRIEF)})
    assert result.get("isError") is False
    data = json.loads(text)
    assert data["deterministic"] is True
    assert data["title"] == "The Last Garden"
    assert data["shots_planned"] == 4
    assert data["total_duration_seconds"] == 30
    assert data["resolution"] == "1280x704"
    assert [s["id"] for s in data["shots"]] == ["s01", "s02", "s03", "s04"]
    assert all({"id", "duration_seconds", "prompt", "action", "seed", "width", "height", "fps"} <= set(s) for s in data["shots"])


def test_movie_status_tool_reads_workspace(tmp_path):
    movie = tmp_path / "m"
    movie.mkdir()
    plan = {
        "schema_version": 1,
        "title": "T",
        "shots": [{"id": "s01", "order": 1, "duration_seconds": 8, "seed": 1, "prompt": "p"}],
    }
    (movie / "plan.yaml").write_text(yaml.safe_dump(plan), encoding="utf-8")
    result, text = _call_tool("movie_status", {"movie_dir": str(movie)})
    assert result.get("isError") is False
    data = json.loads(text)
    assert data["shots"][0]["shot"] == "s01"
    assert data["shots"][0]["state"] == "planned"

    result, text = _call_tool("movie_status", {"movie_dir": str(tmp_path / "missing")})
    assert result.get("isError") is True
    assert "plan.yaml not found" in text


def test_benchmark_evaluate_tool_runs_offline_without_rubric(tmp_path):
    movies_root = tmp_path / "movies"
    movies_root.mkdir()
    result, text = _call_tool(
        "benchmark_evaluate",
        {
            "suite": str(REPO / "specs" / "benchmarks" / "h3-mini"),
            "movies_root": str(movies_root),
        },
    )
    assert result.get("isError") is False
    data = json.loads(text)
    agg = data["aggregate"]
    assert agg["briefs_total"] == 7
    assert agg["briefs_plan_ok"] == 7
    assert agg["shots_planned"] == 32
    assert agg["rubric_scored"] == 0


def test_unknown_tool_and_method_errors_are_structured():
    result, text = _call_tool("nope", {})
    assert result.get("isError") is True
    assert "unknown tool" in text

    response = handle_message(_rpc("does/not/exist", msg_id=3))
    assert response["id"] == 3
    assert response["error"]["code"] == -32601


def test_serve_handles_notifications_bad_json_and_multiple_requests():
    lines = [
        json.dumps(_rpc("initialize", {"protocolVersion": "2025-06-18"}, 1)),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "not json at all",
        json.dumps(_rpc("tools/list", msg_id=2)),
    ]
    out = io.StringIO()
    assert serve(io.StringIO("\n".join(lines) + "\n"), out) == 0
    replies = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    assert len(replies) == 3
    ids = [r.get("id") for r in replies]
    assert ids[0] == 1 and ids[1] is None and ids[2] == 2
    assert replies[1]["error"]["code"] == -32700


def test_cli_mcp_verb_serves_stdio(monkeypatch, capsys):
    payload = "\n".join(
        [
            json.dumps(_rpc("initialize", {"protocolVersion": "2025-06-18"}, 1)),
            json.dumps(_rpc("tools/list", msg_id=2)),
        ]
    ) + "\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    assert main(["mcp"]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(lines) == 2
    assert json.loads(lines[0])["result"]["serverInfo"]["name"] == "minimax-movies"
    assert {t["name"] for t in json.loads(lines[1])["result"]["tools"]} == {
        "movie_status",
        "brief_check",
        "plan_preview",
        "benchmark_evaluate",
    }
