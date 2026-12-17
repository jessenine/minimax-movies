# e04s01 — Storyboard stills from the plan

Epic: e04 (Keyframe storyboard stills)
Risk: P1

## Story

As the director, I want a storyboard still for every shot before any motion is rendered, so that I
can approve composition and character look before spending render time on MiniMax H3.

## Acceptance criteria

1. `python -m minimax_movies storyboard <movie-dir>` reads `plan.yaml` (and probes capabilities if
   no `capabilities.json` exists) and builds a still prompt per shot from `look.style`,
   `look.setting`, `look.lighting`, `look.palette`, the shot action and the appearance anchors of
   every character referenced by that shot, plus a negative prompt. Ingested reference images from
   `sources/manifest.json` (style references and character references) are added as image
   conditioning when the probed worker nodes accept image references; when they do not, the still
   is prompt-only and the manifest records `references_conditioning: prompt-only`.
2. The still generator submits an image workflow graph to cruisah with the image model chosen from
   the capability snapshot (node and model names come from `/object_info`, never from memory),
   seed = the shot seed and the plan's width/height.
3. Each still is written to `storyboard/<shot-id>.png`; `storyboard/manifest.json` records prompt
   id, worker, seed, file digest and status. An existing non-empty still whose digest matches the
   manifest is skipped unless `--force`.
4. A contact sheet `storyboard/contact-sheet.png` with the stills in shot order (labelled by shot
   id) is produced for review.
5. A zero-byte file, missing output or worker error fails the run naming the shot.
6. Prompts and seeds do not depend on which worker rendered the still; overflow to jix-omen (e07)
   reuses the same job description.

## Notes

The still prompt builder is pure and unit-tested without a worker. Image rendering goes through the
worker client (e03) like every other stage, so the fake-server tests cover the round trip. Source
references always come from `sources/manifest.json` local paths (e01s03), never from a remote URL.

## Verification Script

1. Run `python -m minimax_movies storyboard movies/<slug>` on a movie with a plan: one PNG per
   shot appears under `storyboard/` and `contact-sheet.png` shows them in order.
2. Open `storyboard/manifest.json`: each shot has prompt id, worker, seed, file and digest.
3. Run the command again: nothing is re-rendered.
4. Delete one PNG and run with `--force`: only the requested work is redone.
5. Point the worker at an endpoint that fails: the run exits non-zero naming the shot.
