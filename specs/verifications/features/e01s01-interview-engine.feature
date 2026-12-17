@e01s01 @interview
Feature: Interview engine asks only what the render pipeline needs
  The question bank drives an adaptive interview and a versioned brief gate.

  Scenario: SC-e01s01-P1-01 Required slots are asked before optional ones
    Given a movie brief with no answers and the question bank
    When the interview asks for the next questions
    Then at most three questions are returned and the first one is required

  Scenario: SC-e01s01-P1-02 An answer is recorded with its provenance
    Given a movie brief for the example movie
    When the user answers movie.title with "The Last Garden"
    Then movie.title equals "The Last Garden" and its source is user

  Scenario: SC-e01s01-P1-03 An unconfirmed brief fails the brief gate
    Given a brief whose required slots are filled but confirmation.confirmed_by_user is false
    When brief check runs
    Then it exits non-zero and names confirmation.confirmed_by_user

  Scenario: SC-e01s01-P1-04 An unknown key is rejected
    Given a brief containing a key that is not in the question bank or template
    When brief check runs
    Then it exits non-zero and names the unknown key

  Scenario: SC-e01s01-P2-01 The example brief passes the gate
    Given examples/briefs/tiny-robot.yaml
    When brief check runs
    Then it exits 0
