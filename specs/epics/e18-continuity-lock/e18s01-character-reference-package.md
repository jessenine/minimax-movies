# e18s01 — Character reference packages: views, proportions, forbidden anatomy and lock gate

Epic: e18 (Character reference locking and storyboard sequence continuity QA)
Risk: P1

## Story

As the director, I want a validated character reference package (proportions, forbidden anatomy,
required reference views and source-image digests) before any storyboard still is generated, so
character identity is locked before expensive motion renders rather than discovered broken in the
finished film.

## Acceptance criteria

1. Brief schema accepts optional per-character `proportions` (non-empty string),
   `forbidden_anatomy` (non-empty list of non-empty strings) and `required_views` (non-empty list
   of strings); malformed values produce brief gaps naming the character/field. The template and
   example brief document the fields.
2. `minimax_movies/characters/reference.py` classifies reference image filenames into canonical
   views (`front`, `side`, `back`, `three_quarter`, `detail`) plus `unclassified`, and builds a
   deterministic package per character containing description, appearance anchors, proportions
   (explicit or description fallback with source), forbidden anatomy (explicit plus shot-contract
   forbiddens), required/present/missing views, reference image paths + actual sha256/size/view,
   ready flag and exact gaps.
3. The package validates every ingested `character_ref` source for the character: missing/empty
   file, non-image kind, absent or mismatching manifest sha256, unresolved sources, unclassified
   view filenames and missing required views are gaps; ready is true only when there are no gaps.
4. `build_character_packages(movie_dir)` writes `references/packages.json` atomically including
   `file: references/packages.json`. `require_ready_packages(movie_dir)` raises
   `CharacterLockError` with gaps and file when not ready.
5. CLI `python -m minimax_movies references <movie>` builds the package, prints each gap and exits
   1 when not ready, or prints `references check: ok (<characters>) -> references/packages.json`
   and exits 0 when ready.
6. Storyboard still prompts include explicit character-proportion clauses in the positive prompt
   and forbidden-anatomy terms appended to the negative prompt for referenced characters.

## Verification Script

1. Run `python -m pytest tests/characters/test_reference_package.py tests/storyboard/test_continuity_lock.py`.
2. Live fail-closed proof: `python -m minimax_movies references movies/tiny-robot-mars` exits 1
   naming missing forbidden anatomy and missing front/side reference views, writing the package
   with gaps and no render attempted (recorded in `E18_VERIFY_2026-12-18.md`).
