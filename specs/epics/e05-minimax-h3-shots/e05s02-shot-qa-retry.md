# e05s02 — Shot QA and bounded retry

Epic: e05 (MiniMax H3 shot render and QA)
Risk: P1

## Story

As the director, I want every rendered shot checked against what the plan asked for, and a failed
take retried within a bounded budget, so that a bad clip is caught before it reaches the cut.

## Acceptance criteria

1. For each clip, five frames are sampled with ffmpeg and tiled into
   `shots/<shot-id>/qa-contact-sheet.png`.
2. The vision judge sends the contact sheet and the shot intent (prompt + expected action) to the
   backend chain configured in `config/workers.yaml` `vision_qa.backends`: local DeepSeek 1214
   lane first (`http://192.168.1.200:8000/v1`, model `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2`),
   then local Qwen4 (`http://192.168.1.251:8888/v1`, model `Qwen4-35B-A3B`), then jix-omen Ollama
   (`http://192.168.1.215:11434`, `qwen2.5vl:7b`). Requests carry at most 4 images and a generous
   `max_tokens` (>= 1500) for the reasoning lanes; the verdict is read from `content`, never from
   reasoning fields.
3. The verdict is strict JSON `{"verdict": "pass" | "fail", "reason": "..."}`. A reply that is not
   parseable, or a backend that errors, moves to the next backend in the chain and is recorded.
4. If every backend is unavailable, the shot status becomes `qa_unavailable`, the attempted
   backends are recorded, and the run exits non-zero only when `--qa-strict` is passed; the shot is
   never marked as passed.
5. Retry policy: `deliverable.quality_mode` draft = 1 take, polished = up to 3 takes; a retry uses
   the next seed (base seed + attempt x 1000) and is recorded; a pass ends retries; every attempt
   and verdict stays in `shot.json`.
6. `python -m minimax_movies shoot <movie-dir> --qa` runs QA after each download and applies the
   retry policy.

## Notes

The judge prompt is fixed and versioned in the module so verdicts are comparable across shots. The
QA stage never edits a clip; it only records verdicts and decides whether to ask the shoot runner
for another take.

## Verification Script

1. Run `python -m pytest tests/qa/test_contact_sheet.py`: five frames are sampled from a synthetic
   clip and tiled into a contact sheet.
2. Run `python -m pytest tests/qa/test_vision_judge.py`: the judge sends at most 4 images, tries
   DeepSeek 1214 then Qwen4 then jix-omen on failure, and parses the strict JSON verdict.
3. Run `python -m pytest tests/qa/test_retry_policy.py`: draft takes 1 attempt, polished retries up
   to 3 with new seeds, and an unavailable judge leaves status `qa_unavailable`.
4. Run `python -m pytest -m live tests/live/test_vision_judge.py`: a real contact sheet gets a
   pass/fail verdict from the DeepSeek 1214 lane (or Qwen4 if the lane is down).
