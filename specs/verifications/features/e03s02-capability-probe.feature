@e03s02 @worker
Feature: The capability probe proves the worker has the required nodes and model files

  Scenario: SC-e03s02-P1-01 Fixture object_info yields a complete snapshot
    Given the recorded cruisah object_info fixture
    When the capability probe runs
    Then every required MiniMax H3 and Music 3 node is present and model choices are recorded

  Scenario: SC-e03s02-P1-02 A missing required node fails naming it
    Given a fixture object_info without MiniMaxH3ImageToVideo
    When the capability probe runs
    Then CapabilityError names MiniMaxH3ImageToVideo

  Scenario: SC-e03s02-P1-03 An empty model choice fails naming the field
    Given a fixture where the clip combo list is empty
    When the capability probe runs
    Then CapabilityError names the node and the clip field

  Scenario: SC-e03s02-P2-01 doctor --live --write stores the snapshot at the given path
    Given reachable cruisah ComfyUI
    When doctor --live --write .cache/capabilities.json runs
    Then the snapshot file exists with version, GPU, VRAM and node presence

  Scenario: SC-e03s02-P2-02 jix-omen unreachable is a warning
    Given jix-omen does not answer
    When doctor --live runs
    Then jix-omen is reported as a warning and the exit code stays 0
