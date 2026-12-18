# e12s02 — Cross-shot continuity: previous-frame dependency clips

Epic: e12 (Consistency and scale — long-form plans and cross-shot continuity)
Risk: P1

## Story

As the director, I want consecutive shots to share a continuous frame so characters and settings
stay consistent across cuts without relying only on prompt anchors: each shot after the first can
start from the last frame of the previous clip.

## Acceptance criteria

1. `compile_plan(..., continuity="previous-frame")` (CLI `plan <movie> --continuity
   previous-frame`) adds `continuity: previous-frame` to the plan and `continue_from: <prev-shot-id>`
   to every shot after the first; the plan is deterministic and `plan.md` prints the continuity
   source. Other values raise `PlanError`; combining previous-frame with
   `minimax-h3-reference-to-video` raises a clear `PlanError`.
2. `plan` CLI refuses to silently ignore a continuity change on an existing plan whose brief digest
   still matches (requires `--force`).
3. `minimax_movies.shoot.continuity.extract_last_frame(clip, out)` runs ffmpeg (`-sseof -1`,
   `-frames:v 1`) and fails closed on missing clip, ffmpeg error or empty output.
4. The shoot runner, for a shot with `continue_from`, verifies the dependency clip exists and is
   non-empty (else `ShootError` naming the dependency, before any upload or worker submit),
   extracts its final frame to `shots/<id>/continuity.png`, uploads that frame as the first-frame
   image instead of `storyboard/<id>.png`, and records `conditioning` provenance
   (`source`, `image`) in `shot.json`.

## Notes

Continuity applies to `minimax-h3-image-to-video` shots; reference-to-video uses character
reference images instead of a first frame. Extracted frames live inside `movies/<slug>/shots/`.

## Verification Script

1. Run `python -m pytest tests/shoot/test_continuity.py`: extraction command and failures,
   compiler chaining/determinism/R2V rejection, CLI plan output, runner uploads continuity frame
   and records provenance, missing dependency fails closed.
