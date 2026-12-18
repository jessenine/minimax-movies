# e11s01 — Read-only MCP stdio server and agent skill

Epic: e11 (Agent surface, storyboard viewer and 0.2.0 packaging)
Risk: P1

## Story

As an agent using this repo, I want a safe MCP surface and a skill document so I can inspect a
movie workspace, gate a brief, preview a deterministic plan and evaluate a benchmark suite without
driving the CLI through shell strings or risking an accidental render.

## Acceptance criteria

1. `python -m minimax_movies mcp` serves newline-delimited JSON-RPC 2.0 on stdin/stdout:
   `initialize` (protocolVersion, `tools` capability, serverInfo name `minimax-movies` and package
   version), `notifications/initialized` (no reply), `tools/list`, `tools/call`. Bad JSON returns a
   `-32700` parse error and the loop continues; unknown methods return `-32601`.
2. Tools (read-only; none renders media or calls a worker):
   - `movie_status {movie_dir}` → structured status report; missing workspace returns `isError: true`;
   - `brief_check {brief_path}` → `{ok, gaps, brief_path}` from the real brief gate;
   - `plan_preview {brief_path}` → title, deterministic flag (two identical compiles), shot count,
     total duration, resolution, per-shot id/duration/prompt/action/seed/size/fps/engine;
   - `benchmark_evaluate {suite, movies_root?, rubric?}` → aggregate + per-brief summary; rubric is
     off by default.
3. Tool failures are returned as `result.isError: true` text results (server never crashes);
   unknown tool names return `isError: true` with `unknown tool`.
4. `skills/minimax-movies/SKILL.md` documents the movie loop, MCP tools, benchmark/viewer commands
   and hard pitfalls for agents.

## Verification Script

1. Run `python -m pytest tests/mcp`: initialize/list/call schemas, brief gate ok+gaps, plan preview
   determinism, status workspace, offline benchmark, error paths, stdio loop and CLI `mcp` verb.
