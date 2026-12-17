# e01s01 — Interview engine and brief contract

Epic: e01 (Movie interview and brief)
Risk: P1

## Story

As the person describing a movie, I want the project to ask only what the render pipeline needs,
in short batches, with a proposed default for every answer, so that I end the interview with a
confirmed brief whose shape is identical every time.

## Acceptance criteria

1. `specs/product/INTERVIEW_QUESTION_BANK.yaml` is the single source of questions. The loader
   rejects duplicate slot ids, missing `key`/`why`/`required`/`type`, and keeps section order.
2. `python -m minimax_movies interview next <brief>` prints at most 3 unanswered slots whose
   `ask_when` is satisfied, required slots before optional ones, each with its proposed default.
3. `python -m minimax_movies interview answer <brief> <slot-id> <value>` records the value with
   provenance (`source: user` or `source: default`) and leaves other answers untouched.
4. `python -m minimax_movies brief check <brief>` exits 0 only when every required slot is set,
   every key is known to the bank/template, `schema_version` is 1, and
   `confirmation.confirmed_by_user` is true. Otherwise it lists every gap by dotted key and exits
   non-zero.
5. `python -m minimax_movies interview summary <brief>` prints the creative-contract echo: key
   facts per section plus every defaulted slot labelled.
6. `examples/briefs/tiny-robot.yaml` passes the gate.

## Notes

The engine is pure (no network, no subprocess): question selection and validation are functions
over the bank and the brief dict. The CLI is a thin wrapper that writes YAML to
`movies/<slug>/brief.yaml` with stable ordering.

## Verification Script

1. Create a movie folder and copy `specs/templates/brief.template.yaml` to `movies/demo/brief.yaml`.
2. Run `python -m minimax_movies interview next movies/demo/brief.yaml`: at most three questions,
   required first, each showing its proposed default.
3. Run `python -m minimax_movies interview answer movies/demo/brief.yaml movie.title "Arrival"`:
   only that key changes.
4. Run `python -m minimax_movies brief check movies/demo/brief.yaml`: exits non-zero and names
   every unfilled required key.
5. Run `python -m minimax_movies brief check examples/briefs/tiny-robot.yaml`: exits 0.
