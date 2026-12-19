# Changelog

All notable changes to `minimax-movies`. Dates are 2026.

## Unreleased

### Added
- Reference-driven puppetry QA and finishing (e21): brief/plan `story.motion_contracts`
  (physical character type, mouth/eye/expression/blink constraints, body/head/fabric motions,
  ending motionless hold, region deformation/preserve rules) inject constraints into prompts;
  `reference-qa`, `motion-qa`, `emotion-qa` and `voice-qa` CLIs add reference-vs-output visual
  QA with timestamped evidence, motion-contract rejection, blind emotional-curve comparison, and
  voice performance/pitch/reference-similarity/pronunciation alias review. `render.finishing`
  applies deterministic detail/grade/chroma/noise/vignette/camera-push/freeze ffmpeg filters in
  assembly, and `render.qa_gates` blocks cutting on missing/failed QA reports.
- ASR lexicon aliases for trailing silent-e proper names (e20): `tools/vosk_transcribe.py` resolves
  out-of-vocabulary expected grammar words (e.g. `fairchilde`) to the Vosk model's lexicon form
  (`fairchild`) via `vosk_model_find_word` before building `KaldiRecognizer`; the ASR verifier
  matches trailing-e-normalized tokens (length >= 5) on both expected and transcript sides while
  keeping exact token order, shot-window timing, and fail-closed missing/late-line behavior.
- Local reference voice-clone TTS (e19): `tts.profiles` in `config/workers.yaml` selects a
  per-movie provider override by brief `movie.slug`; `provider: chatterbox-rs` validates an
  `executable` + `reference_wav` (optional `extra_args`, `timeout_seconds`), runs the executable
  with `--reference/--text/--output` into a unique `.clone-<job>.wav`, validates duration, stores
  atomically and cleans temp files on failure. `run_dialogue` records `voice_mode: voice-clone`,
  `voice_provider`, `voice_name`, `voice_reference` in shot/manifest provenance; unmatched movies
  keep the macos-say baseline. `config/workers.yaml` carries a `lady-elaine-spinning-museum`
  profile using the user-built `lady-elaine.exe` and movie `voice/reference.wav`.
- Character reference locking and storyboard sequence QA (e18): brief characters accept optional
  `proportions`, `forbidden_anatomy` and `required_views`; `minimax_movies references <movie>`
  builds/validates `references/packages.json` (classified front/side/back/three_quarter/detail
  views, source sha256 checks, explicit + contract-forbidden anatomy) and exits 1 with gaps until
  ready. `storyboard --continuity-lock` refuses to probe/render without a ready package, adds
  proportions/forbidden anatomy to still prompts, then runs adjacent-still `sequence-qa-v1` QA
  (character consistency, forbidden anatomy, contract end->start state continuity, look
  continuity) with strict JSON evidence, `storyboard/sequence_report.json` and fail-closed
  manifest `sequence_qa` status.
- Exact-aspect delivery framing (e17): plan format records both the 32-grid render resolution
  (`resolution`) and `delivery_resolution` (e.g. 1280x704 render -> 1280x720 delivery for a 16:9
  request); assembly letterboxes clips/cards to the exact delivery frame, derives it for legacy
  plans lacking the field, records manifest `framing`, and fails closed when ffprobe or a probe
  result reports an off-aspect frame. `plan.md` shows the delivery frame.
- Expected-line ASR grammar bias (e17): final-MP4 Vosk verification normalizes expected dialogue
  lines into a phrase grammar passed via `MINIMAX_ASR_GRAMMAR`, records `grammar` in manifest
  `asr`, rejects malformed grammar, and filters `[unk]` from transcripts.
- Local TTS dialogue stems and ASR verification (e16): `config/workers.yaml` gains validated
  `tts` (macOS `say` on mac-studio over ssh/scp) and `asr` (external Vosk helper over 16 kHz mono
  PCM) sections. `run_dialogue` synthesizes a clean per-shot `dialogue.wav` when TTS is enabled,
  recording `voice_mode: tts` and provider/voice/duration provenance. `assemble` decodes the final
  MP4 and verifies every expected dialogue line inside its shot window; missing/late/truncated or
  misheard lines raise `AudioError` and remove the final MP4, while manifest `asr` records status,
  transcript, per-shot timing checks and failures. `tools/vosk_transcribe.py` is the standalone
  Vosk JSON helper.
- Dialogue containment audit (e15): assembly reads `shots/<id>/dialogue.wav` with stdlib `wave`,
  rejects missing/empty/corrupt dialogue or a stem extending past its shot timeline
  (0.001 s tolerance), and records `dialogue_checks` plus dialogue timing fields in the final
  manifest while keeping native clip audio included.
- Semantic shot acceptance (e14): optional `story.shot_contracts` keyed by shot id attach
  validated scene contracts (`characters`, `start_state`, `required_events`, `end_state`,
  `forbidden`) to plan shots. Shots with contracts use two-pass contract QA
  (`qa-contract-v1`): blind observation with no prompt/action/contract, then strict-JSON
  comparison with one pass/fail/uncertain evidence check per requirement; any fail or uncertain
  rejects the shot and checks are recorded in `shot.json`. Shots without contracts keep legacy
  `qa-v1`. Also adds the optional `video_qa` OpenAI-compatible video backend interface (disabled
  by default, secret via env-var name) and removes look palette/style prompt metadata from title
  and credits cards.
