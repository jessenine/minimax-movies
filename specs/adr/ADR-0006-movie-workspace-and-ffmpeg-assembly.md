# ADR-0006 — Movies live in `movies/<slug>/`; ffmpeg assembles the cut

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

A movie is many artifacts (brief, plan, stills, clips, audio, cut). They are large binaries that
must not be committed and must not scatter into the `Y:` root (root convention: only project
directories there). ComfyUI can combine frames with `VHS_VideoCombine`, but final assembly also
needs normalization, title cards, audio mixing, subtitle burn-in and probing. ffmpeg 8.1.2 is
installed locally on Skadoosh.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| `movies/<slug>/` workspace + local ffmpeg assembly | Self-contained per movie; resumable manifests; ffmpeg is precise and probeable; nothing committed | Two-step: worker renders clips, local box cuts |
| ComfyUI VHS_VideoCombine for the whole cut | One place | Hard to mix audio levels/title cards, re-uploads every clip, awkward resume |
| Commit media into repo | Simple path | Bloats git, violates Y: root/artefact conventions |

## Decision

Every movie is a workspace `movies/<slug>/` (gitignored): `brief.yaml`, `plan.yaml` + `plan.md`,
`capabilities.json`, `storyboard/`, `shots/<shot>/`, `audio/`, `final/<slug>.mp4` +
`manifest.json`. Stages record input digests, worker, prompt id, seed and artifact paths in
manifests so any stage can skip completed work (`--force` reruns). Assembly runs locally with
ffmpeg (normalize → concat → optional title/credits cards → audio mux) and is gated by ffprobe:
container mp4, total duration within 0.5 s of the plan sum, video stream present, audio stream
present when the brief requires sound. Assembly refuses to run when a shot is not `done` unless
`--allow-partial` is explicit.

## Consequences

- Positive: movie artefacts stay inside the project, are reproducible and never committed; resume
  is file-driven; the cut is probeable JSON, not a hope.
- Negative: downloads cross the network; ffmpeg arguments need their own tests.
- Guardrail: nothing is written outside `movies/<slug>/` and `.cache/`; temp work goes to
  `Y:\tmp\<purpose>\` and is deleted in the same task.
