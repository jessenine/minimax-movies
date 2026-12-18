@e16s01 @audio-stems
Feature: Local mac-studio TTS dialogue stems and muted native audio default

  Scenario: SC-e16s01-P1-01 TTS config validates supported provider and settings
    Given workers.yaml with a tts section
    When tts configuration is loaded
    Then macos-say with ssh target, voice, rate and timeout is accepted and malformed values raise AudioError

  Scenario: SC-e16s01-P1-02 Dialogue is synthesized on mac-studio and validated as WAV
    Given a dialogue line and an output path
    When synthesize_dialogue runs over ssh and scp
    Then a valid non-empty dialogue WAV is atomically stored with provider/voice/duration provenance and remote temp files are removed

  Scenario: SC-e16s01-P1-03 Music exposes TTS stems with voice provenance
    Given a movie with mapped dialogue and tts enabled
    When run_dialogue runs
    Then the shot dialogue is ready with voice_mode tts, voice_provider, voice_name and duration recorded in shot.json and manifest

  Scenario: SC-e16s01-P1-04 Assembly mutes native clip audio unless explicitly opted in
    Given a movie with music and dialogue stems
    When assemble_movie runs by default and with native_audio true
    Then default audio uses music/dialogue stems only and native_audio opt-in mixes generated clip audio with provenance