- Native mac-studio h3-metal shoot backend: `config/workers.yaml` selects `mac-studio`
  (`kind: h3-metal`) via `worker_policy.shot_worker`; `H3MetalClient` runs FastH3 over ssh/scp with
  first-frame upload, geometry validation, clip download and remote job cleanup. `run_shots` and the
  `shoot` CLI default to the native backend while preserving conditioning, QA, resume/provenance,
  retry and clip gates; `shoot --url` keeps legacy ComfyUI debugging. Reference-to-video fails
  closed until Ref2VA weights are installed on mac-studio.
- Long-form planning support evidenced by the 60 s / 8-shot `long-winter-train` benchmark brief
  (h3-mini suite now 7 briefs / 32 planned shots; 60 s MiniMax Music 3 graph tested).
- Cross-shot continuity: `python -m minimax_movies plan <movie> --continuity previous-frame`
  chains each shot's `continue_from` to the previous shot; `shoot` extracts the dependency clip's
  last frame to `shots/<id>/continuity.png`, uses it as the next shot's first frame instead of the
  storyboard still, records `conditioning` provenance in `shot.json`, and fails closed when the
  dependency clip is missing. Previous-frame is rejected for reference-to-video plans.

### Changed
- Cuts now deliver exact aspect ratio (16:9 at 1280x720 for the default 1280x720 request) even
  though H3 renders on the 32-grid (1280x704); `movies/tiny-robot-mars` was re-assembled at
  1280x720 with muted native audio, a clean 1.07 s TTS dialogue stem and passing ASR timing.
- Generated native clip audio is muted by default in `assemble`; music and TTS dialogue stems
  carry the mix. Pass `assemble --native-audio` to opt back in to mixing clip audio.
- MiniMax H3 video shots render on mac-studio's native FastH3 runner by default;
  cruisah remains the ComfyUI primary for storyboard stills, Music 3 and explicit `shoot --url`.

## 0.2.0 — 2026-12-17

### Added
- **Structured H3 prompt grammar** (`minimax_movies/shoot/h3_prompt.py`): I2V instruction line,
  `integrated_multimodal_description`, `overall_soundscape`, `non_diegetic_music: N/A`.
- **Official sampler settings**: `res_multistep` with 20 steps default; optional 8-step turbo LoRA
  probed from worker capability (`h3_turbo_mode`); job timeout raised to 5400 s for 20-step renders.
- **Native H3 clip audio** mixed into the final cut under the Music 3 bed (`native_audio` recorded
  in the final manifest); title/credits cards carry silent stereo AAC.
- **Benchmark harness** (`minimax_movies/bench/`): `bench-rubric-v1` five-dimension graded VLM
  rubric with strict JSON and backend fallback; suite runner with deterministic plan gates,
  `takes`/`retries`, QA verdicts, ffprobe resolution/fps/duration gate, audio stream gate, and
  JSON/Markdown reports. CLI: `python -m minimax_movies bench <suite>`.
- **h3-mini benchmark suite** (`specs/benchmarks/h3-mini/`): 6 short briefs across genres
  (24 planned shots, deterministic).
- **Read-only MCP stdio server** (`python -m minimax_movies mcp`): tools `movie_status`,
  `brief_check`, `plan_preview`, `benchmark_evaluate`.
- **Static storyboard viewer** (`python -m minimax_movies viewer movies/<slug>`): self-contained
  HTML page with storyboard stills, prompts, states, QA summaries, clip/contact links and final
  cut video.
- **Agent skill** (`skills/minimax-movies/SKILL.md`) and repo `CHANGELOG.md`.

### Evidence
- Live H3 sweep: 4-step fail (345.6 s), turbo 8-step fail (559.0 s), 20-step pass (1226.2 s) on a
  4 s action shot (`specs/epics/e09-h3-quality-audio/H3_SWEEP_2026-12-17.md`).
- End-to-end rerun at 20 steps: `movies/tiny-robot-mars` 4/4 shots QA passed (2 retries), final cut
  31.53 s, native audio + music, ffprobe gate passed (`E2E_RERUN_2026-12-17.md`).
- Live benchmark run: 6/6 briefs planned, 4 rendered shots scored, rubric mean 16.75/20 (83.8%)
  (`specs/epics/e10-benchmark-harness/BENCH_RUN_2026-12-17.md`).

## 0.1.0 — 2026-12-17 — "First Reel"

- Interview engine and brief gate, source material intake, deterministic plan compiler,
  ComfyUI worker client + capability doctor, storyboard stills, MiniMax H3 image-to-video shots
  with vision QA and bounded retries, overflow worker routing, MiniMax Music 3 bed + dialogue,
  ffmpeg assembly with ffprobe gate, and status command (epics e01–e08).
- First complete live movie: `movies/tiny-robot-mars/final/tiny-robot-mars.mp4` (31.5 s).
