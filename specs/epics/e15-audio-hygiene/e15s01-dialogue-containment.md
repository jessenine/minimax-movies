# e15s01 — Dialogue containment timing audit and manifest provenance

Epic: e15 (Audio dialogue containment and assembly hygiene)
Risk: P1

## Story

As the director, I want assembly to reject any dialogue stem whose duration runs past its shot
timeline and to record exact dialogue timing/containment provenance, so a truncated or leaking
dialogue line cannot reach a final cut while we keep native clip audio as the default.

## Acceptance criteria

1. Before muxing, every shot with dialogue has its `shots/<shot>/dialogue.wav` duration read with
   stdlib `wave`; a missing, empty, corrupt or zero-duration WAV raises `AssembleError` naming the
   dialogue file/shot.
2. A dialogue stem whose duration exceeds the shot's planned duration (beyond 0.001 s tolerance)
   raises `AssembleError` with `shot`, `file`, `expected` (shot duration) and `actual` (dialogue
   duration) and does not leave a final MP4 behind.
3. The final manifest records `dialogue_checks` entries with shot, file, offset_seconds,
   duration_seconds, end_seconds, shot_duration_seconds and contained=true; dialogue
   `audio_sources` entries carry offset/duration/end/contained while native clip audio stays
   included and music/dialogue mux behavior is unchanged.
4. The dialogue timing audit does not alter the existing music mux/fade, subtitle timing, card
   timing or ffprobe duration gate.

## Notes

Native clip audio remains enabled in this slice. Replacing embedded H3 dialogue with a separate
TTS/voice stem and ASR verification remains a follow-up decision; this story makes overrun/corrupt
dialogue fail closed and exposes exact timing evidence in the manifest.

## Verification Script

1. Run `python -m pytest tests/assemble/test_audio_mux.py`.
