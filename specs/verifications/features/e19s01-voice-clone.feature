@e19s01 @voice-clone
Feature: Chatterbox voice-clone provider, profile selection and dialogue provenance

  Scenario: SC-e19s01-P1-01 Per-movie profile selects chatterbox-rs and base stays macos-say
    Given workers.yaml with tts.profiles for the movie slug
    When load_tts_config runs with and without the profile
    Then the profile selects provider chatterbox-rs/voice-clone and other movies keep macos-say

  Scenario: SC-e19s01-P1-02 Malformed chatterbox config fails closed
    Given chatterbox-rs config missing executable or reference_wav
    When load_tts_config runs
    Then AudioError names the missing field

  Scenario: SC-e19s01-P1-03 Clone synthesis runs executable, validates WAV and cleans temp files
    Given a reference WAV and a fake clone executable that writes a WAV to --output
    When synthesize_dialogue runs with the profile
    Then argv carries reference/text/unique output path, the valid WAV is stored atomically and clone temp files are removed

  Scenario: SC-e19s01-P1-04 Clone failures remove temp output and raise AudioError
    Given a clone executable returning non-zero or a missing reference WAV
    When synthesize_dialogue runs
    Then AudioError is raised and no dialogue or clone temp WAV remains

  Scenario: SC-e19s01-P1-05 run_dialogue records voice-clone provenance
    Given a movie profile selecting chatterbox-rs and a dialogue shot
    When run_dialogue runs
    Then voice_mode voice-clone, voice_provider, voice_name, voice_reference and tts_provider are recorded
