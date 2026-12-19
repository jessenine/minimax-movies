# e18s02 — Storyboard sequence continuity QA across adjacent stills

Epic: e18 (Character reference locking and storyboard sequence continuity QA)
Risk: P1

## Story

As the director, I want every adjacent storyboard still pair checked for character consistency,
forbidden anatomy, contract state continuity and setting/palette/lighting continuity before motion
rendering, with strict JSON evidence and fail-closed behavior.

## Acceptance criteria

1. `qa/sequence.py` builds deterministic pair requirements from the plan/brief: characters
   referenced in both shots must keep design/proportions/appearance anchors; locked forbidden
   anatomy must be absent; overlapping shot-contract end_state/start_state keys must chain; shots
   with contracts but no overlapping state keys must show no unexplained state reset; setting,
   palette and lighting must remain consistent.
2. `build_pair_prompt` includes the two shot actions, contracts, character locks and requirement
   list and demands strict JSON with exactly one check per requirement (`pass|fail|uncertain` plus
   non-empty evidence); parse rejects malformed JSON, pair mismatch, unknown/duplicate/missing
   checks or empty evidence.
3. `run_sequence_qa(movie_dir, judge=...)` verifies every storyboard/<shot>.png exists and is
   non-empty (else `StoryboardError` naming the shot), compares every adjacent pair, writes
   `storyboard/sequence_report.json` atomically with status/pairs/failures/backends, and returns
   the report.
4. Any fail, uncertain, malformed judge reply or `QaUnavailable` fails the sequence: the report is
   written with status failed and failures naming pair/requirement/evidence; default
   `raise_on_fail=True` raises `QaError`, while `raise_on_fail=False` returns the failed report.
5. `storyboard --continuity-lock` requires a ready character package before any worker probe or
   render (preflight `CharacterLockError`, no prompt graphs submitted), then runs sequence QA after
   stills/contact sheet, records `character_lock` and `sequence_qa` sections in
   `storyboard/manifest.json`, writes the manifest even on sequence failure, and raises `QaError`
   on failed sequence QA.

## Verification Script

1. Run `python -m pytest tests/qa/test_sequence.py tests/storyboard/test_continuity_lock.py`.
2. Test proof exercises passing, failing, uncertain, malformed and unavailable judge paths, plus
   preflight rejection before any render and manifest/report evidence on failure; live sequence
   QA was not run because the legacy movie has no ready reference package (recorded in
   `E18_VERIFY_2026-12-18.md`).
