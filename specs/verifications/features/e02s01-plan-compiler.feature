@e02s01 @plan
Feature: A confirmed brief compiles deterministically into a shot plan

  Scenario: SC-e02s01-P1-01 The example brief compiles within the runtime
    Given examples/briefs/tiny-robot.yaml
    When the plan compiler runs
    Then shot durations sum to 30 seconds within 1 second and no shot exceeds 8 seconds

  Scenario: SC-e02s01-P1-02 Compiling twice is byte-identical
    Given the same confirmed brief and seed
    When the plan compiler runs twice
    Then plan.yaml is byte-identical between runs and brief_digest is recorded

  Scenario: SC-e02s01-P1-03 Every shot is a standalone render instruction
    Given a compiled plan
    When a shot is inspected
    Then it has id, order, duration_seconds, prompt, motion, camera, references, audio, music_cue, engine, width, height, fps and seed

  Scenario: SC-e02s01-P1-04 An unknown character reference fails naming the shot
    Given a brief whose shot references a character not defined in characters
    When the plan compiler runs
    Then PlanError is raised naming the shot

  Scenario: SC-e02s01-P2-01 plan.md is a readable storyboard script
    Given a compiled plan
    When plan.md is rendered
    Then it has a header with title, runtime, format and engine and one block per shot
