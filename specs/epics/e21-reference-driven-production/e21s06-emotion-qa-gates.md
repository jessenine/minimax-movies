# e21s06 - Blind emotional-progression QA and assembly QA-gate enforcement

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. story.emotional_curve validates sorted 0..1 cheerfulness/unease targets. qa.emotion (emotion-qa-v1) samples windows blindly without showing targets, requires exact window boundaries and scores, and fails when deltas exceed tolerance. render.qa_gates references reference/motion/emotion/voice reports; assembly refuses to cut when a configured gate report is missing or failed.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/qa/test_reference_motion_emotion.py -k emotion`

