# e21s01 - Motion and region contracts in brief, plan, storyboard and H3 prompts

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. story.motion_contracts validates character_type, motion_constraints, ending stop/hold and region allowed_motion/deformation/preserve flags. compile_plan attaches the normalized contract and appends deterministic constraint language to shot prompt/motion; build_still_prompt includes it. Invalid keys/values fail brief and plan checks.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/plan/test_motion_finishing.py`

