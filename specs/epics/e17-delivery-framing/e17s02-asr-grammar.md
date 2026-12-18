# e17s02 — ASR expected-line grammar bias for mixed final audio

Epic: e17 (Exact 16:9 delivery framing and expected-line ASR grammar)
Risk: P1

## Story

As the director, I want final-MP4 ASR verification to recognise the line the plan expects when a
clean TTS stem is mixed under the music bed, so a valid line like "One more seed." is not misheard
as "one more see" and wrongly rejected.

## Acceptance criteria

1. `transcribe_final_audio` accepts an optional `grammar` list (expected dialogue lines), normalizes
   phrases to lowercase word tokens (`_grammar_phrase`), deduplicates them, rejects an empty
   effective grammar with `AudioError`, and passes the normalized phrases to the external ASR
   command via `MINIMAX_ASR_GRAMMAR` (JSON list), recording the used grammar in its result.
2. `verify_final_dialogue` builds the grammar from every checked shot's expected dialogue line and
   records `grammar` in the manifest `asr` block.
3. `tools/vosk_transcribe.py` accepts `MINIMAX_ASR_GRAMMAR`, validates it is a non-empty JSON list
   of strings, normalizes token phrases, appends `[unk]`, creates `KaldiRecognizer` with the
   grammar, and rejects malformed grammar with exit code 2. `[unk]` is filtered from output words
   and transcript text.
4. Mixed final audio with the TTS stem at the shot offset transcribes the expected whole line and
   passes timing checks instead of failing on a homophone/misheard word.

## Verification Script

1. Run `python -m pytest tests/audio/test_asr.py`.
2. Live proof: `python -m minimax_movies assemble movies/tiny-robot-mars` passes with
   `asr.status: passed`, `grammar: ["one more seed"]`, detected text `one more seed`
   (recorded in `E17_VERIFY_2026-12-18.md`).
