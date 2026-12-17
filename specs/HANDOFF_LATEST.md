# HANDOFF — minimax-movies (0.1.0 CLI movie pipeline)

_Last updated: 2026-12-16. Main branch at `f3f29e6` (`feat(audio): Music 3 graph, lyric draft and dialogue provenance`)._

## TL;DR

The CLI movie pipeline is built and green offline through **e06s01** (final cut assembly) and
**e06s02 t01–t03** (music graph/runner, lyric draft, dialogue provenance):

- full offline suite: **314 passed, 4 live skipped** (`python -m pytest tests`)
- live proofs passed: storyboard still on cruisah, one MiniMax H3 shot + ffprobe clip gate,
  vision judge parsed verdict from the DeepSeek 1214 lane
- **one blocker remains**: e06s02 **t04 live music smoke** skips because `cruisah` has the
  MiniMax Music 3 **nodes** registered but **no Music 3 model files** on disk. Installing
  `minimax_music3_*` models is an external/human decision (large downloads; source URL not
  chosen). The live test skips honestly with a capability message; offline tests are unaffected.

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
| e06s02 music + dialogue | **in_progress** — t01–t03 passing, **t04 blocked** | 23 tests; live music smoke skips: missing `minimax_music3_*` model files |

Status files (authoritative): `specs/execution-status.yaml`, `specs/planning-status.yaml`,
`specs/state.yaml`. `e06s02-tasks.yaml`: t01–t03 `passing`, t04 `failing` (blocked). `e06` epic is
`in_progress`; `e07s01` (overflow routing + vision backend fallback) is backlog.

### Commits landed this session (main)

| Commit | What |
|---|---|
| `cf0b9cb` | e04s01 storyboard stills, manifest/resume, contact sheet (ffmpeg + pure layout fallback) |
| `0913a4d` | e05s01 H3 graph (ImageToVideo/ReferenceToVideo, ContextWindows >124 frames), runner resume/`--only`/retry, ffprobe clip gate |
| `def4c9b` | e05s02 QA contact sheet, DeepSeek 1214 → Qwen4 → jix-omen judge chain, draft 1 / polished 3 retry, `shoot --qa/--qa-strict` |
| `81d2fe2` | e06s01 final cut: normalize/concat, title/credits cards, audio mux, subtitles, ffprobe gate, `assemble` CLI |
| `f3f29e6` | e06s02 t01–t03: Music 3 graph/runner, deterministic lyric draft, dialogue mapping/provenance |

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

## Blocker and next steps (priority order)

1. **e06s02 t04 — install Music 3 model files on cruisah.** Nodes are present
   (`MiniMaxMusic3TextEncode`, `EmptyMiniMaxMusic3LatentAudio`, etc.) but loader choices contain
   no Music 3 files. The ComfyUI blueprint
   `/home/shade/ComfyUI/blueprints/Text to Music (MiniMax Music 3).json` names:
   - `minimax_music3_dit_fp16.safetensors` (UNETLoader)
   - `minimax_music3_text_encoder_pruned_int8_convrot.safetensors` (CLIPLoader, type `minimax`)
   - `minimax_music3_dav.safetensors` (VAELoader)
   Decision needed: tell the agent where to fetch them / approve downloading, or explicitly
   accept skipping the live music smoke. After install, confirm `/object_info` loader choices
   include them, then run:
   ```bash
   python -m pytest -m live tests/live/test_music_live.py
   ```
   When it passes: set `e06s02-tasks.yaml` story/t04 status `passing`, `execution-status.yaml`
   and `epic.yaml` e06/e06s02 to `done`, update `planning-status.yaml`/`state.yaml`, run the
   spec gates, commit/merge. Do not mark passing while the live test skips.
2. **e07s01** — overflow routing + vision backend fallback (backlog; read
   `specs/epics/e07-*/e07s01-*.md` and tasks before starting).
3. **Full live end-to-end run of the example movie** has not been done: storyboard, H3 shot and
   vision judge were each live-proven separately, and assemble was real-ffmpeg-tested with
   synthetic clips + music, but all four example shots + music + dialogue + assemble as one
   movie awaits Music 3 models.

## Contract details worth knowing before editing

- **Capability snapshot** (`capabilities.json` under the movie dir, or `.cache/capabilities.json`
  from `doctor --live --write`) is read by storyboard/shoot/music; if absent it is probed and
  written. `model_choices` records loader choices filtered to MiniMax markers, so Music 3 files
  appear automatically once installed. Music graph builder raises `CapabilityError` (field
  `unet_name` etc.) with an actionable message when Music 3 models are absent.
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
- **YAML/spec gates**: `specs/planning-status.yaml` unquoted scalar with `: ` breaks
  `validate-specs-yaml.sh` — use ` — ` instead. Gates after status edits:
  `bash scripts/validate-specs-yaml.sh`, `bash scripts/lib/plan-consistency-check.sh specs/epics/<epic>`,
  `bash scripts/golden-g12-status-consistency.sh`, `bash scripts/audit-compliance.sh --dry-run <feature>`.
- **Y: root rule**: nothing loose at `Y:\`; temp work goes under `Y:\tmp\<purpose>\` and is
  deleted the same task; do not build/run Unity or heavy work from the share.
- **Example brief facts**: `tiny-robot-mars`, runtime 30 s, 4 shots [8, 8, 7, 7] at 1280×720@24,
  title "The Last Garden", `title_cards: true`, `credits: false`, `subtitles: false`,
  `quality_mode: draft`, dialogue line Pip "One more seed." maps to s04, music enabled
  (ambient chamber folk, 30 s, instrumental true).
