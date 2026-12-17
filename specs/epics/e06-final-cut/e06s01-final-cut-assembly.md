# e06s01 — Concatenate shots and mux audio into the final cut

Epic: e06 (Sound and final cut assembly)
Risk: P1

## Story

As the director, I want the finished shots assembled into one playable movie file that matches the
plan, so that I can watch and share the film rather than a folder of clips.

## Acceptance criteria

1. `python -m minimax_movies assemble <movie-dir>` reads `plan.yaml` and each
   `shots/<shot-id>/shot.json`. It refuses to run when any shot status is not done unless
   `--allow-partial` is explicit, and names the unfinished shots.
2. Each clip is normalized with ffmpeg to the plan width/height/fps and concatenated in plan order
   (the concat filter or concat demuxer after normalization — the ffmpeg args are recorded).
3. When `deliverable.title_cards` is true a title card (from `movie.title`, `look.palette`,
   `look.style`) is prepended and held about 1.5 s; when `deliverable.credits` is true a credits
   card is appended. The card duration is recorded in the manifest so the duration gate accounts
   for it.
4. Audio: when the brief requires sound (music enabled or dialogue present) the cut carries an
   audio stream from `audio/music.wav` (and dialogue tracks per shot); assembly fails naming the
   missing audio file unless `--no-music` is explicit.
5. `final/<slug>.mp4` and `final/manifest.json` are written; the manifest records ffmpeg args,
   the shot list, card durations, audio sources and the output sha256.
6. The ffprobe gate asserts container mp4, video stream present, audio stream present when
   required, and total duration within 0.5 s of `plan.total_duration_seconds` plus recorded card
   durations. Mismatch fails naming expected and actual.
7. When `deliverable.subtitles` is true and dialogue/narration exists, `final/<slug>.srt` is
   written next to the cut with one cue per dialogue line in shot order.

## Notes

ffmpeg and ffprobe are local executables (8.1.2 on Skadoosh) invoked with argument lists. Assembly
never uploads anything to the worker. `--allow-partial` is for reviewing a work-in-progress cut and
must be visible in the manifest.

## Verification Script

1. Run `python -m minimax_movies assemble movies/<slug>` on a movie with all shots done: `final/<slug>.mp4` appears.
2. Run `ffprobe -v error -print_format json -show_format -show_streams final/<slug>.mp4` (or the test
   fixture): video stream present, audio stream present, duration matches the plan plus cards.
3. Remove one shot's clip and re-run: assembly exits non-zero naming the unfinished shot.
4. Check `final/manifest.json`: ffmpeg args, cards, audio sources, output sha256.
