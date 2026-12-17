@e06s01 @assemble
Feature: Done shots are assembled into a playable final cut proven by ffprobe

  Scenario: SC-e06s01-P1-01 Shots are normalized and concatenated in plan order
    Given a movie whose shots are all done and clips of matching size
    When assemble runs
    Then final/<slug>.mp4 exists with shots in plan order at the plan width, height and fps

  Scenario: SC-e06s01-P1-02 An unfinished shot refuses assembly
    Given a movie with one shot not done
    When assemble runs without --allow-partial
    Then it exits non-zero naming the unfinished shot

  Scenario: SC-e06s01-P1-03 Title card is prepended and recorded
    Given deliverable.title_cards true
    When assemble runs
    Then the title card is held about 1.5 seconds and its duration is recorded in the manifest

  Scenario: SC-e06s01-P1-04 Required audio missing fails unless --no-music
    Given the brief requires sound and audio/music.wav is missing
    When assemble runs
    Then it fails naming audio/music.wav unless --no-music is passed

  Scenario: SC-e06s01-P1-05 The ffprobe gate proves duration and streams
    Given the assembled final cut
    When the ffprobe gate runs
    Then container is mp4, a video stream exists, audio exists when required and duration matches the plan plus cards within 0.5 seconds

  Scenario: SC-e06s01-P2-01 Subtitles are written in shot order
    Given deliverable.subtitles true and dialogue lines exist
    When assemble runs
    Then final/<slug>.srt contains one cue per dialogue line in shot order
