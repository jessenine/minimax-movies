@e17s01 @delivery-framing
Feature: Exact-aspect delivery resolution, letterbox framing and ffprobe resolution gate

  Scenario: SC-e17s01-P1-01 Plan exposes render and exact-aspect delivery resolutions
    Given a brief requesting 1280x720 16:9
    When compile_plan runs
    Then format.resolution is 1280x704 and format.delivery_resolution is 1280x720

  Scenario: SC-e17s01-P1-02 Assembly letterboxes clips and cards to the delivery frame
    Given a movie plan with delivery_resolution 1280x720
    When assemble_movie runs
    Then normalize scale/pad filters target 1280x720, cards use 1280x720 and manifest framing records the delivery frame

  Scenario: SC-e17s01-P1-03 Legacy plan without delivery_resolution still delivers 16:9
    Given an old plan without format.delivery_resolution
    When assemble_movie runs
    Then assembly derives 1280x720 from the aspect ratio and render resolution

  Scenario: SC-e17s01-P1-04 Off-aspect probe result or mismatched delivery resolution fails closed
    Given a probe result or plan delivery_resolution that is not exact 16:9
    When assemble_movie runs
    Then AssembleError names expected and actual frame sizes and no final MP4 remains
