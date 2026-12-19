# e21s04 - Deterministic post-production camera push, freeze and vintage TV finishing presets

Epic: e21. Risk: P1.

## Story

Epic: e21. Risk: P1. finishing validates render.finishing (detail resolution, saturation/contrast/black level, chroma offset/softness, noise, vignette, camera push crop-scale, freeze trim/tpad). normalize_clip_args appends the deterministic filter chain after exact delivery scale/pad/fps; assembly records finishing and applies it to every shot.

## Acceptance criteria

1. Valid brief/plan/clip configuration is accepted and produces deterministic versioned output.
2. Malformed configuration, missing evidence, failed checks or unavailable backends fail closed with an explicit error.
3. Reports/records carry status, backend or contract evidence, and pass criterion for downstream gates.
4. Existing pipeline behavior remains unchanged when the new optional fields/commands are not used.

## Verification Script

`python -m pytest tests/assemble/test_finishing.py`

