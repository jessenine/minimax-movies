# ADR-0008 — User-supplied source files and links are ingested into `sources/` before confirmation

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

The user can supply their own source material for a movie: mood/style images, character images,
voice samples, narrator voice samples, reference music — as local file paths or http(s) links. That
material shapes the look (style references, character likeness anchors), the render (reference
image conditioning for `MiniMaxH3ReferenceToVideo`, image conditioning for stills) and the audio
(VOICE casting, music reference). Remote links are fragile: they disappear, change content, or are
unreachable from the worker. The render must be reproducible and the brief must not claim a source
that cannot be read.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Ingest to `movies/<slug>/sources/` with manifest | Reproducible, offline, hashed, auditable, works with any worker | Copies/downloads files; needs a gate for unresolved sources |
| Render directly from the provided path/URL | No copy | Breaks when the link rots or the worker cannot see the local path |
| Describe sources only in text | Simplest | Loses actual likeness / voice / rhythm |

## Decision

Every source slot in the question bank (`look.reference_files`, `characters[].reference_files`,
`characters[].voice_sample`, `words.narration.voice_sample`, `sound.music.reference_audio`)
accepts a local file path or an http(s) URL. `python -m minimax_movies sources ingest <movie-dir>`
copies or downloads each into `movies/<slug>/sources/<src-id>-<slug>.<ext>` and writes
`sources/manifest.json` with `id`, `role`, `character`, `origin`, `local`, `kind`
(image/audio/video/text), `sha256`, `size_bytes` and `status` (`ingested` | `unresolved`). A missing
file, unreachable link, unsupported type or failed download is recorded `unresolved` with a reason
and **blocks `brief check`** until the user fixes it or explicitly drops it (an explicit drop is
recorded as `dropped`). Render stages read only the ingested local copy, never a URL. Reference
images are used as image conditioning where the probed worker nodes support it; when a character
has reference images and no anchors, the vision judge chain proposes anchors from the image for
the user to confirm. Voice samples are passed as casting references to whatever dialogue/TTS path
the worker exposes and otherwise kept as a recorded note.

## Consequences

- Positive: reproducible, offline rendering; sources are audited with hashes; the interview can
  use images to propose anchors.
- Negative: intake is an extra step before confirmation; large files take time/space in the
  workspace (gitignored); downloads depend on the box's network.
- Guardrail: if a source type becomes load-bearing (e.g. voice cloning), it gets its own capability
  probe and a `CapabilityError` when the worker lacks it — never a silent ignore.
