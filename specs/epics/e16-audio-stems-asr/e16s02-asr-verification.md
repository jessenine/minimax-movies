# e16s02 — Final-MP4 ASR dialogue timing verification

Epic: e16 (Clean TTS dialogue stems, muted native audio and final-MP4 ASR verification)
Risk: P1

## Story

As the director, I want assembly to transcribe the finished MP4 with an external ASR command and
prove every expected dialogue line is present inside its shot window, so late, truncated, missing
or misheard dialogue fails closed instead of reaching delivery.

## Acceptance criteria

1. `config/workers.yaml` has an `asr` section with `enabled`, `command` (non-empty list of
   strings), optional `pythonpath` prepended for the external helper's dependencies, and positive
   `timeout_seconds`; malformed/disabled config is rejected/handled explicitly.
2. `transcribe_final_audio` fails closed when the final file is missing/empty, ffmpeg decode fails
   or times out or produces no audio, the ASR command fails/times out or returns invalid JSON,
   the JSON lacks a `words` list, a word is empty or timings are invalid; it decodes the final MP4
   to mono 16 kHz PCM WAV first.
3. `verify_dialogue_transcript` requires each expected shot's dialogue tokens to appear in order
   in the ASR word stream, starts within `timing_tolerance_seconds` (default 0.35 s) of the
   shot's dialogue offset and ends inside the shot end (contained within 1e-3 s); missing lines,
   words outside the window or truncated endings raise `AudioError` naming the shot and window.
4. `assemble_movie` runs ASR verification when configured and dialogue checks exist, records the
   result under manifest `asr` (status, provider, command, transcript text, duration, per-shot
   checks with expected/detected text and timing and failures), and on ASR failure raises
   `AudioError` and removes the final MP4 (and subtitles file).
5. `tools/vosk_transcribe.py` is a standalone helper invoked from the configured command; it
   prints strict JSON `{text, words:[{word,start,end,conf}], duration_seconds}` and logs to stderr.

## Notes

The ASR command is external so `minimax_movies` itself remains stdlib + PyYAML. The default config
uses the Vosk small English model cached under `.cache/asr/`; operators download it per
`docs/ops/RUNBOOK.md`. When no dialogue checks exist, ASR is skipped without error.

## Verification Script

1. Run `python -m pytest tests/audio/test_asr.py`.
2. Live proof: run the configured Vosk helper against the synthesized "One more seed." stem and
   run `transcribe_final_audio` against the existing final MP4; record results in
   `E16_VERIFY_2026-12-18.md`.
