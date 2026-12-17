# e06s02 — Music bed and dialogue audio

Epic: e06 (Sound and final cut assembly)
Risk: P1

## Story

As the director, I want a music bed rendered from the brief's sound section and every spoken line
attached to its shot, so that the cut has the sound the creative contract asked for.

## Acceptance criteria

1. `python -m minimax_movies music <movie-dir>` builds a MiniMax Music 3 graph from
   `sound.music` — `MiniMaxMusic3TextEncode` (caption from genre + mood, lyrics when present, seed,
   `max_duration` = `sound.music.duration_seconds`, cfg/top_k) through sampler and audio decode —
   submits it to cruisah, downloads `audio/music.wav` and writes `audio/music.json`. When an
   ingested `sound.music.reference_audio` exists, its description is added to the caption and the
   source id is recorded in the manifest.
2. `sound.music.enabled: false` is a clean no-op recorded in `audio/music.json`.
3. When `sound.music.instrumental` is false and `lyrics` is null, a short deterministic chorus is
   drafted from the title/logline, recorded in the manifest as derived, and used as the lyrics field.
4. `words.dialogue` lines are mapped to shots through `shot_hint` (or beat order when absent). Each
   shot records its dialogue expectation; a shot whose clip carries an audio stream exposes it as
   `shots/<shot-id>/dialogue.wav`, and a missing dialogue track is recorded as
   `dialogue_unavailable` with a reason — never silently dropped. When a speaker has an ingested
   `characters[].voice_sample` (or narration has `voice_sample`), the local path from
   `sources/manifest.json` is passed as the voice reference to the dialogue/TTS path when the
   probed worker exposes one, otherwise it is kept as a recorded casting note.
5. `assemble` (e06s01) treats music/dialogue from the brief as the audio requirement: required
   audio reaching the cut is checked by the ffprobe gate.
6. Music and dialogue generation reuse the worker client and capability snapshot; the Music 3 node
   availability is checked the same way H3 nodes are.

## Notes

MiniMax Music 3 generation is one job per movie (the whole bed), not per shot. Dialogue mapping is
pure logic over the plan and the brief and is tested without a worker.

## Verification Script

1. Run `python -m pytest tests/audio/test_music.py`: the Music 3 graph has text encode with
   caption/lyrics/seed/max_duration, and a fake worker round trip writes audio/music.wav + manifest.
2. Run `python -m pytest tests/audio/test_lyrics.py`: instrumental false with null lyrics drafts a
   deterministic chorus; music disabled is a clean no-op.
3. Run `python -m pytest tests/audio/test_dialogue.py`: dialogue lines map to the right shots and a
   missing track is recorded as dialogue_unavailable with a reason.
