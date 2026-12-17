@e08s01 @status
Feature: Movie workspace status report

  Scenario: SC-e08s01-P1-01 Shot states advance with workspace artifacts
    Given a movie workspace with a plan and its storyboard manifest
    When the status report is built
    Then each shot reports planned, stilled, rendered, qa_passed or assembled from the artifacts

  Scenario: SC-e08s01-P1-02 A failed QA verdict is never reported as passed
    Given a shot whose shot.json status is qa_failed
    When the status report is built
    Then the shot state is rendered and the QA fail reason is recorded in notes

  Scenario: SC-e08s01-P1-03 The status CLI lists every shot in plan order
    Given a movie workspace directory
    When python -m minimax_movies status runs on it
    Then one line per shot shows its state and --json returns the structured report

  Scenario: SC-e08s01-P2-01 A partial assemble marks only the included shots
    Given a final manifest written by assemble --allow-partial
    When the status report is built
    Then only the shots listed in the final manifest are assembled

  Scenario: SC-e08s01-P2-02 A workspace without a plan fails closed
    Given a directory with no plan.yaml
    When the status CLI runs on it
    Then the command exits 1 and names the missing plan.yaml
