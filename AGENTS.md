# minimax-movies — AI Agents

> Canonical project context for **pi**, **Claude Code**, **Cursor**, **OpenCode** and any
> AGENTS.md-native tool. `CLAUDE.md` points here. Read `CONVENTIONS.md` before touching git.

## Project

Turn a described movie or animation into a finished, playable film using native MiniMax H3 FastH3
on `mac-studio` (h3-metal via `worker_policy.shot_worker`) for video shots and ComfyUI on `cruisah`
for storyboard stills and Music 3, with `jix-omen` as the overflow worker when needed.

Stack: Python 3.11+ CLI (`python -m minimax_movies`), stdlib HTTP, PyYAML, pytest, ffmpeg/ffprobe
on this box. ComfyUI HTTP API on the render workers. No npm build.

## The movie loop — run this when the user describes a movie

This project exists so that **"I want to make a movie about X"** becomes a confirmed brief, a shot
plan, renders, and a cut. Every time the user describes a movie idea, act as the studio:

1. **Seed** — capture the user's description verbatim as the logline (`movie.logline`). Do NOT start
   rendering or writing prompts yet.
2. **Interview** — open `docs/INTERVIEW_PLAYBOOK.md` and the question bank at
   `specs/product/INTERVIEW_QUESTION_BANK.yaml`. Ask only what the render pipeline needs, in
   batches of at most 3 questions, and **always propose a default derived from the logline** for
   every slot. Never guess silently: an unanswered slot is either answered by the user or recorded
   as `source: default` and shown to the user in the echo. The user may supply their own source
   material at any point — local file paths or http(s) links for style images, character images,
   voice samples, narrator voice and reference music — recorded in the source slots
   (`look.reference_files`, `characters[].reference_files`, `characters[].voice_sample`,
   `words.narration.voice_sample`, `sound.music.reference_audio`).
3. **Ingest sources** — `python -m minimax_movies sources ingest movies/<slug>` copies local files
   or downloads links into `movies/<slug>/sources/` with sha256 and `sources/manifest.json`. An
   unresolved source blocks the brief gate until fixed or explicitly dropped; renders only read
   the local copy. Character reference images can propose appearance anchors through the vision
   judge chain.
4. **Write the brief** — `movies/<slug>/brief.yaml` following the schema in
   `specs/templates/brief.template.yaml`. Run `python -m minimax_movies brief check`. Every required
   slot must be set or explicitly defaulted.
5. **Confirm the creative contract** — echo a compact summary: title, runtime/format, look,
   characters, words, sound, deliverable, any source material, and list every defaulted slot. Only
   after the user says yes in plain words, set `confirmed_by_user: true`. No confirmation → no
   plan, no render.
6. **Plan** — `python -m minimax_movies plan movies/<slug>` compiles the brief into a deterministic
   `plan.yaml` + `plan.md` storyboard script (shot list with prompt, motion, camera, references,
   dialogue, music cue, engine, size, fps, seed). Review the plan with the user before rendering.
7. **Storyboard** — `python -m minimax_movies storyboard movies/<slug>` renders one keyframe still
   per shot on the primary worker; ask the user to approve the stills (contact sheet) before
   paying for motion.
8. **Shoot** — `python -m minimax_movies shoot movies/<slug>` animates each still with MiniMax H3
   image-to-video on mac-studio via native h3-metal FastH3 (`worker_policy.shot_worker`), resumable
   per shot, with QA and bounded retries per `deliverable.quality_mode`. Reference-to-video fails
   closed until Ref2VA weights are installed; `shoot --url` explicitly uses legacy ComfyUI on cruisah
   for debugging.
9. **Sound** — `python -m minimax_movies music movies/<slug>` renders the music bed (MiniMax Music
   3) and attaches dialogue per shot.
10. **Assemble** — `python -m minimax_movies assemble movies/<slug>` cuts the shots in plan order
    with ffmpeg into `movies/<slug>/final/<slug>.mp4` and proves duration/streams with ffprobe.
11. **Status** — `python -m minimax_movies status movies/<slug>` lists every shot and its state
    (planned → stilled → rendered → qa_passed → assembled) so a session can resume anywhere.

> A web UI is planned but the owner has said it is fine to delay it until after 1.0
> (`specs/product/ROADMAP.md`). For 0.1.0 the interface is this CLI + the agent playbook.

> 0.1.0 is the walking skeleton: steps 1–9 are built epic by epic (see `specs/release-plan.yaml`).
> Until a step exists, use the playbook manually and say so — do not pretend a render ran.

## Render workers (checked 2026-12-18)

