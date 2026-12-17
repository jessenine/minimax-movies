@e05s02 @qa
Feature: Every clip is QA-judged against the shot intent and retried within a budget

  Scenario: SC-e05s02-P1-01 Five frames tile into a QA contact sheet
    Given a rendered clip
    When the QA contact sheet step runs
    Then shots/<shot-id>/qa-contact-sheet.png exists and holds five frames

  Scenario: SC-e05s02-P1-02 The judge tries local DeepSeek 1214 before Qwen4 and jix-omen
    Given the vision_qa.backends chain in config/workers.yaml
    When the judge runs with an injected first backend response and no errors
    Then local-deepseek-1214 answers and the backend is recorded

  Scenario: SC-e05s02-P1-03 A failing backend moves down the chain
    Given the first backend returns an error and the second returns a pass verdict
    When the judge runs
    Then local-qwen4 answers and the attempt list records both backends

  Scenario: SC-e05s02-P1-04 Requests carry at most 4 images and generous max_tokens
    Given the judge builds a request for a contact sheet
    When the request body is inspected
    Then it has at most 4 images and max_tokens of at least 1500 for reasoning lanes

  Scenario: SC-e05s02-P1-05 An unparseable reply moves to the next backend
    Given the first backend returns prose instead of the verdict JSON
    When the judge runs
    Then the next backend is tried and the prose is not recorded as a pass

  Scenario: SC-e05s02-P1-06 All backends down yields qa_unavailable not a pass
    Given every backend fails
    When the judge runs
    Then QaUnavailable lists the attempted backends and shot status is qa_unavailable

  Scenario: SC-e05s02-P1-07 Polished mode retries up to three takes with new seeds
    Given deliverable.quality_mode polished and a failing verdict
    When the retry policy runs
    Then up to three takes are recorded with distinct seeds and every verdict stays in shot.json
