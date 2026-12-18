@e12s02 @continuity
Feature: Cross-shot continuity — previous-frame dependency clips

  Scenario: SC-e12s02-P1-01 Continuity plan chains shots with continue_from
    Given a confirmed I2V brief
    When it is compiled with continuity previous-frame
    Then every shot after the first has continue_from set to the previous shot id and the plan is deterministic

  Scenario: SC-e12s02-P1-02 Continuity is rejected for reference-to-video and invalid values
    Given a brief using minimax-h3-reference-to-video or an unknown continuity value
    When compilation runs with continuity previous-frame
    Then it raises PlanError instead of silently ignoring the option

  Scenario: SC-e12s02-P1-03 Runner extracts the dependency clip last frame and uploads it as first frame
    Given a continuity plan where s02 continues from s01 and s01 is rendered
    When s02 is shot
    Then the final frame of s01 is extracted to continuity.png, uploaded instead of the still, and conditioning provenance is recorded

  Scenario: SC-e12s02-P1-04 Missing dependency clip fails closed before any upload or submit
    Given a continuity plan where s02 depends on s01 but s01 has no clip
    When s02 is shot
    Then ShootError names the missing s01 dependency and no worker submit happens