| Worker | Role | Endpoint | Facts |
| --- | --- | --- | --- |
| **mac-studio** | H3 video shot renderer (`shot_worker`) | `ssh mac-studio` (`jix@192.168.1.134`) | Apple M5 Max, 48 GiB, macOS 27.3. `zuiho-kai/h3-metal` at `~/src/h3-metal/h3`; FastH3 4-step with `--use-int8-row-fc2`; weights `~/models/MiniMax-H3` (FL2VA + FastH3-4step, 147.9 GB). Verified 2026-12-18 (768x448 smoke + 1280x704 192-frame first-frame I2V). Ref2VA weights not installed. Host sleeps; wake with UniFi `cmd/devmgr` wake API. |
| **cruisah** | ComfyUI primary (storyboard stills, Music 3, `shoot --url` debug) | `http://cruisah.localdomain:8188` (LAN `192.168.1.189`) | ComfyUI **0.49.0**, RTX 3060 **12 GB** VRAM (~11.8 GB free idle), 1322 nodes, templates 0.11.139. MiniMax H3 and Music 3 installed natively. |
| **jix-omen** | overflow worker + last-resort vision judge | `192.168.1.215` — Ollama `:11434` (`qwen2.5vl:7b`), ComfyUI `:8188` when started | Desktop that sleeps ~00:30–06:30 (wake via the `jix-wol` procedure). **Never** on the critical path of 0.1.0; a sleeping jix-omen is a warning. |
| **local DeepSeek 1214** | vision QA, first choice | `http://192.168.1.200:8000/v1`, model `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2` | vLLM lane, 1M ctx. Reasoning model → `max_tokens` ≥ 1500, read `content` only. Max **4 images** per request. |
| **local Qwen4** | vision QA, alternate | `http://192.168.1.251:8888/v1`, model `Qwen4-35B-A3B` | `vision: true`, max 4 images per request. |

MiniMax H3 nodes verified present on cruisah: `MiniMaxH3ImageToVideo`, `MiniMaxH3ReferenceToVideo`,
`MiniMaxH3ContextWindows`, `MiniMaxH3ImageConditioning`, `MiniMaxH3AddGuide`, `MiniMaxH3SigmaShift`,
`MiniMaxH3FunControlNetApply`, `EmptyMiniMaxH3LatentAV`, `MiniMaxMusic3TextEncode`,
`EmptyMiniMaxMusic3LatentAudio`, `MinimaxH3ImageNode`. Cloud/paid nodes (`ComfyCloudMiniMaxH3*`,
`MinimaxHailuo*`) are **not** used — local H3 only.

Worker config lives in `config/workers.yaml`; `worker_policy.primary` selects ComfyUI (cruisah) and
`worker_policy.shot_worker` selects mac-studio (`kind: h3-metal`). The exact endpoint, thresholds, vision judge chain
(`vision_qa.backends`: local DeepSeek 1214 → local Qwen4 → jix-omen Ollama), probe paths and
per-movie `tts.profiles` (e.g. `chatterbox-rs` reference voice clone keyed by movie slug) are
there, not hard-coded in agents' heads. Never silently substitute the default `say` voice for a
movie whose brief requires a cloned reference voice — either the profile produces the stem or
the sound stage fails closed.

## Commands

All commands run from the repo root. `python` on this box is 3.14; `ffmpeg`/`ffprobe` 8.1.2.

| Action | Command |
| --- | --- |
| Interview: next questions | `python -m minimax_movies interview next movies/<slug>/brief.yaml` |
| Interview: record an answer | `python -m minimax_movies interview answer movies/<slug>/brief.yaml <slot-id> <value>` |
| Ingest source files/links | `python -m minimax_movies sources ingest movies/<slug>` |
| Propose anchors from a character image | `python -m minimax_movies sources anchors movies/<slug> <character>` |
| Brief gate | `python -m minimax_movies brief check movies/<slug>/brief.yaml` |
| Plan | `python -m minimax_movies plan movies/<slug> [--continuity previous-frame]` |
| Worker doctor (live) | `python -m minimax_movies doctor --live` |
| Character reference lock check | `python -m minimax_movies references movies/<slug>` |
| Storyboard stills | `python -m minimax_movies storyboard movies/<slug>` (`--continuity-lock` for package preflight + sequence QA) |
| Shoot (render clips) | `python -m minimax_movies shoot movies/<slug>` |
| Music / dialogue | `python -m minimax_movies music movies/<slug>` |
| Assemble cut | `python -m minimax_movies assemble movies/<slug>` |
| Status | `python -m minimax_movies status movies/<slug>` |
| Reference-vs-output QA | `python -m minimax_movies reference-qa movies/<slug>` |
| Motion-contract QA | `python -m minimax_movies motion-qa movies/<slug>` |
| Emotional-progression QA | `python -m minimax_movies emotion-qa movies/<slug>` |
| Voice performance/pronunciation QA | `python -m minimax_movies voice-qa movies/<slug>` |
| Benchmark suite | `python -m minimax_movies bench specs/benchmarks/h3-mini [--no-rubric]` |
| Storyboard viewer | `python -m minimax_movies viewer movies/<slug>` |
| MCP stdio server | `python -m minimax_movies mcp` (tools: movie_status, brief_check, plan_preview, benchmark_evaluate) |
| Tests | `python -m pytest` |
| Spec YAML gate | `bash scripts/validate-specs-yaml.sh` |
| Status consistency gate | `bash scripts/golden-g12-status-consistency.sh` |
| Compliance dry run | `bash scripts/audit-compliance.sh specs/verifications/features --dry-run` |
| Capsule consistency | `bash scripts/lib/plan-consistency-check.sh specs/epics/<capsule>` |
| Refresh bigpowers scripts | `bash sync-scripts.sh` |

