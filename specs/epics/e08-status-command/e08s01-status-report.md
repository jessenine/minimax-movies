# e08s01 — Status command for a movie workspace

Epic: e08 (Movie workspace status report)
Risk: P2

## Story

As the director or a resuming agent, I want `python -m minimax_movies status <movie-dir>` to list
every planned shot and its pipeline state, so I can see what remains before the cut is done
without inspecting manifests by hand.

## Acceptance criteria

1. `minimax_movies/status/report.py` exposes `build_status(movie_dir)` (pure file reading, no
   worker calls) returning `movie`, `shots[]`, `counts` and `final` plus `format_status(report)`.
   Each shot entry carries: shot id, order, duration_seconds, state, still path, clip path,
   worker, qa status/backend and notes.
2. Shot states advance from the workspace artifacts:
   - `planned`: the shot is in `plan.yaml` only;
   - `stilled`: `storyboard/<shot>.png` exists non-empty (or the storyboard manifest records the
     still complete);
   - `rendered`: `shots/<shot>/clip.mp4` exists non-empty and `shot.json` status is `done`,
     `qa_failed` or `qa_unavailable` (a failed render or probe stays documented in notes);
   - `qa_passed`: `shot.json` status is `done` and `qa.status` is `passed` (QA unavailable or
     failed is recorded, never shown as passed);
   - `assembled`: the final `manifest.json` lists the shot and `final/<slug>.mp4` exists; a
     partial assemble marks only the shots it actually included.
3. `python -m minimax_movies status <movie-dir>` prints one line per shot in plan order with its
   state, plus the final cut line when a final manifest exists; `--json` prints the structured
   report instead. The command exits 0 for a workspace with a plan and exits 1 naming the missing
   `plan.yaml` otherwise.
4. The command only reads files: it never probes or submits to a worker and never mutates the
   workspace.

## Notes

The status verb is the one listed in AGENTS.md movie-loop step 11 and the components table; it
reads plan.yaml, storyboard/manifest.json, shots/<id>/shot.json, shots/<id>/clip.mp4 and
final/manifest.json.

## Verification Script

1. Run `python -m pytest tests/status/test_status.py`: planned -> stilled -> rendered ->
   qa_passed -> assembled transitions, qa_failed recorded as rendered with reason, partial final
   marks only included shots, CLI text/json output and missing-plan failure.
2. Run `python -m minimax_movies status movies/tiny-robot-mars` on the example workspace: every
   shot shows its state and the final cut line appears when assembled.
