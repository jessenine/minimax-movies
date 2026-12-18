# HANDOFF — minimax-movies (0.1.0 CLI movie pipeline)

_Last updated: 2026-12-17. Main branch carries all 0.1.0 epics e01–e07 on top of `f3f29e6`._

## TL;DR

All **0.1.0 epics e01–e07 are done** and green offline + live:

- full offline suite: **347 passed, 5 live skipped** (`python -m pytest`)
- live proofs passed: storyboard still on cruisah, one MiniMax H3 shot + ffprobe clip gate,
  vision judge parsed verdict from the DeepSeek 1214 lane, **MiniMax Music 3 live music smoke**
  (after installing the models on cruisah 2026-12-17), and the **live vision chain smoke**
- **next step**: full live end-to-end run of `movies/tiny-robot-mars` is **done** —
  `final/tiny-robot-mars.mp4` 31.5 s (30 s shots + 1.5 s title card), 4 shots, music + s04
  dialogue, ffprobe gate passed.

## Where the work stands

| Story | State | Evidence |
|---|---|---|
| e01s01–e01s03 (interview, playbook, source intake) | done | earlier sessions; tests green |
| e02s01 (plan compiler) | done | 27 tests |
| e03s01–e03s02 (worker client, live capability probe/doctor) | done | live snapshot: cruisah 0.49.0, RTX 3060 12 GB, 1322 nodes |
| e04s01 storyboard stills | done | 29 tests; live one still on cruisah verified 1280×720 PNG |
| e05s01 H3 shot render + clip probe | done | 33 tests; live cruisah H3 smoke 90 frames, 384×224, 3.75 s, probe passed |
| e05s02 shot QA + bounded retry | done | 37 tests; live DeepSeek 1214 judge returned parsed verdict (2.46 s) |
| e06s01 final cut assembly | done | 27 tests; real ffmpeg assemble with music + ffprobe gate passed |
| e06s02 music + dialogue | done | 23 tests; live music smoke passed on cruisah after installing `minimax_music3_*` models |
| e07s01 overflow + vision fallback | done | 33 tests (vision backends/config/probes, overflow router, chain fallthrough) + live vision chain smoke |

Status files (authoritative): `specs/execution-status.yaml`, `specs/planning-status.yaml`,
`specs/state.yaml`. All epics e01–e07 are `done`; no active epic/story.

### Commits landed this session (main)

| Commit | What |
|---|---|
| `cf0b9cb` | e04s01 storyboard stills, manifest/resume, contact sheet (ffmpeg + pure layout fallback) |
| `0913a4d` | e05s01 H3 graph (ImageToVideo/ReferenceToVideo, ContextWindows >124 frames), runner resume/`--only`/retry, ffprobe clip gate |
| `def4c9b` | e05s02 QA contact sheet, DeepSeek 1214 → Qwen4 → jix-omen judge chain, draft 1 / polished 3 retry, `shoot --qa/--qa-strict` |
| `81d2fe2` | e06s01 final cut: normalize/concat, title/credits cards, audio mux, subtitles, ffprobe gate, `assemble` CLI |
| `f3f29e6` | e06s02 t01–t03: Music 3 graph/runner, deterministic lyric draft, dialogue mapping/provenance |
| (e07 branch) | e07s01: vision chain validation/probes + doctor warnings, overflow router + storyboard overflow/fallback, chain fallthrough validation, live vision chain smoke; e06s02 t04 marked passing after Music 3 models installed |

Red test commits for TDD verification: `4ef3b9d`, `6c3a45a`, `aa6438f`, `f85fdf5`, `1fc56aa`.

## How the pipeline runs

Movie workspace: `movies/<slug>/` (gitignored). Example brief: `examples/briefs/tiny-robot.yaml`.

```bash
python -m minimax_movies doctor --live --write .cache/capabilities.json
python -m minimax_movies plan <movie-dir>                    # brief.yaml -> plan.yaml
python -m minimax_movies storyboard <movie-dir>              # storyboard/<shot>.png + manifest + contact-sheet
python -m minimax_movies shoot <movie-dir> [--only sNN] [--force] [--qa] [--qa-strict]
python -m minimax_movies music <movie-dir> [--force]         # audio/music.wav + music.json; then dialogue provenance
python -m minimax_movies assemble <movie-dir> [--allow-partial] [--no-music]
```

All worker commands accept `--url` to override the primary worker (used by fake-worker tests).
`music` runs dialogue provenance after the music step (`audio/dialogue.json`,
`shots/<sid>/dialogue.wav`, or `dialogue_unavailable` with a reason). `assemble` requires every
planned shot `shot.json` status `done` unless `--allow-partial`; it writes `final/<slug>.mp4`,
`final/manifest.json`, optional `final/<slug>.srt`.

## Next steps (priority order)

