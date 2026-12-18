@e16s02 @asr-verification
Feature: Final-MP4 ASR dialogue timing verification

  Scenario: SC-e16s02-P1-01 Final audio is decoded to 16 kHz mono and transcribed
    Given a final MP4 and configured external ASR command
    When transcribe_final_audio runs
    Then ffmpeg decodes audio to mono 16 kHz PCM and strict JSON words are parsed

  Scenario: SC-e16s02-P1-02 Expected dialogue inside its shot window passes
    Given a transcript whose words contain the expected shot line in order within the shot window
    When verify_dialogue_transcript runs
    Then the check passes with detected text and timing

  Scenario: SC-e16s02-P1-03 Missing, late or truncated dialogue fails closed
    Given a transcript missing words, outside the shot window or ending after the shot
    When verify_dialogue_transcript runs
    Then AudioError names the shot and window

  Scenario: SC-e16s02-P1-04 Assembly records ASR results or removes the final MP4 on failure
    Given a movie with dialogue checks and ASR configured
    When assemble_movie runs with a passing or failing transcript
    Then the manifest asr records status and checks or AudioError leaves no final MP4 behind
