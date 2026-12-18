# e10s01 — Benchmark suite runner and graded contact-sheet rubric

Epic: e10 (Miniature benchmark harness for the movie pipeline)
Risk: P1

## Story

As the director, I want a small benchmark suite that measures the pipeline across several briefs
with objective gates, retry counts and a graded VLM rubric, so quality changes (like the e09
20-step sampler and structured prompts) can be quantified instead of trusted from a single run.

## Acceptance criteria

1. `specs/benchmarks/h3-mini/suite.yaml` defines a suite of 6 short briefs across genres
   (`tiny-robot-mars`, `lantern-turtle-sea`, `clockwork-lighthouse`, `paper-crane-dawn`,
   `moon-cat-bakery`, `glacier-post-office`). Each brief passes the brief gate and compiles twice
   to byte-identical `plan.yaml` (24 planned shots total, 4 per brief).
2. `minimax_movies.bench.rubric.judge_rubric` grades one shot contact sheet on five dimensions
   (`style_adherence`, `action_adherence`, `character_consistency`, `motion_quality`,
   `visual_artifacts`, each integer 0..4) with strict JSON `{"scores": {...}, "reason": "..."}`.
   It uses the configured vision backend chain in order, sends at most 4 images per request, and
   falls back on backend or parse errors while recording every failed attempt (raising
   `QaUnavailable` when all fail).
3. `minimax_movies.bench.runner.evaluate_suite` compiles every brief through the real brief gate and
   plan compiler (determinism check), then evaluates rendered shot artifacts under
   `--movies-root`:
   - probe gate: `probe_clip` verifies resolution, fps and duration against the plan;
   - stream gate: the clip has an audio stream (`has_audio`); `artifact_gate = probe_ok and streams_ok`;
   - retry count: `takes` and `retries = takes - 1` from `shot.json` `qa.attempts`, final QA
     verdict/reason from the last attempt;
   - rubric score per rendered shot with contact sheet; judge failures are recorded per shot
     (`rubric_error`) and never hidden.
   Unrendered shots are reported as `planned` honestly, not scored.
4. `write_report` writes `report.json` and `report.md` with per-brief and per-shot details plus an
   aggregate summary (plan ok count, rendered/planned shots, QA pass rate, retries, gate pass rate,
   mean rubric total and normalized percentage, backend counts).
5. CLI verb `python -m minimax_movies bench <suite> [--movies-root movies] [--out DIR] [--no-rubric]`
   prints the summary and writes the reports (default `.cache/bench/<suite-id>/`); a missing or
   malformed suite fails closed with exit 1.

## Notes

The harness does not render new media. A full 6-brief live render at 20 steps is ~30+ hours on the
RTX 3060, so the shipped suite is evaluated offline for planning gates and on any workspaces that
already have rendered shots. `--no-rubric` makes the evaluation fully offline for tests/CI.

## Verification Script

1. Run `python -m pytest tests/bench`: rubric parse/fallback, suite loading, deterministic plans,
   artifact scoring (takes/retries/gates/rubric), report writing, CLI, real 6-brief suite.
2. Run `python -m pytest tests/live/test_bench_rubric.py`: live rubric call on a real contact sheet.
3. Run `python -m minimax_movies bench specs/benchmarks/h3-mini --out .cache/bench/h3-mini-live`:
   offline plan gates plus live rubric scores for the rendered `tiny-robot-mars` workspace.
