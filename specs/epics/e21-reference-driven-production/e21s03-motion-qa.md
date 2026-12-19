# e21s03 - Motion-contract QA that rejects physical-constraint violations

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. qa.motion (motion-qa-v1) converts a shot motion contract into exact requirements, samples frames through the ending hold, and requires one pass/fail/uncertain check per requirement with timestamp and evidence. Failing/uncertain checks and missing requirements raise QaError; reports go to shots/<id>/motion_qa.json.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/qa/test_reference_motion_emotion.py -k motion`

