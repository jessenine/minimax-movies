# tech-stack.md — minimax-movies

Facts in this document were measured on 2026-12-16 from Skadoosh (this box) against the live
workers unless marked as planned.

## Runtime (local box: Skadoosh)

| Tool | Version | Used for |
| --- | --- | --- |
| Python | 3.14.6 (`python`, `python3`) | the `minimax_movies` package, tests, validators |
| PyYAML | installed | briefs, plans, workers config, spec validators |
| pytest | 9.1.1 | unit tests; live tests behind `-m live` |
| ffmpeg / ffprobe | 8.1.2 (winget full build) | frame sampling, concat, audio mux, clip/final probes |
| git / bash (Git Bash) | — | repo, bigpowers gates |

No npm/Node build, no virtualenv required for the bigpowers gates. A project `.venv` is optional
and would be picked up automatically by `scripts/lib/python-env.sh`.

## Package shape

```
src/minimax_movies/
  __init__.py
  cli.py                  # python -m minimax_movies <verb>
  interview/  brief.py question_bank.py session.py
  plan/       compiler.py
  comfy/      workers.py client.py capability.py router.py
  storyboard/ stills.py
  shoot/      h3_graph.py runner.py clip_probe.py
  qa/         vision.py retry.py
  audio/      music.py dialogue.py
  assemble/   cut.py title_card.py
tests/ ...                # mirrors src/
tests/live/               # -m live worker proofs (cruisah; optionally jix-omen)
```

Dependency rules:

- `interview/`, `plan/`, `shoot/h3_graph.py`, `qa/retry.py`, `comfy/router.py` are pure logic: no
  network, no subprocess, deterministic — unit-testable without a worker.
- `comfy/client.py` owns all HTTP; it takes a transport callable so tests inject a fake.
- `assemble/` and `clip_probe.py` shell out to ffmpeg/ffprobe with argument lists.
- Nothing else imports `urllib`.

## Worker: cruisah (primary, live-probed 2026-12-16)

- Endpoint `http://cruisah.localdomain:8188` (LAN `192.168.1.189`), HTTP 200.
- ComfyUI **v0.49.0**; frontend package 1.61.21; workflow templates 0.11.139; **1322 nodes**
  registered; queue empty when probed.
- GPU `cuda:0 NVIDIA GeForce RTX 3060`, VRAM total **12,487,294,976 bytes (~12 GB)**, free
  ~11.8 GB idle. `system_stats` reports ~32 GB system RAM.
- MiniMax nodes present (verified by `/object_info`):
  - local engine: `MiniMaxH3ImageToVideo` (inputs: clip, vae, prompt, width, height, length),
    `MiniMaxH3ReferenceToVideo` (clip, prompt, width, height, length, ref_image_size),
    `MiniMaxH3ContextWindows` (model, context_length, context_overlap, fuse_method, freenoise,
    split_conds_to_windows), `MiniMaxH3ImageConditioning`, `MiniMaxH3AddGuide` (positive, latent,
    frame_idx), `MiniMaxH3SigmaShift` (model, shift_video, shift_audio),
    `MiniMaxH3FunControlNetApply`, `EmptyMiniMaxH3LatentAV` (width, height, length),
    `MinimaxH3ImageNode`, `ModelMergeMiniMaxH3`
  - audio: `MiniMaxMusic3TextEncode` (clip, caption, lyrics, seed, max_duration, cfg_scale, top_k),
    `EmptyMiniMaxMusic3LatentAudio`
  - cloud/paid (not used): `ComfyCloudMiniMaxH3*`, `MinimaxHailuo*`, `MinimaxImageToVideoNode`,
    `MinimaxTextToVideoNode`
- HTTP API surface the client uses (standard ComfyUI): `GET /system_stats`, `GET /object_info`,
  `POST /upload/image`, `POST /prompt`, `GET /queue`, `GET /history/{prompt_id}`,
  `GET /view?filename=...`, `POST /interrupt`.

