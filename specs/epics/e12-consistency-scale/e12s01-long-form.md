# e12s01 — Long-form (>30 s) planning, 60 s music bed and benchmark brief

Epic: e12 (Consistency and scale — long-form plans and cross-shot continuity)
Risk: P1

## Story

As the director, I want films longer than 30 s to plan and score reliably so a 60 s, 8-shot short
film is a supported configuration measured by the h3-mini benchmark instead of an untested edge.

## Acceptance criteria

1. `specs/benchmarks/h3-mini/briefs/long-winter-train.yaml` is a valid brief (60 s runtime,
   `deliverable.max_shots: 8`, 60 s music bed, 16:9 1280x720, draft quality) and is listed in the
   h3-mini suite (7 briefs, 32 planned shots total).
2. A 60 s brief passes the brief gate and compiles deterministically to 8 shots with durations
   `[8, 8, 8, 8, 7, 7, 7, 7]` and `total_duration_seconds: 60`; every shot respects
   `render.max_shot_seconds`.
3. The MiniMax Music 3 graph accepts a 60 s bed (`EmptyMiniMaxMusic3LatentAudio.seconds == 60`).
4. The h3-mini benchmark suite plans all 7 briefs deterministically offline (32 planned shots) with
   the long brief reported as 60 s / 8 shots.

## Verification Script

1. `python -m minimax_movies brief check specs/benchmarks/h3-mini/briefs/long-winter-train.yaml`
2. `python -m pytest tests/plan/test_long_form.py tests/audio/test_music.py tests/bench/test_runner.py`
