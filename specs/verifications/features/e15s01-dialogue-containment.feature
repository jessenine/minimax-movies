@e15s01 @audio-hygiene
Feature: Dialogue containment timing audit and manifest provenance

  Scenario: SC-e15s01-P1-01 Valid dialogue timing is recorded in the final manifest
    Given a shot with a dialogue.wav stem that fits inside its shot duration
    When assemble_movie runs with music and native audio
    Then dialogue_checks and audio_sources record offset, duration, end and contained true

  Scenario: SC-e15s01-P1-02 Dialogue extending past the shot timeline fails closed
    Given a dialogue.wav longer than its shot duration beyond tolerance
    When assemble_movie runs
    Then AssembleError names shot and file with expected/actual timing and no final MP4 remains

  Scenario: SC-e15s01-P1-03 Corrupt dialogue WAV fails closed
    Given a dialogue.wav with invalid bytes
    When assemble_movie runs
    Then AssembleError reports dialogue WAV invalid or unreadable

  Scenario: SC-e15s01-P1-04 Music, subtitle and mux timing behavior is unchanged
    Given dialogue and music assembly fixtures
    When assemble_movie runs
    Then music fade/mux, subtitle cue timing and the final probe gate behave as before
