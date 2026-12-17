# e01s03 — Source material intake from files and links

Epic: e01 (Movie interview and brief)
Risk: P1

## Story

As the user, I want to hand the studio my own images, voice samples and reference audio — as local
file paths or links — so the movie looks and sounds like what I have in mind, and every render reads
a reliable local copy instead of a fragile URL.

## Acceptance criteria

1. The interview accepts a local file path or an http(s) URL for these brief slots:
   `look.reference_files`, `characters[].reference_files`, `characters[].voice_sample`,
   `words.narration.voice_sample`, `sound.music.reference_audio`. The brief schema also carries the
   `sources` block produced by intake.
2. `python -m minimax_movies sources ingest <movie-dir>` walks those slots, copies local files or
   downloads http(s) URLs into `movies/<slug>/sources/<src-id>-<name>.<ext>`, identifies kind
   (image, audio, video, text) and writes `sources/manifest.json` entries with `id`, `role`,
   `character`, `origin`, `local`, `kind`, `sha256`, `size_bytes`, `status` and `reason`.
3. A missing local file, unreachable URL or unsupported type is recorded `status: unresolved` with
   a reason. While any user-supplied source is unresolved, `brief check` exits non-zero listing
   every unresolved origin; a source the user explicitly drops is recorded `dropped` and no longer
   blocks.
4. Idempotent and deterministic: ids are assigned in stable slot order; re-running intake with an
   unchanged file does not duplicate or re-download anything; a changed file is re-ingested and the
   manifest updated. Sources over 50 MB are ingested with a `large` note.
5. Anchor proposal: for a character with reference image(s) and anchors missing or set to
   `propose`, the intake helper asks the vision judge chain (ADR-0007: local DeepSeek 1214 first,
   then local Qwen4, then jix-omen Ollama) to read the first reference image and draft 3-4
   appearance anchors. The anchors the user confirms are written to the brief with provenance
   `derived-from-reference` and the backend name recorded; if every backend fails, `QaUnavailable`
   is raised and no anchors are invented.
6. Downstream stages resolve source files only through the local paths in `sources/manifest.json`;
   no remote URL is copied into `plan.yaml` or sent to a worker.

## Notes

Intake is the only place that touches the original path/URL. It uses stdlib urllib for downloads
with a timeout and a size cap, and sha256 to recognize unchanged files. The examples/briefs brief
has no sources so it keeps passing the gate.

## Verification Script

1. Run `python -m pytest tests/sources/test_source_schema.py`: every source slot accepts a path or
   an http(s) URL and the `sources` block validates.
2. Run `python -m pytest tests/sources/test_ingest.py`: a local image and a URL served by the test
   HTTP server land in `sources/` with sha256 and manifest entries; re-running changes nothing.
3. Run `python -m pytest tests/sources/test_unresolved_sources.py`: a missing file or unreachable
   URL blocks `brief check` and is listed; marking it dropped unblocks the brief.
4. Run `python -m pytest tests/sources/test_anchor_proposal.py`: a reference image yields proposed
   anchors through the injected vision chain; all backends failing raises QaUnavailable.
