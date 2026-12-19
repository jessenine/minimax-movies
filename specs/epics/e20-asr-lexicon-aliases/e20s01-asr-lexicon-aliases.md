# e20s01 — Vosk grammar lexicon fallback and trailing-e expected-token matching

Epic: e20 (ASR expected-line lexicon aliases for trailing silent-e proper names)
Risk: P1

## Story

As the director, I want an expected dialogue line containing a proper name the small Vosk model
lacks (e.g. "Fairchilde") to still be verified by the final-MP4 ASR gate when the clone clearly
speaks the line, without weakening the fail-closed missing/extra/timing requirements.

## Root cause

`sources` review: Vosk small en-us vocabulary has `fairchild` but not `fairchilde`. Passing
`fairchilde` in the grammar makes Vosk print `Ignoring word missing in vocabulary` and drop it;
the recognizer then misheard the segment as `lady`, so assembly rejected the spoken line even
though the clone audio clearly said it. On the clean clone stem, filtering grammar to `fairchild`
decoded the full line exactly (`i'm lady elaine fairchild welcome to my spinning museum`).

## Acceptance criteria

1. `tools/vosk_transcribe.py` validates `MINIMAX_ASR_GRAMMAR` before loading the model, then when
   building the KaldiRecognizer grammar resolves each expected word with
   `model.vosk_model_find_word(word)`; if the word is unknown and ends with `e`, it tries the
   trailing-e-stripped form and uses it when present in the model vocabulary. Duplicate resolved
   phrases are collapsed and `[unk]` remains in the grammar.
2. `verify_dialogue_transcript` compares expected tokens with transcript word tokens using a
   canonical form that strips a trailing `e` from tokens of length >= 5; it still requires the
   exact normalized token sequence, preserves `detected_text` and timing, and keeps all existing
   missing/misordered/late/truncated failure behavior.
3. A unit test proves `fairchild` in the transcript matches expected `Fairchilde` inside the shot
   window, while existing failure tests still pass.
4. Live verification: `python -m minimax_movies assemble movies/lady-elaine-spinning-museum` passes
   with manifest `asr.status=passed`, grammar `i'm lady elaine fairchilde welcome to my spinning
   museum`, transcript `i'm lady elaine fairchild welcome to my spinning museum`, detected
   0.09–4.17 s inside the 8 s shot, final 1280x720 8.02 s.

## Verification Script

1. `python -m pytest tests/audio/test_asr.py`
2. `python -m minimax_movies assemble movies/lady-elaine-spinning-museum`
3. Read `movies/lady-elaine-spinning-museum/final/manifest.json` and confirm `asr` passed.
