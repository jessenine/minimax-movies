# Runbook — minimax-movies

## What runs where

| Thing | Where | How |
| --- | --- | --- |
| CLI + tests + ffmpeg assembly | Skadoosh (this box) | `python -m minimax_movies ...`, `python -m pytest` |
| ComfyUI renders (stills, MiniMax H3, Music 3) | cruisah `http://cruisah.localdomain:8188` | HTTP API, systemd unit `comfyui.service` (survives reboot) |
| MiniMax H3 video shots (native FastH3) | mac-studio `jix@192.168.1.134` | `worker_policy.shot_worker: mac-studio` (`kind: h3-metal`), ssh/scp to `~/src/h3-metal/h3` |
| Vision QA | local DeepSeek 1214 `http://192.168.1.200:8000/v1`, local Qwen4 `http://192.168.1.251:8888/v1`, jix-omen Ollama `:11434` | HTTP OpenAI-compatible |
| Overflow stills | jix-omen ComfyUI `:8188` when started | HTTP API; optional |

## Mac Studio native H3 runner (verified 2026-12-18)

mac-studio is an Apple M5 Max with 48 GiB unified memory (macOS 27.3, user `jix`,
LAN `192.168.1.134`). It is Wi-Fi connected and sleeps; wake it with the UniFi classic
`cmd/devmgr` wake API before SSH, and keep it awake during long work with `caffeinate -dimsu`.

- Runner: `zuiho-kai/h3-metal` built at `~/src/h3-metal/h3` (Command Line Tools 27.3 + SDK).
- Model snapshot: `~/models/MiniMax-H3` — 82 files / 147.9 GB (FL2VA + FastH3-4step).
  FastH3 transformer lives at `FastH3-4step/transformer`; `FL2VA/transformer` is a symlink to it
  (the 66 GB base FL2VA transformer was not downloaded). Ref2VA is not installed.
- Media tools: static ffmpeg/ffprobe 6.0 in `~/bin`.

Smoke commands (run with `PATH=$HOME/bin:$PATH` from `~/src/h3-metal`):

```sh
./h3 -d ./MiniMax-H3 --info
H3_VAE_BF16=1 ./h3 --profile -d ./MiniMax-H3 --fasth3 --use-int8-row-fc2 \
  -p "a red fox leaps off a mossy log at dawn" \
  --width 768 --height 448 --frames 49 --seed 0 -o outputs/fasth3-smoke.mp4
```

Measured 2026-12-18: `--info` reports M5 Max and FL2VA DiT 14 files / 65.285 GiB. The 4-step
FastH3 smoke exited 0 and ffprobe confirmed H.264 768x448, 56 frames (49 requested, rounded to
5+17n), AAC 32 kHz stereo, 2.333 s. Phases: text encoder 7.56 s, DiT load 17.98 s, denoise
12.53 s, audio VAE 1.93 s, video VAE 6.63 s.

First-frame I2V smoke (`--first-frame`, 1280x704, 192 frames, seed 0) also exited 0: ffprobe
confirmed H.264 1280x704, 192 frames, AAC stereo, 8.000 s; peak DiT memory 28.5 GiB, denoise
402.8 s, video decode 54.8 s.

`worker_policy.shot_worker: mac-studio` now routes `minimax_movies shoot` through
`H3MetalClient` (ssh/scp, first-frame upload, remote `h3-metal` FastH3 command, clip download and
remote job cleanup). `worker_policy.primary: cruisah` remains the ComfyUI worker for storyboard
stills, Music 3 and explicit `shoot --url` debugging. `shoot --url` forces the legacy ComfyUI
path; Ref2VA/reference-to-video fails closed until Ref2VA weights are installed on mac-studio.

## Dialogue TTS and ASR verification

