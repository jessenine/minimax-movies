# e21s02 - Reference-versus-output visual QA with timestamped discrepancy evidence

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. qa.reference (reference-qa-v1) builds a reference sheet from ingested character/style images and supplied footage frames plus a timestamped generated-frame sheet. Strict JSON requires verdict, seven 0-10 category scores and category/timestamp/evidence for every discrepancy; low scores fail closed and reports go to shots/<id>/reference_qa.json.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/qa/test_reference_motion_emotion.py -k reference`

