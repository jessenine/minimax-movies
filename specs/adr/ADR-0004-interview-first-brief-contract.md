# ADR-0004 — Interview first: the confirmed brief is the render contract

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

A diffusion render is expensive (minutes per shot, limited VRAM) and prompt-sensitive. A vague idea
("a movie about a lonely robot") leaves dozens of decisions that change every prompt: genre, look,
characters and their fixed visual anchors, dialogue, music, runtime, format, deliverable. One
question the pipeline cannot get wrong is "what does the user actually want?" — guessing silently
is how a movie gets rendered that nobody asked for; asking everything up front is a questionnaire.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| One-shot "generate the movie from a prompt" | Fast | Guesses look, runtime, characters; unviewable prompt errors |
| Fixed long questionnaire | Complete | Tedious, asks about things the pipeline may not need |
| Adaptive interview with defaults + contract echo | Short, explicit, auditable | Needs a question bank and a confirmation gate |

## Decision

Every movie begins with an interview driven by `specs/product/INTERVIEW_QUESTION_BANK.yaml` and
`docs/INTERVIEW_PLAYBOOK.md`: at most 3 questions per batch, required slots first, always a default
derived from the user's idea, and each slot names the render stage that consumes it. The output is
`movies/<slug>/brief.yaml` with `schema_version`. Nothing is planned or rendered until the creative
contract is echoed, defaulted slots are labelled, and the user confirms in plain words
(`confirmation.confirmed_by_user: true`). `brief check` fails when a required slot is missing or an
unknown key is present.

## Consequences

- Positive: the brief is auditable, resumable and re-runnable; `/plan` is a pure function of it.
- Negative: an extra conversational step before any render; the question bank must be maintained as
  the pipeline learns about new inputs.
- Guardrail: any new pipeline input gets a slot (with a `why`) or is not asked. A required slot
  without a consumer is a bug in the bank.