The CLI verbs above are the 0.1.0 plan. The implemented subset is whatever stories marked `done`
in `specs/execution-status.yaml` claim; anything else fails with an explicit "not implemented in
this release" message.

## Architecture

`minimax_movies/` holds pure, testable stages chained by a thin CLI: `interview` (question
bank → validated brief) → `plan` (brief → deterministic shot plan) → `comfy` (HTTP client +
capability probe for the workers) → `storyboard` (keyframe stills) → `shoot` (MiniMax H3 graph,
submit/poll/download, clip probe) → `qa` (contact sheet + vision verdict, retry policy) → `audio`
(MiniMax Music 3 / dialogue) → `assemble` (ffmpeg concat + mux + ffprobe gate). Each stage reads
the movie workspace and writes files plus a manifest; no stage reaches into another stage's
internals. Movie workspaces live at `movies/<slug>/` and are gitignored.

See `specs/tech-architecture/COMPONENTS_LATEST.md` for module boundaries.

## Conventions

- Python only: no third-party HTTP client, no NumPy/PIL/torch. Stdlib + PyYAML for src; pytest for
  tests. `ffmpeg`/`ffprobe` are invoked as subprocesses with argument lists, never shell strings.
- Every behaviour change starts with a failing test (red → green → refactor), F.I.R.S.T.
- Worker calls are injectable/fake-testable: unit tests never hit the network; `-m live` tests
  prove the real workers.
- Paths inside `specs/release-plan.yaml` and `epic.yaml` are relative to `specs/`
  (`epics/e01-movie-interview/epic.yaml`). Story IDs are `eNNsYY`.
- `specs/execution-status.yaml` is the sole source of truth for story status; capsule status is
  derived and `golden-g12` must agree.
- Every task's `verify:` is runnable from the repo root exactly as written and fails closed.
- Generated media NEVER lands outside `movies/<slug>/` or `.cache/`; nothing new at the `Y:` root.
- No secrets in the repo. Credentials (if ever needed) come from the environment, never a file.

## Never

- Never start a render or write prompts before the interview is confirmed by the user.
- Never call paid cloud video nodes (`ComfyCloud*`, `MinimaxHailuo*`, fal) — local mac-studio h3-metal or local cruisah ComfyUI H3 only.
- Never require jix-omen for a release gate or a smoke test.
- Never send more than 4 images to a vision backend, and never read a reasoning lane's
  `reasoning_content` as the verdict — only the parsed `content` JSON.
- Never hide a failed worker call, a missing node, or a missing model file behind a default.
- Never run heavy builds/renders from the `Y:` share itself — orchestration and ffmpeg run locally,
  ComfyUI renders happen on the workers; temp work goes in `.cache/` or `Y:\tmp\<purpose>\`.
- Never edit `scripts/` by hand (refresh with `bash sync-scripts.sh`).

## Agent Rules

- **Workflow Mandate:** use bigpowers skills (`plan-work`, `develop-tdd`, `verify-work`,
  `build-epic`, `release-branch`) for structured work. `specs/release-plan.yaml` is WSJF-ordered.
- **Interview first:** any movie idea → `docs/INTERVIEW_PLAYBOOK.md` before anything else.
- **Always green:** run the gates and `python -m pytest` before claiming done; show evidence.
- Read `specs/` and `CONVENTIONS.md` before writing code. Minimum code that solves the problem.
- All planning output goes in `specs/`. Movie artifacts go in `movies/<slug>/`.
