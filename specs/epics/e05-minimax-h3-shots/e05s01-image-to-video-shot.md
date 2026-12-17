# e05s01 — MiniMax H3 image-to-video shot render

Epic: e05 (MiniMax H3 shot render and QA)
Risk: P0

## Story

As the director, I want each approved storyboard still animated into a shot clip by MiniMax H3 on
cruisah, so that the plan becomes footage and every clip can be trusted to match its instruction.

## Acceptance criteria

1. `minimax_movies/shoot/h3_graph.py` builds a MiniMax H3 image-to-video workflow graph from a
   shot, the capability snapshot (loader node names and model file names) and the storyboard still:
   `MiniMaxH3ImageToVideo` (clip, vae, prompt, width, height, length), `MiniMaxH3ContextWindows`
   applied to the model for sequences beyond one window, the still as conditioning, a sampler with
   the shot seed, decode, and a video output node. `length = duration_seconds x fps`. When
   `render.engine` is `minimax-h3-reference-to-video`, the graph uses
   `MiniMaxH3ReferenceToVideo` and feeds the ingested character reference images from
   `sources/manifest.json` as references.
2. `python -m minimax_movies shoot <movie-dir>` submits shots sequentially to the primary worker,
   polls queue/history with backoff, downloads the video output to `shots/<shot-id>/clip.mp4` and
   writes `shots/<shot-id>/shot.json` with prompt id, worker, seed, attempts, duration, file digest
   and status.
3. Resume: a shot whose `shot.json` says done and whose file digest matches is skipped unless
   `--force`; `--only sNN` renders one shot.
4. A worker or transport error is retried once with the same seed and recorded in `attempts`; a
   final failure leaves `status: failed` and exits non-zero naming the shot.
5. The clip probe (ffprobe) asserts a video stream, resolution equal to the plan, duration within
   one frame of the plan and fps within 0.01; mismatch raises `ClipProbeError` naming the shot, the
   expected value and the actual value.
6. A shot longer than `render.max_shot_seconds` is rejected by the graph builder with an actionable
   message (planned splits happen upstream in e02, not silently at render time).

## Notes

Graph node names are read from the live `object_info` snapshot written by `doctor` (e03s02); the
MiniMax H3 node family on cruisah was verified on 2026-12-16. Width and height must be multiples
of 32 (H3 node `step: 32`); the graph builder rejects off-grid dimensions with an actionable
`ShootError`. MiniMax H3 also takes `length` on a 17k+5 frame grid (5, 22, ..., 124, 141, 158,
175, 192, ...): `build_h3_graph` snaps `duration_seconds x fps` up to the next grid length (a 7 s
shot at 24 fps is 168 frames -> 175), and after download the shoot runner trims the clip back to
the planned frame count (`minimax_movies/shoot/trim.py`, ffmpeg) when the clip probe reports the
H3 grid duration, so the clip probe gate and the final cut keep the planned duration exactly.
Graph building is pure and covered by a golden-graph test; submission, polling and download use
the fake ComfyUI server.

## Verification Script

1. Run `python -m pytest tests/shoot/test_h3_graph.py`: the golden graph has the H3 image-to-video
   node, context windows, the still conditioning, the shot seed and length = duration x fps.
2. Run `python -m pytest tests/shoot/test_shoot_run.py`: submit/poll/download/resume against the
   fake server, including the single retry and failure status.
3. Run `python -m pytest tests/shoot/test_clip_probe.py`: a clip that is short or the wrong size
   fails with ClipProbeError naming the shot.
4. Run `python -m pytest -m live tests/live/test_h3_shot.py`: one real shot renders on cruisah and
   passes the probe.