## Worker: jix-omen (overflow stills, last-resort vision judge, live-probed 2026-12-16)

- `192.168.1.215`. Ollama at `http://192.168.1.215:11434` reachable; `qwen2.5vl:7b` present
  (8.3B, Q4_K_M, 128k context) via `/api/tags` and `/v1/models`.
- ComfyUI `:8188` did **not** answer on 2026-12-16 — it must be started on the box before use;
  `doctor --live` reports that as a warning, not a failure. Overflow routing therefore applies
  only when the probe succeeds.
- Box sleeps overnight (~00:30–06:30, scheduled tasks `JixWakeMorning` / `JixSleepNight`); wake
  procedure in the `jix-wol` skill. SSH from this box was not usable on 2026-12-16 (publickey
  denied) — all interactions with jix-omen are HTTP.

## Vision judge lanes (local, live-probed 2026-12-16)

Per-shot QA judges contact sheets through the chain in `config/workers.yaml`
(`vision_qa.backends`) — see ADR-0007:

| Order | Backend | Endpoint | Model id | Measured facts |
| --- | --- | --- | --- | --- |
| 1 | local DeepSeek 1214 | `http://192.168.1.200:8000/v1` | `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2` | vLLM lane, `max_model_len` 1048576, live. Reasoning model: `max_tokens` >= 1500 or `content` can be empty; `--limit-mm-per-prompt image:4` rejects >4 images with HTTP 400. The old 1017 lane on `:8888` was refused on 2026-12-16 — do not use. |
| 2 | local Qwen4 | `http://192.168.1.251:8888/v1` | `Qwen4-35B-A3B` | `/v1/models` reports `vision: true`, 524k context, `max_images_per_request: 4`, live. |
| 3 | jix-omen Ollama | `http://192.168.1.215:11434` | `qwen2.5vl:7b` | Ollama keeps ~6.7 GB resident with keep_alive; box sleeps overnight. |

Rules for every backend: at most 4 images per request (tile frames into ONE contact-sheet image),
`max_tokens` >= 1500 for reasoning lanes, read `content` only (never `reasoning_content`), parse a
strict JSON verdict `{verdict: pass|fail, reason}`. A failed or unparseable backend moves to the
next one; all down raises `QaUnavailable`, never a pass.

Note on reasoning lanes: the DeepSeek lane name in the question-bank-era notes was
"DeepSeek-V4.1-Flash-1017"; the live 1214 lane replaced it and serves from port `:8000` today.
The endpoint/model come from config, so a port move is a one-line edit.

## MiniMax H3 engine notes (from the installed node schemas)

- Video is constructed directly in latent space: `EmptyMiniMaxH3LatentAV` (or
  `MiniMaxH3ImageToVideo`'s conditioning) takes width/height/length; `length` is frames
  (`duration_seconds × fps`), bounded by `render.max_shot_seconds` because of 12 GB VRAM.
- Long sequences go through `MiniMaxH3ContextWindows` on the model (context_length, overlap,
  fuse_method, freenoise, split_conds_to_windows); no shot is rendered as one unbounded sequence.
- `MiniMaxH3AddGuide` pins a frame (frame_idx) into the conditioning — the hook for holding the
  storyboard still or an end frame.
- `MiniMaxH3SigmaShift` separates shift_video / shift_audio — relevant when the latent AV output
  carries native audio.
- Audio is generated separately as a music bed via MiniMax Music 3
  (`MiniMaxMusic3TextEncode` → sampler → audio decode), stored as `audio/music.wav`.

## Config and secrets

- `config/workers.yaml` is the only place worker URLs, roles, required nodes and thresholds live.
- No secrets are stored in this repo. If a worker ever needs credentials they come from the
  environment at runtime; `.env` is gitignored.

## Gates

```bash
bash scripts/validate-specs-yaml.sh
bash scripts/golden-g12-status-consistency.sh
bash scripts/audit-compliance.sh specs/verifications/features --dry-run
python -m pytest
```
