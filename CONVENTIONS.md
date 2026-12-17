# CONVENTIONS.md — minimax-movies

## Language and runtime

- Python 3.11+ (this box: 3.14.6). `src/minimax_movies/` holds the package; entry point is
  `python -m minimax_movies`.
- Dependencies: stdlib (`urllib.request`, `json`, `hashlib`, `subprocess`, `pathlib`, `dataclasses`)
  plus **PyYAML** (already required by the bigpowers spec validators). Tests use **pytest**.
- No third-party HTTP client, imaging, ML, or video libraries. `ffmpeg` and `ffprobe` are local
  executables invoked with argument lists (never `shell=True`).
- No `pnpm`/npm workflow: this is not a Node project.

## Code layout

| Path | Responsibility |
| --- | --- |
| `src/minimax_movies/interview/` | Question bank loader, brief schema + validation, session (next questions, answers, summary) |
| `src/minimax_movies/sources/` | Ingest user-supplied file paths and http(s) links into `sources/` with sha256; unresolved-source gate; anchor proposals from character images |
| `src/minimax_movies/plan/` | Brief → deterministic shot plan; `plan.md` storyboard script |
| `src/minimax_movies/comfy/` | Worker config, HTTP client, capability probe, overflow routing |
| `src/minimax_movies/storyboard/` | Keyframe still prompts, generation, contact sheet |
| `src/minimax_movies/shoot/` | MiniMax H3 workflow graph builder, submit/poll/download, clip probe |
| `src/minimax_movies/qa/` | Vision judge (contact sheet → verdict), retry policy |
| `src/minimax_movies/audio/` | MiniMax Music 3 bed, dialogue track association |
| `src/minimax_movies/assemble/` | ffmpeg concat/normalize, title card, audio mux, ffprobe gate |
| `src/minimax_movies/cli.py` | Argument parsing and stage dispatch only — no logic |
| `tests/` | pytest suites mirroring `src/`; `tests/live/` holds `-m live` worker proofs |

Stage boundaries: a stage reads inputs (brief, plan, config, prior artifacts) and writes its own
artifacts + manifest. No stage imports another stage's private helpers; pure logic (prompt build,
graph builder, policy) is separated from I/O so it is testable without a worker.

## Movie workspace layout (gitignored under `movies/`)

```
movies/<slug>/
  brief.yaml            # the confirmed creative contract
  brief.md              # human-readable echo of the brief
  sources/              # ingested local copies of user-supplied files/links + manifest.json
  plan.yaml             # deterministic shot plan (brief_digest recorded)
  plan.md               # storyboard script for review
  capabilities.json     # worker probe snapshot used by the plan
  storyboard/<shot>.png # keyframe stills + contact-sheet.png
  shots/<shot>/clip.mp4 # rendered clip, dialogue.wav, shot.json
  audio/music.wav       # music bed
  final/<slug>.mp4      # the cut + manifest.json (ffmpeg args, probe result)
```

## Tests

- Red → green → refactor. Every behaviour change ships with a failing test first (F.I.R.S.T).
- Unit tests never touch the network: the worker client takes an injected transport; a local fake
  ComfyUI server covers submit/poll/download. Live proofs are marked `@pytest.mark.live` and only
  run in the `-m live` suite.
- Gates that assert artefacts parse real data (ffprobe JSON, YAML, JSON manifests) — never grep
  for a substring when the structure can be parsed.
- `python -m pytest` must pass before any commit.

## specs/

- `specs/execution-status.yaml` is the **sole source of truth** for story status (both `stories:`
  and `development_status:` maps). A capsule's status is derived; drift fails `golden-g12`.
- Story IDs are `eNNsYY`. Paths in `release-plan.yaml` / `epic.yaml` are relative to `specs/`.
- A task's `verify:` command must run from the repo root exactly as written and must be able to
  exit non-zero (fail closed).
- Do not delete a story from a capsule. Move completed capsules to `specs/epics/archive/`.

## Commits

- Conventional Commits: `type(scope): summary` (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`).
- One logical change per commit. Never commit generated media, `.cache/`, or `movies/`.
- No commit directly on `main` while guard-git is active — branch first, then commit.

## Tooling on this drive

- `scripts/` is a copy of the bigpowers script set, not a symlink (`bigpowers init` EPERMs on SMB).
  Refresh with `bash sync-scripts.sh`.
- Scratch goes in `.cache/` (gitignored) or `Y:\tmp\<purpose>\` and is deleted in the same task.
- Nothing new at the `Y:` root — only `Y:\minimax-movies\` belongs to this project.
- Secrets never enter the repo; env comes from the shell (`Y:\jix-lan\.env` only read at use time).
