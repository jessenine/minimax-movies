@e05s01 @shoot
Feature: MiniMax H3 animates each approved still into a shot clip

  Scenario: SC-e05s01-P0-01 The golden H3 graph matches the plan shot
    Given a plan shot of 6 seconds at 24 fps and the capability snapshot
    When the H3 graph builder runs
    Then the graph has MiniMaxH3ImageToVideo with length 144, context windows, the still conditioning and the shot seed

  Scenario: SC-e05s01-P0-02 Reference-to-video uses ingested character images
    Given render.engine minimax-h3-reference-to-video and ingested character reference images
    When the H3 graph builder runs
    Then MiniMaxH3ReferenceToVideo receives the local source paths from sources/manifest.json

  Scenario: SC-e05s01-P0-03 A shot longer than the cap is rejected
    Given a plan shot longer than render.max_shot_seconds
    When the H3 graph builder runs
    Then it raises with an actionable message about splitting the shot

  Scenario: SC-e05s01-P1-01 Submit, poll, download and resume on the fake server
    Given a fake ComfyUI server and a movie plan
    When shoot runs
    Then shots/<shot-id>/clip.mp4 and shot.json exist and a rerun skips done shots

  Scenario: SC-e05s01-P1-02 A worker error is retried once and recorded
    Given a fake server that fails the first submit of a shot
    When shoot runs
    Then the shot succeeds on the retry and attempts is 2

  Scenario: SC-e05s01-P1-03 A short clip fails the ffprobe gate naming the shot
    Given a clip whose duration differs from duration x fps by more than one frame
    When the clip probe runs
    Then ClipProbeError names the shot, expected and actual

  Scenario: SC-e05s01-P1-04 Live one-shot render passes the probe
    Given reachable cruisah with MiniMax H3 nodes
    When the live H3 shot test runs
    Then one clip renders, downloads and passes ffprobe
