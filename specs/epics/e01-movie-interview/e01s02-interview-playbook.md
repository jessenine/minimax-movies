# e01s02 — Interview playbook and example brief

Epic: e01 (Movie interview and brief)
Risk: P2

## Story

As the user, when I describe a movie, I want the agent to run the interview conversationally from
the question bank, echo a compact creative contract and record my confirmation, so that the brief
is mine before a single frame is rendered.

## Acceptance criteria

1. `docs/INTERVIEW_PLAYBOOK.md` defines the phases: seed, story, format, look, characters, words,
   sound, deliverable/render, echo and lock — with the 3-question batch rule and the requirement to
   propose a default for every slot.
2. The playbook names every section of the question bank and maps each section to the render stage
   that consumes it (slot-to-stage table).
3. `AGENTS.md` links the playbook as the mandatory first step for any movie idea, and `CLAUDE.md`
   routing lists it.
4. A pytest guard asserts: every required slot id in the bank is mentioned by the playbook,
   `AGENTS.md` references `docs/INTERVIEW_PLAYBOOK.md`, and every key in
   `examples/briefs/tiny-robot.yaml` `confirmation.answered_by_default` exists in the bank and is
   marked optional there.
5. The example brief is labelled as the output of one interview session and passes `brief check`.

## Notes

The playbook is prose the agent follows; the guard test keeps it from drifting away from the bank
when slots are added. The example brief doubles as the fixture for the plan compiler (e02s01).

## Verification Script

1. Read `docs/INTERVIEW_PLAYBOOK.md`: the eight phases, the batching rule, the echo template and
   the slot-to-stage table are present.
2. Open `AGENTS.md` and confirm the movie loop step 2 points at the playbook and the question bank.
3. Run `python -m pytest tests/interview/test_playbook_refs.py`.
4. Run `python -m pytest tests/interview/test_example_brief_provenance.py`.
