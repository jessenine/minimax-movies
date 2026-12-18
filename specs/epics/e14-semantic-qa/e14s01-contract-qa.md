# e14s01 — Scene contracts and evidence-based contract QA

Epic: e14 (Semantic shot acceptance and delivery hygiene)
Risk: P1

## Story

As the director, I want each shot to carry a machine-readable scene contract and the shot QA judge
to observe the clip blindly before comparing it against that contract, so an attractive clip that
performs the wrong action cannot pass as a successful shot.

## Acceptance criteria

1. A brief may define `story.shot_contracts` keyed by shot id (`s01`, `s02`, ...). Each contract
   accepts only `characters` (`name`, `count`, optional `appearance`), `start_state`, `end_state`,
   `required_events` and `forbidden`; malformed contracts or unknown shot ids fail closed in
   `brief check` / `plan`.
2. `compile_plan` validates each contract and attaches it as `shots[i].contract`; deterministic
   `contract_requirements(contract)` expands it into explicit requirement strings (character
   counts/appearance, start/end state values, required events, forbidden items).
3. Contract QA (`qa-contract-v1`) runs two passes on the contact sheet using the local vision
   backend chain: a blind observation prompt containing no shot prompt/action/contract, then a
   contract comparison prompt with the observation and requirements. The reply is strict JSON;
   every requirement must appear once with a non-empty timestamped evidence string.
4. Any `fail` or `uncertain` check rejects the shot; only all-`pass` checks accept it. Evidence
   checks are recorded in `shot.json` QA attempts. Backend/parse failures fall back through the
   chain and raise `QaUnavailable` if all backends fail.
5. The shoot runner uses contract QA when a shot has a contract, while shots without a contract
   keep legacy `qa-v1` behavior and explicit injected `qa_judge` still takes precedence.

## Notes

`character count = 0` is allowed to express absence. All contract requirements are critical in
this slice; optional non-critical checks can be added later without weakening fail-closed grading.

## Verification Script

1. Run `python -m pytest tests/plan/test_contracts.py tests/qa/test_semantic_contract.py tests/shoot/test_native_backend.py`.