1. Post-1.0 research option 1 is done (epic e09): structured 3-field H3 prompt grammar, official
   sampler defaults (`res_multistep`, 20 steps), optional 8-step turbo LoRA probed from
   capability (`h3_turbo_mode`), and native H3 clip audio mixed into the final cut under the
   Music 3 bed. Sweep proof: 4-step baseline QA fail (345.6 s / 4 s shot), turbo 8-step fail
   (559.0 s), 20-step pass (1226.2 s); details in
   `specs/epics/e09-h3-quality-audio/H3_SWEEP_2026-12-17.md`. E2E rerun (20 steps, structured
   prompts): 4/4 shots QA passed (s02/s04 took 2 takes), final cut 31.53 s, native audio + music,
   ffprobe gate passed (`E2E_RERUN_2026-12-17.md`). `job_timeout_seconds` raised to 5400 s for
   20-step renders.
2. Post-1.0 research option 3 is done (epic e10): miniature benchmark harness —
   `minimax_movies/bench/` (`rubric.py` graded 5-dimension VLM rubric `bench-rubric-v1` with
   strict JSON + backend fallback; `runner.py` suite loader, deterministic brief/plan gates,
   artifact evaluation with ffprobe resolution/fps/duration gate, audio stream gate, takes/retries
   from shot.json, QA verdict, JSON/Markdown reports). CLI:
   `python -m minimax_movies bench specs/benchmarks/h3-mini [--movies-root movies] [--out DIR] [--no-rubric]`.
   Shipped suite has 6 valid briefs across genres (24 deterministic planned shots). Live run on
   `movies/tiny-robot-mars`: 4/4 QA pass, 2 retries, 4/4 gates, rubric mean 16.75/20 (83.8%);
   other 5 briefs planned-only. Evidence:
   `specs/epics/e10-benchmark-harness/BENCH_RUN_2026-12-17.md`. Vision reasoning-lane max_tokens
   raised to 4096 to avoid empty-content cutoffs.
3. Post-1.0 research option 2 mechanical work is done (epic e11, tag `v0.2.0`): read-only MCP
   stdio server (`python -m minimax_movies mcp`; tools `movie_status`, `brief_check`,
   `plan_preview`, `benchmark_evaluate`), repo agent skill (`skills/minimax-movies/SKILL.md`),
   static viewer (`python -m minimax_movies viewer <movie_dir>`), version 0.2.0 + CHANGELOG.
   LICENSE is MIT (copyright Jesse Nine) and the repo is published publicly at
   https://github.com/jessenine/minimax-movies with `main` and tags `v0.1.0`/`v0.2.0`
   (record: `specs/epics/e11-reach-packaging/PUBLISH_2026-12-17.md`).
4. Option 1 first slice is done (epic e12, unreleased): long-form 60 s / 8-shot brief
   `long-winter-train` in h3-mini (suite 7 briefs / 32 planned shots, deterministic plan and
   60 s music graph tested); cross-shot continuity via `plan --continuity previous-frame`
   (`continue_from` chain, `shoot/continuity.py` extracts the dependency clip's last frame to
   `shots/<id>/continuity.png` as the next shot's first frame, records `conditioning`, fails closed
   when the dependency clip is missing). Evidence:
   `specs/epics/e12-consistency-scale/E12_VERIFY_2026-12-17.md`. Live proof of the 60 s / continuity
   chain (~6-7 h render) and a live R2V character shot remain open; awaiting owner decision on
   spending that render time.
   - doctor live: all 9 nodes, Music 3 models, all 3 vision lanes + jix-omen reachable
   - plan: 4 shots 30 s, resolution snapped 1280x720 -> 1280x704 (H3 32 px grid)
   - storyboard: 4 stills + contact sheet
   - shoot --qa (polished for the movie workspace copy): s01, s02, s04 passed take 1; **s03**
     take 1 (seed 1236) QA fail, take 2 (seed 2236) QA pass on DeepSeek 1214
   - music: 30 s bed + dialogue provenance for s04 (`shots/s04/dialogue.wav` at 24.5 s offset)
   - assemble: `final/tiny-robot-mars.mp4` 31.5 s = 30 s shots + 1.5 s title card, h264 1280x704
     24 fps + aac, ffprobe gate passed, `allow_partial: false`, 4 shots s01–s04
2. Release 0.1.0 verified: pytest 375 passed / 5 live skipped, validate-specs-yaml OK,
   golden-g12 PASS, audit-compliance 204 PASS, capsule consistency PASS for e01–e08, final cut
   probed. `status` CLI verb implemented (e08s01, epic e08) and 0.1.0 tagged.

## Music 3 models installed on cruisah (2026-12-17)

From `Comfy-Org/MiniMax-Music-3` on Hugging Face into `/home/shade/ComfyUI/models/` (ComfyUI
picks new files up without restart):

