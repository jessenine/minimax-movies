@e06s02 @audio
Feature: Music bed and dialogue audio follow the brief

  Scenario: SC-e06s02-P1-01 MiniMax Music 3 renders the music bed
    Given the brief sound.music enabled with genre, mood and duration
    When music runs against the fake worker
    Then audio/music.wav and audio/music.json exist and the graph encodes caption, lyrics, seed and max_duration

  Scenario: SC-e06s02-P1-02 Music disabled is a clean no-op
    Given sound.music.enabled false
    When music runs
    Then no audio job is submitted and the manifest records the no-op

  Scenario: SC-e06s02-P2-01 A song without lyrics gets a deterministic chorus
    Given sound.music instrumental false and lyrics null
    When the lyric draft step runs
    Then a short chorus is derived from the title and logline and marked derived in the manifest

  Scenario: SC-e06s02-P1-03 Dialogue lines map to their shots
    Given words.dialogue with a shot hint
    When dialogue mapping runs
    Then each line is attached to the matching shot and its expectation is recorded in the plan

  Scenario: SC-e06s02-P1-04 A missing dialogue track is recorded, not dropped
    Given a dialogue shot whose clip has no audio stream
    When dialogue provenance runs
    Then the shot records dialogue_unavailable with a reason

  Scenario: SC-e06s02-P2-02 A voice sample is used as a casting reference when supported
    Given a character with an ingested voice_sample
    When dialogue provenance runs
    Then the local source path is passed to the voice path or recorded as a casting note
