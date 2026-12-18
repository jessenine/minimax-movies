# e16s01 — Local mac-studio TTS dialogue stems and muted native audio default

Epic: e16 (Clean TTS dialogue stems, muted native audio and final-MP4 ASR verification)
Risk: P1

## Story

As the director, I want clean dialogue stems synthesized locally with macOS `say` on mac-studio
and generated clip audio muted by default, so the final cut carries intelligible dialogue at
the planned shot offset instead of late or truncated audio embedded by H3.

## Acceptance criteria

1. `config/workers.yaml` has a validated `tts` section (`provider: macos-say`, `ssh_target`,
   `ssh_options`, `voice`, `rate`, `timeout_seconds`); an unsupported provider, empty voice/target,
   non-positive rate or timeout raises `AudioError`.
2. `synthesize_dialogue(text, output_path, config)` runs `say` on mac-studio over ssh, downloads
   the WAV with scp to a `.tts.part` temp file, validates it is a non-empty readable WAV with
   stdlib `wave`, atomically moves it into place, returns provider/voice/voice_mode/duration/text/
   job_id provenance, and always removes the remote temp file (success and failure).
3. When `tts` is enabled, `run_dialogue` synthesizes a per-shot dialogue stem (joins multiple
   lines for that shot), marks the shot dialogue `ready` with voice_mode `tts`, voice_provider and
   voice_name, records the TTS provenance in shot.json and the dialogue manifest, and sets the
   manifest `tts_provider`. Missing clips do not block a synthesized dialogue stem.
4. `assemble_movie` mutes generated native clip audio by default: without music the final cut
   uses silence (or the dialogue stem alone); with music it mixes only music + dialogue stems.
   `assemble --native-audio` explicitly opts in to mixing native clip audio under music/dialogue
   and sets `native_audio.included=true`, `muted_by_default=false`.
5. Existing music mux/fade, dialogue stem timing at shot offsets (`adelay`), subtitle timing,
   card timing and the ffprobe duration gate continue to pass.

## Notes

TTS runs on mac-studio because macOS `say` provides the local Samantha voice with no cloud
provider or secret. The Vosk ASR model and helper live in the gitignored `.cache/`; setup is
documented in `docs/ops/RUNBOOK.md`.

## Verification Script

1. Run `python -m pytest tests/audio/test_tts.py tests/assemble/test_audio_mux.py`.
2. Live proof: synthesize "One more seed." via mac-studio and confirm the returned WAV duration
   and provenance (recorded in `E16_VERIFY_2026-12-18.md`).
