# e13s02 — Shoot runner native backend integration with conditioning and QA

Epic: e13 (Native mac-studio h3-metal shoot backend)
Risk: P1

## Story

As the director, I want `shoot` to render H3 clips on mac-studio's native FastH3 runner while
keeping the existing movie contract (stills/continuity conditioning, clip gate, QA retries,
resume/force/only, digest and provenance), so a movie workspace produced on mac-studio is
indistinguishable downstream from a cruisah-rendered one.

## Acceptance criteria

1. `run_shots(..., client=None, ...)` with `config.shot_worker.kind == "h3-metal"` uses the native
   backend. It requires the storyboard still or continuity frame, passes it as the first frame,
   passes the shot prompt/grid frame count/seed/geometry to the native client, writes
   `shots/<id>/clip.mp4` and `shot.json` with `worker: mac-studio`, digest, clip probe metadata,
   and `conditioning` provenance when a continuity frame is used.
2. Native path preserves resume skip, `--force`, `--only`, bounded worker retries, clip probe and
   trim behavior, QA contact-sheet/verdict retries, and missing-dependency / missing-still
   fail-closed errors before any worker call.
3. Passing an explicit ComfyUI `client` keeps the legacy ComfyUI backend behavior, so existing
   offline tests and explicit ComfyUI debugging remain intact. Reference-to-video on the native
   backend fails closed with a `ShootError` naming the unsupported Ref2VA engine.
4. The `shoot` CLI selects the native backend by default when `worker_policy.shot_worker` is
   `kind: h3-metal` (constructing no ComfyUI client); `--url` explicitly falls back to the
   ComfyUI worker for debugging. Offline tests inject a fake native client; no network calls.

## Notes

`--use-int8-row-fc2` and FastH3 4-step flags come from the worker config. Plan shots with
dimensions not divisible by 32 fail closed (unless the plan/shot supplies valid geometry); the
existing tiny-robot-mars example uses 1280x704.

## Verification Script

1. Run `python -m pytest tests/shoot/test_native_backend.py`: native run writes clip/shot.json
   with worker/conditioning provenance, passes prompt/frames/seed/still, continuity dependency
   flows through native first frame, missing still fails before render, retries and QA retry path,
   R2V native rejection, legacy ComfyUI client behavior, and CLI backend selection.