`config/workers.yaml` enables local macOS `say` TTS on mac-studio (`voice: Samantha`, `rate: 170`)
and final-MP4 Vosk ASR. `python -m minimax_movies music <movie>` synthesizes each mapped shot's
dialogue stem (`shots/<id>/dialogue.wav`) over ssh/scp; `assemble` mutes generated native clip
audio by default and mixes music + dialogue stems, verifying the final cut with Vosk.

For reference-voice movies, add a per-movie profile under `tts.profiles` keyed by the brief's
`movie.slug`:

```yaml
tts:
  enabled: true
  provider: macos-say
  profiles:
    <movie-slug>:
      provider: chatterbox-rs
      executable: "/path/to/voice-clone-exe"
      reference_wav: "movies/<movie-slug>/voice/reference.wav"
      timeout_seconds: 240
```

`load_tts_config(config, profile=<slug>)` selects the override; unmatched movies keep the base
provider. `chatterbox-rs` invokes the executable as `exe --reference <wav> --text <line>
--output <unique .clone-job.wav>`, validates the WAV with stdlib `wave`, stores it atomically and
records `voice_mode: voice-clone`, `voice_provider: chatterbox-rs`, `voice_name: reference-clone`
and `voice_reference` in shot.json/manifest. A missing reference WAV, non-zero exit, timeout or
invalid output raises `AudioError` and leaves no temp file. The `lady-elaine-spinning-museum`
profile points at the user-built `C:/Users/shade/Downloads/LadyElaineRust/target/release/lady-elaine.exe`
and `movies/lady-elaine-spinning-museum/voice/reference.wav`.

The ASR helper dependencies and model live in gitignored `.cache/`:

```bash
# Python deps (vosk, srt, requests, ...) into a directory prepended to PYTHONPATH
python -m pip install --target .cache/vosk_test vosk
# Model: vosk-model-small-en-us-0.15 unpacked under .cache/asr/
#   https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
python -m minimax_movies assemble movies/<slug>              # verifies dialogue timing via ASR
python -m minimax_movies assemble movies/<slug> --native-audio  # explicit native clip audio opt-in
```

If the model or deps are missing, assembly fails closed with an `AudioError`; fix the cache or
disable the `asr` section (`enabled: false`) only when ASR is not wanted.

ASR verification biases Vosk with the expected dialogue lines via `MINIMAX_ASR_GRAMMAR` (normalized
lowercase word phrases), records the grammar in manifest `asr`, and filters `[unk]`. Without this
bias the small English model can mishear a clean line such as "seed" as "see" under music.
If an expected proper name is absent from the small model's vocabulary (e.g. `fairchilde` vs
`fairchild`), the helper resolves a trailing-e lexicon variant via `vosk_model_find_word` before
building the grammar, and the verifier compares trailing-e-normalized tokens (length >= 5)
without relaxing word order or timing checks.

## Reference-driven puppetry QA and finishing (e21)

Add machine-readable per-shot `story.motion_contracts` (character_type, motion_constraints,
ending motion_stop_seconds/hold_seconds, regions), `story.emotional_curve`, and
`render.finishing` presets to `brief.yaml`; compile the plan so constraints enter the H3/storyboard
prompts. Render the clip, then run the QA stages before assembly:

```bash
python -m minimax_movies reference-qa movies/<slug>   # original refs/footage vs generated frames
python -m minimax_movies motion-qa movies/<slug>      # physical puppet constraints (fail closed)
python -m minimax_movies emotion-qa movies/<slug>     # blind windows vs target curve
python -m minimax_movies voice-qa movies/<slug>       # rate/pitch/reference/pronunciation review
```

Reports live at `shots/<id>/reference_qa.json`, `motion_qa.json`, `emotion_qa.json` and
`audio/voice_qa.json`. `render.qa_gates: [reference, motion, emotion, voice]` makes assembly refuse
to cut unless every configured report is present and passed. `render.finishing` applies
deterministic post-production detail reduction, grade, chroma softness/offset, noise, vignette,
camera push-in and freeze/hold while preserving exact 16:9 delivery; the Lady Elaine film uses
preset `vintage-1970s-broadcast-tv` with 640x360 detail, 1.0->1.18 push over 6.5 s and a 6.5 s
freeze holding 1.5 s.

