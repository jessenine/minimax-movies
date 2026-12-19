@e18s02 @storyboard-sequence-qa
Feature: Storyboard sequence continuity QA across adjacent stills

  Scenario: SC-e18s02-P1-01 Pair requirements cover character lock, forbidden anatomy, state and look
    Given adjacent plan shots with contracts and locked characters
    When build_pair_prompt runs
    Then requirements cover character consistency, forbidden anatomy, end-to-start state continuity and setting/palette/lighting continuity

  Scenario: SC-e18s02-P1-02 Passing sequence QA writes passed report
    Given every adjacent still pair judged pass with evidence for each requirement
    When run_sequence_qa runs
    Then storyboard/sequence_report.json records status passed, pairs and backend

  Scenario: SC-e18s02-P1-03 Fail, uncertain, malformed or unavailable judge fails closed
    Given a judge returning fail/uncertain, malformed JSON, missing checks or QaUnavailable
    When run_sequence_qa runs
    Then QaError is raised and the failed report names the pair and failures

  Scenario: SC-e18s02-P1-04 Missing still fails naming shot and locked storyboard records sequence status
    Given a missing storyboard still or storyboard --continuity-lock with a judge result
    When sequence QA/storyboard runs
    Then missing stills raise StoryboardError naming the shot and manifest sequence_qa plus report record status, with failed status raising QaError
