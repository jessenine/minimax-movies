@e04s01 @storyboard
Feature: One keyframe still per shot before any motion is rendered

  Scenario: SC-e04s01-P1-01 A still prompt includes look and character anchors
    Given a plan shot referencing character Pip
    When the still prompt builder runs
    Then the prompt contains look.style, look.setting and every appearance anchor of Pip

  Scenario: SC-e04s01-P1-02 Stills are written and a manifest records provenance
    Given a movie plan and a fake ComfyUI server
    When storyboard runs
    Then storyboard/<shot-id>.png exists for every shot and the manifest records prompt id, worker, seed and digest

  Scenario: SC-e04s01-P1-03 Completed stills are skipped on a rerun
    Given a movie whose storyboard manifest says done
    When storyboard runs again
    Then no new submit happens unless --force is passed

  Scenario: SC-e04s01-P1-04 A failed still download fails the run naming the shot
    Given a fake server that returns no image output for shot s02
    When storyboard runs
    Then it exits non-zero and the message names s02

  Scenario: SC-e04s01-P2-01 Source reference images are conditioned or recorded prompt-only
    Given a movie with ingested character reference images
    When storyboard runs
    Then the manifest either records image conditioning with the probed node or references_conditioning prompt-only
