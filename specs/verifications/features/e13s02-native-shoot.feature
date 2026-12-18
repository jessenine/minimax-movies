@e13s02 @native-backend
Feature: Shoot runner native backend integration with conditioning and QA

  Scenario: SC-e13s02-P1-01 Native shoot writes clip and shot.json with worker and conditioning provenance
    Given a movie workspace with storyboard stills and a native shot worker
    When run_shots runs with client None and a fake native renderer
    Then each clip is written, shot.json worker is mac-studio, and continuity shots pass continuity.png as first frame with conditioning provenance

  Scenario: SC-e13s02-P1-02 Native shoot fails closed before render when input is missing
    Given a missing storyboard still or continuity dependency
    When run_shots runs natively
    Then ShootError is raised before any native render call

  Scenario: SC-e13s02-P1-03 Native shoot preserves retries trim QA and legacy ComfyUI
    Given native retries or QA mode and an explicit ComfyUI client
    When run_shots executes
    Then retries, trim, QA verdict/retry and legacy ComfyUI behavior match the existing contract

  Scenario: SC-e13s02-P1-04 CLI chooses native worker unless URL override is given
    Given worker_policy.shot_worker kind h3-metal
    When the shoot command is invoked without and with --url
    Then default uses native client None and --url explicitly uses ComfyClient