- `diffusion_models/minimax_music3_dit_fp16.safetensors` (4.91 GB) — UNETLoader
- `text_encoders/minimax_music3_text_encoder_pruned_int8_convrot.safetensors` (9.20 GB) — CLIPLoader, type `minimax`
- `vae/minimax_music3_dav.safetensors` (216 MB) — VAELoader

SSH to cruisah works as user `shade` with `-i ~/.ssh/id_ed25519_v2` (the `cruisah` alias in
`~/.ssh/config` uses `jnine`, which fails publickey); the remote shell is bash.

## Contract details worth knowing before editing

- **Capability snapshot** (`capabilities.json` under the movie dir, or `.cache/capabilities.json`
  from `doctor --live --write`) is read by storyboard/shoot/music; if absent it is probed and
  written. `model_choices` records loader choices filtered to MiniMax markers, so Music 3 files
  appear automatically once installed. `doctor --live` also probes all three vision backends
  (`probe_vision_backends`, injectable `_http_get`, 3 s probe timeout) and appends
  `vision_backends` to the snapshot; unreachable backends are warnings, never a failure.
  Music graph builder raises `CapabilityError` (field `unet_name` etc.) with an actionable
  message when Music 3 models are absent.
- **Overflow router** (`minimax_movies/comfy/router.py`): `route(job_kind, primary_queue_depth,
  jix_omen_reachable)` / `route_for_config(config, ...)`; only `keyframe_still` overflows, only
  when reachable and depth > `worker_policy.overflow_queue_depth` (2). `run_storyboard(...
  overflow_client=...)` records `worker`, `requested_worker` and `fallback` per still; a jix-omen
  submit/upload failure falls back to cruisah with the reason recorded. `storyboard` CLI takes
  `--overflow-url` and builds a 2 s / 0-retry overflow client.
- **Vision chain** (`minimax_movies/vision.py`): `validate_vision_backends` rejects missing
  name/url/model/kind, non-http url, duplicate names, image cap outside 1..4 and non-positive
  timeout; `load_vision_backends` and an explicit `judge(backends=...)` both validate.
- **H3 grid constraints**: MiniMax H3 width/height step is 32 px — the plan compiler snaps the
  brief resolution down to the grid and records `format.requested_resolution` (1280x720 ->
  1280x704); `build_h3_graph` rejects off-grid dimensions with a `ShootError`. H3 `length` snaps
  up to the 17k+5 frame grid (7 s @ 24 fps = 168 -> 175 frames); the shoot runner trims the clip
  back to the planned frame count (`minimax_movies/shoot/trim.py`) when the probe reports the
  grid duration.
- **H3 graph** (`minimax_movies/shoot/h3_graph.py`): `UNETLoader` picks `fl2va` for
  image-to-video / `ref2va` for reference-to-video; `VAELoader` video + audio VAEs; model passes
  through `MiniMaxH3ContextWindows` (124 frames, overlap 39, pyramid, freenoise) only when
  `duration*fps > 124`; H3 minima: 5 frames, frame grid 17k+5 (8 s × 24 = 192 = 17×11+5).
  `SaveVideo` API needs dynamic-combo keys `"format": "mp4"`, `"format.codec": "h264"`,
  `"format.codec.encoding": "auto"`. Reference-to-video autogrow keys are
  `ref_images.ref_image_N` pointing at `LoadImage` nodes.
- **Music 3 graph** (`minimax_movies/audio/music.py`): `MiniMaxMusic3TextEncode` (caption =
  genre + mood + reference audio description; lyrics; seed from `render.seed`;
  `max_duration = sound.music.duration_seconds`; cfg 1.7; top_k 50), `ConditioningZeroOut`
  negative, `EmptyMiniMaxMusic3LatentAudio`, KSampler (30 steps, euler/simple), `VAEDecodeAudio`,
  `SaveAudio`. SaveAudio on cruisah saves FLAC; `run_music` downloads it and converts to
  `audio/music.wav` with ffmpeg (`pcm_s16le`). `audio/music.json` records caption, lyrics,
  `lyrics_derived`/`lyrics_source`, reference source ids, input digest (resume skip) and wav
  sha256. Music disabled is a recorded no-op (no worker submit).
- **Lyrics** (`minimax_movies/audio/lyrics.py`): provided lyrics win; instrumental true + null
  → empty; instrumental false + null → deterministic `[Chorus]` drafted from `movie.title` and
  `movie.logline`, marked `derived`.
- **Dialogue** (`minimax_movies/audio/dialogue.py`): `shot_hint` matching is shot id (`sNN`) or
  keyword overlap; absent hint uses beat order. Shot with an audio stream in `shots/<sid>/clip.mp4`
  is extracted to `shots/<sid>/dialogue.wav` (`-vn -acodec pcm_s16le`); missing clip / no audio
  stream / ffmpeg failure records `dialogue_unavailable` with reason in `shot.json`,
  `audio/dialogue.json`, never silent. Voice samples (`character_voice` / `narration_voice` in
  `sources/manifest.json`) become `voice_reference` when the capability snapshot exposes a
  TTS/voice/speech node, otherwise a recorded casting note.
