# e19s01 — Chatterbox voice-clone provider, profile selection and dialogue provenance

Epic: e19 (Local Chatterbox voice-clone TTS provider and per-movie voice profiles)
Risk: P1

## Story

As the director, I want the movie's dialogue stem generated with a local cloned reference voice
(the user's chatterbox-rs executable and reference WAV) instead of the default mac-studio say
voice, with explicit provenance recorded in the dialogue manifest and shot metadata.

## Acceptance criteria

1. `load_tts_config(config, profile=<movie slug>)` selects a per-movie override from
   `tts.profiles`; absent/unmatched profiles fall back to the base config. Invalid profiles or
   config raise `AudioError`.
2. Provider `chatterbox-rs` validates a non-empty `executable`, non-empty `reference_wav`,
   optional list-of-strings `extra_args`, and positive `timeout_seconds`; it returns provider
   `chatterbox-rs`, voice `reference-clone`, voice_mode `voice-clone`.
3. `synthesize_dialogue(..., profile=...)` resolves `executable` and `reference_wav` against the
   repo root when relative, fails closed if the reference WAV is missing/empty, runs the argv
   list `[executable, --reference, ref, *extra_args, --text, line, --output, <unique .clone-job.wav>]`
   through the injectable command runner, fails closed on non-zero/timeout/invalid WAV/output
   missing, atomically moves the validated WAV into place and removes the temp clone WAV on
   failure.
4. `run_dialogue` loads the TTS profile using the brief movie slug, passes it to
   `synthesize_dialogue`, records `voice_mode` from the TTS result (`voice-clone`), and records
   `voice_provider`, `voice_name`, `voice_reference`, TTS metadata, shot.json dialogue and
   manifest `tts_provider`.
5. Default `macos-say` behavior and all existing TTS/ASR/assembly tests remain unchanged.
6. `config/workers.yaml` has a `lady-elaine-spinning-museum` chatterbox-rs profile using
   `C:/Users/shade/Downloads/LadyElaineRust/target/release/lady-elaine.exe` and
   `movies/lady-elaine-spinning-museum/voice/reference.wav`; live synthesis of the requested line
   succeeds as a valid 4.4 s 24 kHz mono WAV.

## Verification Script

1. Run `python -m pytest tests/audio/test_tts.py`.
2. Live proof: synthesize the requested line via the configured profile and confirm ffprobe
   (24 kHz mono PCM, 4.4 s) and Vosk transcript content (recorded in `E19_VERIFY_2026-12-18.md`).
