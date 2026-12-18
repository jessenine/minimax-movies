---
name: minimax-movies
description: Drive the minimax-movies pipeline — turn a movie idea into a confirmed brief, deterministic plan, storyboard, MiniMax H3 shots with QA, Music 3 bed and ffmpeg cut; expose status/bench/viewer and MCP tools to agents.
---

# minimax-movies agent skill

Use this when the user describes a movie/animation to make or asks to inspect/benchmark an
existing movie workspace in this repo.

## Movie loop (never skip the interview)

1. **Seed** the user's description verbatim as the logline. Do not render or prompt yet.
2. **Interview** with `docs/INTERVIEW_PLAYBOOK.md` + `specs/product/INTERVIEW_QUESTION_BANK.yaml`;
   ask at most 3 questions per batch, always proposing a default derived from the logline.
3. **Ingest sources** (`python -m minimax_movies sources ingest movies/<slug>`), resolving every
   file/link before confirmation.
4. **Write brief** at `movies/<slug>/brief.yaml` and run
   `python -m minimax_movies brief check movies/<slug>/brief.yaml`.
5. **Confirm** the compact creative contract with the user in plain words; only then set
   `confirmed_by_user: true`.
6. **Plan** (`python -m minimax_movies plan movies/<slug>`), review plan.md with the user.
7. **Storyboard** (`python -m minimax_movies storyboard movies/<slug>`), get still approval.
8. **Shoot** (`python -m minimax_movies shoot movies/<slug>`; renders MiniMax H3 FastH3 shots on
   mac-studio via `worker_policy.shot_worker: mac-studio` (h3-metal, 4-step); `--url` forces legacy
   ComfyUI on cruisah; polished mode retries failed QA with seed base+attempt*1000).
9. **Sound** (`python -m minimax_movies music movies/<slug>`).
10. **Assemble** (`python -m minimax_movies assemble movies/<slug>`) and verify the ffprobe gate.
11. **Status / viewer / benchmark**:
    - `python -m minimax_movies status movies/<slug> [--json]`
    - `python -m minimax_movies viewer movies/<slug>` → static `movies/<slug>/viewer/index.html`
    - `python -m minimax_movies bench specs/benchmarks/h3-mini [--no-rubric]`

## Read-only MCP server

`python -m minimax_movies mcp` speaks newline-delimited JSON-RPC 2.0 (initialize, tools/list,
tools/call) on stdin/stdout. Tools: `movie_status`, `brief_check`, `plan_preview`,
`benchmark_evaluate` (rubric off by default). No tool renders media or calls workers.

## Pitfalls

- Never start renders or write prompts before the user confirms the brief.
- Never call paid cloud video nodes (`ComfyCloud*`, `MinimaxHailuo*`, fal) — local mac-studio h3-metal or local cruisah ComfyUI H3 only.
- Never require jix-omen for a release gate; a sleeping jix-omen is a warning.
- H3 dims must be on the 32 px grid (1280x720 snaps to 1280x704); plans record the requested size.
- Native h3-metal geometry must be multiples of 32 with width*height <= 768*1344; Ref2VA is not installed on mac-studio, so reference-to-video fails closed.
- Vision verdicts come only from strict JSON `content` (reasoning lanes get max_tokens 4096);
  never more than 4 images per request.
- Generated media stays in `movies/<slug>/` or `.cache/`; nothing loose at the `Y:` root.
- Run `python -m pytest` and the specs gates before claiming done.
