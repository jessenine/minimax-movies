# EXCEPTIONS.md — approved gate exceptions

Every exception names the gate, the reason, the owner and the expiry. An exception without an
expiry is invalid. Re-review at expiry; do not silently extend.

| Gate | Scope | Reason | Owner | Expires |
| --- | --- | --- | --- | --- |
| audit-compliance | specs/verifications/features | Feature files are authored ahead of implementation (planning-first). Dry-run gate passes; live step execution is not wired yet. | project owner | 2026-12-31 |
| python -m pytest | repository | No tests exist until e01s01 lands; the planning spine is verified by the specs gates. Remove this exception when e01s01 turns green. | project owner | 2026-12-31 |

## Standing decisions that are not exceptions

- `validate-doctrine` may exit non-zero on this consumer project (it expects `skills/`). Treated as
  advisory; it is not part of this repo's gate chain.
- Story `verify:` commands reference test files that do not exist until the story is implemented.
  This is the red phase of TDD, not a failing gate.
- The `-m live` tasks require cruisah (and optionally the vision lanes) to be reachable; they are
  skipped by default and are never part of the offline unit-test gate.