## Character reference locking and sequence QA

Before locked generation, `brief.yaml` characters may declare `proportions`,
`forbidden_anatomy` and `required_views` (default `front`, `side`). Ingest character reference
images with view tokens in their filenames (`pip-front.png`, `pip-side.png`, `pip-back.png`,
`pip-three-quarter.png`) so the sources manifest records `role: character_ref`, `character: Pip`
and sha256 digests. Then:

```bash
python -m minimax_movies references movies/<slug>
# exits 1 printing gaps until the package is ready; writes references/packages.json
python -m minimax_movies storyboard movies/<slug> --continuity-lock
# refuses before probing/rendering unless packages are ready; runs sequence-qa-v1 after
```

Sequence QA compares adjacent stills for character consistency, forbidden anatomy, contract
end-state -> next start-state continuity and setting/palette/lighting continuity. Fail, uncertain,
malformed or unavailable judge responses fail closed; evidence is written to
`storyboard/sequence_report.json` and mirrored in `storyboard/manifest.json` `sequence_qa`.

## Delivery framing

MiniMax H3 renders on a 32 px grid, so a 1280x720 16:9 request renders as 1280x704. The plan keeps
`format.resolution` as the render resolution and adds `format.delivery_resolution` (1280x720);
`assemble` letterboxes clips/cards into the exact delivery frame, records manifest `framing`, and
fails closed if ffprobe reports a frame size different from the delivery frame. Legacy plans without
`delivery_resolution` derive the exact-aspect delivery frame from `format.resolution` and
`format.aspect_ratio`.

## Gates before merging

```bash
bash scripts/validate-specs-yaml.sh
bash scripts/golden-g12-status-consistency.sh
bash scripts/audit-compliance.sh specs/verifications/features --dry-run
python -m pytest
```

A failing golden-g12 means `specs/execution-status.yaml` and an epic capsule disagree on a story
status — fix the source of truth, then the capsule.

## Daily checks

```bash
python -m minimax_movies doctor --live                      # cruisah + jix-omen + vision backends
python -m minimax_movies doctor --live --write .cache/capabilities.json
curl -s http://cruisah.localdomain:8188/queue                # queue_running / queue_pending
```

## Recovery

| Symptom | Action |
| --- | --- |
| `bigpowers init` fails with EPERM | `bash sync-scripts.sh` |
| cruisah ComfyUI unreachable | On cruisah check `systemctl status comfyui` (systemd unit restarts it); probe `/system_stats` |
| ComfyUI rejects a graph with `node_errors` | The error names node + field; re-run `doctor --live --write` to refresh node/model names |
| H3 shot is slow or VRAM-poor | Lower `render.max_shot_seconds`, reduce resolution, keep `MiniMaxH3ContextWindows` on |
| Vision judge chain all down | `qa_unavailable` is recorded (not a pass); check the three endpoints in `config/workers.yaml`; `--qa-strict` turns it into a failed run |
| jix-omen unreachable | Warning only. Desktop sleeps ~00:30–06:30; wake with the `jix-wol` procedure, start ComfyUI if overflow is wanted |
| A run stops mid-movie | Re-run the same command — manifests skip completed work; `--force` redoes a stage |
| A failed shot | `status <movie>` lists shot state; `shoot <movie> --only sNN` re-renders one shot |
| Assembly refuses | A shot is not done or required audio is missing; finish the shot or pass `--allow-partial` / `--no-music` explicitly |

## Exit codes / contracts

- Non-zero on any named failure (missing node, missing model, unresolved source, clip mismatch,
  QA unavailable under `--qa-strict`, unfinished shot at assembly).
- `movies/<slug>/` is disposable output; `specs/` and `src/` are the source of truth.
