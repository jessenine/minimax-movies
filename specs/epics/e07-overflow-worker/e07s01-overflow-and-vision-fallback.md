# e07s01 — Overflow routing and vision backend fallback

Epic: e07 (jix-omen overflow worker and vision fallback)
Risk: P2

## Story

As the pipeline, when the primary worker's queue is deep and jix-omen is reachable, I want keyframe
stills to overflow to jix-omen, and when both local vision lanes are unavailable I want the vision
judge to fall back to jix-omen — so a job finishes without changing prompts, seeds or artifacts.

## Acceptance criteria

1. `config/workers.yaml` `vision_qa.backends` lists the judge chain in order:
   - `local-deepseek-1214`: `http://192.168.1.200:8000/v1`, model
     `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2`, at most 4 images per request, reasoning lane
     (use `max_tokens` >= 1500 and read `content`).
   - `local-qwen4`: `http://192.168.1.251:8888/v1`, model `Qwen4-35B-A3B`, at most 4 images per
     request.
   - `jix-omen-ollama`: `http://192.168.1.215:11434`, model `qwen2.5vl:7b`.
   Each entry carries url, model, `max_images_per_request`, timeout and kind.
2. `doctor` probes all three vision backends and jix-omen's ComfyUI; an unreachable jix-omen or
   vision backend is reported as a warning and the chain continues to the next backend. No backend
   is a required release gate.
3. Overflow router (pure function `route(job_kind, primary_queue_depth, jix_omen_reachable)`):
   keyframe still jobs go to jix-omen only when jix-omen is reachable and the cruisah queue depth
   exceeds `worker_policy.overflow_queue_depth` (2); MiniMax H3 video jobs, music jobs and QA jobs
   always stay on their assigned backend. The chosen worker is recorded in the manifest.
4. Sending the same still job description to either worker produces identical prompt and seed in
   the manifest; only worker and prompt id differ. A jix-omen submit failure falls back to cruisah
   and records the fallback.
5. The vision judge walks the chain: each attempt sends at most 4 images and a generous
   `max_tokens`; the first parseable verdict wins and the backend name is recorded; a non-parseable
   reply or an error moves to the next backend; all failing raises `QaUnavailable` listing the
   backends attempted.

## Notes

jix-omen is a Windows desktop that sleeps overnight (~00:30-06:30); its ComfyUI port may need to be
started, and SSH from Skadoosh was not available on 2026-12-16. All interaction with jix-omen is
HTTP. The local vision lanes (DeepSeek 1214 and Qwen4) are the primary judges; jix-omen is the
fallback.

## Verification Script

1. Run `python -m pytest tests/worker/test_vision_backends.py`: the config carries all three
   backends with urls/models/image caps; probes report jix-omen unreachable as a warning.
2. Run `python -m pytest tests/worker/test_router.py`: overflow happens only for stills when the
   queue is deeper than the threshold and jix-omen is reachable; H3 shots stay on cruisah.
3. Run `python -m pytest tests/qa/test_vision_backend.py`: the judge falls through to the next
   backend on error or an unparseable reply and raises QaUnavailable when all fail.
4. Run `python -m pytest -m live tests/live/test_vision_chain.py`: the live chain returns a verdict
   from DeepSeek 1214 or Qwen4 (or jix-omen if both are down).
