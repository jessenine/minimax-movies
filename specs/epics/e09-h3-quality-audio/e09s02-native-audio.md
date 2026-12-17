# e09s02 — Native H3 clip audio preserved in the final cut

Epic: e09 (H3 structured prompts, sampler quality and native audio)
Risk: P1

## Story

As the director, I want the native audio MiniMax H3 generates with each clip kept in the final
mix under the Music 3 bed, so dialogue, ambience and sound effects carried by the shots are
audible instead of discarded by normalization.

## Acceptance criteria

1. `normalize_clip_args` keeps the clip audio stream (AAC 48 kHz stereo) instead of `-an`; title
   and credits cards carry a silent stereo AAC track so every concat segment has matching streams.
2. The audio mux mixes the concatenated native clip audio from the concat output (`[0:a]`) with
   the external music bed, trimming/fading to the expected duration; dialogue is no longer
   delayed in as a separate track (it is already in the clip audio), so a dialogue shot is never
   doubled.
3. Shots whose `shot.json` records a missing/failed render or whose clip has no audio stream are
   still handled fail-closed: the existing dialogue.wav provenance check stays, and assembly
   reports the native audio inclusion in the manifest (`native_audio`).
4. The manifest records `audio_sources` (music + dialogue provenance) and `native_audio`
   (`included: true`, source `final/work/video_only.mp4`); existing subtitle and duration gates
   are unchanged.

## Notes

MiniMax H3 decodes video and audio together (`VAEDecodeAudio` -> `CreateVideo`), so every real
H3 clip has a stereo audio stream. Music 3 provides the non-diegetic bed; the structured prompt
says `non_diegetic_music: N/A` so H3 does not duplicate it.

## Verification Script

1. Run `python -m pytest tests/assemble/test_audio_mux.py`: native clip audio is mixed with music,
   dialogue is not delayed twice, missing dialogue provenance still fails closed.
2. Run `python -m pytest tests/assemble/test_concat.py`: normalize keeps the audio stream.
3. Run `python -m pytest tests/assemble/test_title_card.py`: cards carry a silent stereo AAC
   track.
