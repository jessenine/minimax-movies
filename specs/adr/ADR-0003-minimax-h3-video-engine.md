# ADR-0003 — MiniMax H3 (local native nodes) is the video engine; MiniMax Music 3 the music engine

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

cruisah's ComfyUI 0.49.0 exposes the native MiniMax H3 family. `/object_info` shows:
`MiniMaxH3ImageToVideo` (clip, vae, prompt, width, height, length), `MiniMaxH3ReferenceToVideo`
(clip, prompt, width, height, length, ref_image_size), `MiniMaxH3ContextWindows` (context_length,
context_overlap, fuse_method, freenoise, split_conds_to_windows), `MiniMaxH3AddGuide`,
`MiniMaxH3SigmaShift`, `EmptyMiniMaxH3LatentAV` (width, height, length), `MinimaxH3ImageNode`, and
for audio `MiniMaxMusic3TextEncode` + `EmptyMiniMaxMusic3LatentAudio`. The cloud variants
(`ComfyCloudMiniMaxH3*`, `MinimaxHailuo*`) are also registered but call paid APIs.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Local MiniMax H3 (image-to-video / reference-to-video + context windows) | Native latency-AV, image/reference conditioning, already installed, free | 12 GB VRAM bounds length; node schemas must be read from the live worker |
| AnimateDiff + SDXL motion path | Older, known | Weaker coherence, no native audio, separate motion models |
| Cloud video nodes (ComfyCloud / Hailuo / fal) | Longer/bigger output | Cost, external dependency, out of scope |

## Decision

Video shots are rendered with the local MiniMax H3 nodes on cruisah. Default engine is
`MiniMaxH3ImageToVideo` (storyboard still → clip); `MiniMaxH3ReferenceToVideo` is selected when the
brief asks for character reference anchoring. Every sequence goes through `MiniMaxH3ContextWindows`;
`length = duration_seconds × fps` is bounded by `render.max_shot_seconds` (default 8 s) because of
12 GB VRAM. Graph loaders take model file names from the capability probe, never from memory.
Music uses `MiniMaxMusic3TextEncode` → sampler → audio decode into `audio/music.wav`. Cloud nodes
are prohibited.

## Consequences

- Positive: fully local and free; one engine family for video and music; capability-probed graph
  inputs avoid hard-coded filenames.
- Negative: shots are short; long beats must be split by the planner; audio-visual sync relies on the
  H3 latent AV output where present and on the separately muxed music bed otherwise.
- Guardrail: the clip probe rejects a clip whose duration differs by more than one frame from
  `duration × fps`, or whose resolution is not the planned one.
