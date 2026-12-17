# e02s01 — Deterministic shot plan and storyboard script

Epic: e02 (Brief-to-shot plan compiler)
Risk: P1

## Story

As the director, I want the confirmed brief compiled into a deterministic shot plan and a readable
storyboard script, so that I can review every shot as a standalone render instruction before any
pixels are made.

## Acceptance criteria

1. `python -m minimax_movies plan <movie-dir>` reads `<movie-dir>/brief.yaml`, refuses an
   unconfirmed brief or one that fails the brief gate, and writes `plan.yaml` plus `plan.md`.
2. `plan.yaml` records `schema_version`, `brief_digest` (sha256 of the canonical brief), the format
   block, `engine`, `shots[]` and `total_duration_seconds`.
3. Every shot carries: id (`s01`...), order, scene, duration_seconds, prompt, motion, camera,
   references (character names that exist in the brief), audio (dialogue lines and sfx for that
   shot), music_cue, engine, width, height, fps and seed.
4. Durations add up to `format.target_runtime_seconds` within one second, every shot is at most
   `render.max_shot_seconds`, and the shot count is at most `deliverable.max_shots` when set.
5. Compiling the same brief twice yields byte-identical `plan.yaml` (stable ordering; shot seed =
   `render.seed + (order - 1)`).
6. A prompt includes `look.style`, `look.setting`, the shot action from the beats and the
   appearance anchors of every referenced character. An empty prompt or an unknown character
   raises `PlanError` naming the shot.
7. `plan.md` is a human-readable storyboard script: header (title, runtime, format, engine) and
   one block per shot with order, duration, prompt, motion, camera, references and dialogue.

## Notes

Compilation is pure logic: beats are split into shot actions in beat order, and the duration
budget is distributed deterministically (remainder to earlier shots). No LLM call is made during
planning; prompts are assembled from brief fields so the plan is reproducible.

MiniMax H3 takes `width`/`height` on a 32 px grid (node input `step: 32`, e.g. 720 is invalid and
the sampler job fails). The compiler snaps the brief's requested resolution **down** to that grid
for H3 engines, records `format.resolution` as the effective value and
`format.requested_resolution` as the brief's value (e.g. 1280x720 -> 1280x704), and `plan.md`
notes the snap. `build_h3_graph` rejects off-grid shot dimensions with a `ShootError` naming the
snapped size so a hand-edited plan fails closed.

## Verification Script

1. Run `python -m minimax_movies plan examples/briefs/tiny-robot.yaml --out-dir .cache/example-plan`
   (or call the compiler through the CLI on a movie folder containing the same brief).
2. Open `.cache/example-plan/plan.yaml`: four or fewer shots, durations summing to 30 s, each shot
   has prompt, motion, engine, width, height, fps and seed.
3. Open `plan.md`: readable storyboard script with one block per shot.
4. Run the command a second time: plan.yaml is byte-identical.
5. Edit the brief to reference a character not defined in `characters` and re-run: the command
   fails with a PlanError naming the shot.
