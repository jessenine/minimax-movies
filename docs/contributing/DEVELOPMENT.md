# Development guide

## Prerequisites

- Python 3.11+ (this box: 3.14.6) with PyYAML and pytest (`pip install -r requirements.txt` if missing)
- ffmpeg / ffprobe (8.1.2 on Skadoosh) on PATH for storyboard contact sheets, clip probes and assembly
- Network access to cruisah's ComfyUI (`http://cruisah.localdomain:8188`) for `-m live` tests and renders
- No Node/npm build. The repo lives at `Y:\minimax-movies` on the SMB share.

## First run

```bash
python -m pytest                       # unit tests (none until e01s01 lands)
bash scripts/validate-specs-yaml.sh
bash scripts/golden-g12-status-consistency.sh
bash scripts/audit-compliance.sh specs/verifications/features --dry-run
```

## Working a story

1. Read the story spec: `specs/epics/<epic>/<story>.md`.
2. Branch before writing code: `git switch -c feat/eNNsYY-<slug>`.
3. Work the task list in `<story>-tasks.yaml` in order. Each task is red → green → refactor; its
   `verify:` command must exit 0 before the task flips to `passing`.
4. Update `specs/execution-status.yaml` **and** the epic capsule together (golden-g12 checks they agree).
5. Commit with Conventional Commits, one logical change per commit.

## Layer rules

- Pure modules (`interview/`, `plan/compiler.py`, `shoot/h3_graph.py`, `qa/retry.py`,
  `comfy/router.py`) never touch the network or subprocesses.
- `comfy/client.py` owns HTTP and takes an injected transport; `assemble/` and clip probing own ffmpeg.
- Stages only exchange files in the movie workspace (`movies/<slug>/`) documented in
  `specs/tech-architecture/COMPONENTS_LATEST.md`.

## Windows/SMB notes

- `bigpowers init` EPERMs on the share — `bash sync-scripts.sh` refreshes the copied `scripts/`.
- Scratch goes to `.cache/` (gitignored) or `Y:\tmp\<purpose>\` and is deleted in the same task.
- Never write files at the `Y:` root; only `Y:\minimax-movies\` belongs to this project.
- `movies/` is gitignored — never commit media, briefs of real movies, or downloaded sources.
