# e21s05 - Voice performance, pronunciation and reference-comparison QA

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. audio.voice_qa (voice-qa-v1) analyzes the dialogue WAV with stdlib wave/math for speaking rate, RMS/peak, pitch contour and first/second-half pitch/dynamics, compares to the supplied reference recording, and validates pronunciation from the ASR transcript. Fairchilde matching only through the fairchild lexicon alias is flagged alias_review_required; missing words fail.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/audio/test_voice_qa.py`

