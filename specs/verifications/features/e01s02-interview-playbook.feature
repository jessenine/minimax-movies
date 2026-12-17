@e01s02 @interview
Feature: The agent runs the interview conversationally from the playbook

  Scenario: SC-e01s02-P2-01 Every required slot is covered by the playbook
    Given specs/product/INTERVIEW_QUESTION_BANK.yaml and docs/INTERVIEW_PLAYBOOK.md
    When the guard test compares required slot ids with the playbook text
    Then no required slot is missing from the playbook

  Scenario: SC-e01s02-P2-02 Agent entrypoints route a movie idea to the playbook
    Given AGENTS.md and CLAUDE.md
    When the guard test looks for the playbook reference in the movie loop
    Then AGENTS.md names docs/INTERVIEW_PLAYBOOK.md as the mandatory first step

  Scenario: SC-e01s02-P2-03 The example brief lists only optional defaulted slots
    Given examples/briefs/tiny-robot.yaml and the question bank
    When the provenance test reads confirmation.answered_by_default
    Then every listed key exists in the bank and is marked required false
