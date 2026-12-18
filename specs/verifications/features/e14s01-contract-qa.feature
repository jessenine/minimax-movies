@e14s01 @semantic-qa
Feature: Scene contracts and evidence-based contract QA

  Scenario: SC-e14s01-P1-01 Plan attaches validated scene contracts and requirements
    Given a confirmed brief with story.shot_contracts for s02
    When compile_plan runs
    Then s02 carries a validated contract and requirements cover characters, states, events and forbidden items

  Scenario: SC-e14s01-P1-02 Malformed or unknown contracts fail closed
    Given a contract with an unknown shot id, unknown key, bad count or no requirements
    When brief check or plan runs
    Then the pipeline reports the error instead of ignoring the contract

  Scenario: SC-e14s01-P1-03 Contract QA runs blind observation then contract comparison
    Given a shot with a contract and a contact sheet
    When contract QA runs on the local vision chain
    Then pass 1 has no prompt/action/contract and pass 2 checks every requirement with evidence

  Scenario: SC-e14s01-P1-04 Fail or uncertain checks reject the shot and backends fall back
    Given a contract check returns fail/uncertain or malformed JSON
    When contract QA runs
    Then the shot verdict is fail or the next backend is tried and all failures raise QaUnavailable

  Scenario: SC-e14s01-P1-05 Runner records contract checks in shot.json
    Given a contract shot rendered natively with QA enabled
    When the contract QA passes
    Then shot.json records the checks and backend, while non-contract shots keep legacy qa-v1