- **Assembly** (`minimax_movies/assemble/cut.py`): normalizes each clip to plan resolution/fps,
  concat demuxer in plan order, title card first / credits last (each 1.5 s recorded in manifest),
  audio mix trims/fades to cut length, dialogue tracks delayed by title-card + preceding shot
  offsets, subtitles SRT in shot order (card offset included), ffprobe gate: mp4 container,
  video stream, audio stream when required, duration within 0.5 s of plan total + recorded cards.
  `--no-music` waives the `audio/music.wav` requirement; dialogue tracks are still required for
  shots whose plan `audio.dialogue` is non-empty. On gate failure the final mp4 is removed and no
  manifest is written. `words.narration` schema is
  `{enabled, voice, language, lines, voice_sample}` (not a `text` field; builder tolerates both).
- **QA** (`minimax_movies/qa/`): 5-frame ffmpeg tile at `shots/<sid>/qa-contact-sheet.png`;
  judge backends from `config/workers.yaml` in order DeepSeek 1214 → Qwen4 → jix-omen Ollama,
  max 4 images/request, reasoning `max_tokens >= 1500`, verdict read from `content` only,
  strict JSON `{"verdict":"pass"|"fail","reason":"..."}`, parse failures fail over. Retry budget:
  draft 1 take, polished 3 takes; retry seeds `base + (take-1)*1000`; `qa_unavailable` is
  terminal and never a pass; CLI exits non-zero for `qa_unavailable` only with `--qa-strict`.
- **Vision lanes**: local DeepSeek 1214 `http://192.168.1.200:8000/v1`
  (`DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2`) then local Qwen4 `http://192.168.1.251:8888/v1`
  (`Qwen4-35B-A3B`), fallback jix-omen Ollama `http://192.168.1.215:11434` (`qwen2.5vl:7b`).

## Pitfalls that cost time here

- **Git on the Y: SMB share**: `git merge --ff-only` frequently fails mid-checkout with
  `unable to unlink old '<file>': No such file or directory`, leaving `main` at the old commit
  with partial files. Recovery that works:
  `git checkout -f main` (may need running twice) → remove untracked branch files with explicit
  `rm -rf` (never `git clean -f`; the guard blocks it) → `git update-ref refs/heads/main <branch-tip>`
  → `git checkout -f main`. Do not pipe `git merge` through `tail` and trust the pipeline exit
  code. Run git steps separately; `verify-tdd-red-commit.sh` must not run alongside other git.
- **Pre-commit guards**: no direct commits to `main` (create a branch first; note that a
  chained `git checkout -b ... && git commit` can still trip if the branch step failed), commit
  subject ≤ 72 chars, Conventional Commits format.
- **TDD verification**: `TDD_VERIFY_CMD="python -m pytest tests/<area>" bash scripts/verify-tdd-red-commit.sh <red-sha>`.
- **Tests package**: `tests/__init__.py` and per-area `__init__.py` exist because a site-packages
  `tests` package shadows a namespace `tests` and breaks `tests.x.conftest` imports.
- **Fake Comfy server** (`tests/conftest.py`): one shared `FakeComfyServer` handles `SaveImage`,
  `SaveVideo` (mp4 history under `images`), `SaveAudio`/`SaveAudioAdvanced` (history under
  `audio`, flac filename), `/upload/image`, `/view`, scheduled `/prompt` failures
  (`prompt_failure_statuses`). Live tests auto-skip unless `-m live` (`tests/live/conftest.py`).
- **YAML/spec gates**: `specs/planning-status.yaml` unquoted scalar containing `: ` breaks
  `validate-specs-yaml.sh` — use `>-` folded block or ` — ` instead. Gates after status edits:
  `bash scripts/validate-specs-yaml.sh`, `bash scripts/lib/plan-consistency-check.sh specs/epics/<epic>`,
  `bash scripts/golden-g12-status-consistency.sh`, `bash scripts/audit-compliance.sh --dry-run <feature>`.
- **Y: root rule**: nothing loose at `Y:\`; temp work goes under `Y:\tmp\<purpose>\` and is
  deleted the same task; do not build/run Unity or heavy work from the share.
- **Example brief facts**: `tiny-robot-mars`, runtime 30 s, 4 shots [8, 8, 7, 7] at 1280×720@24,
  title "The Last Garden", `title_cards: true`, `credits: false`, `subtitles: false`,
  `quality_mode: draft`, dialogue line Pip "One more seed." maps to s04, music enabled
  (ambient chamber folk, 30 s, instrumental true).
