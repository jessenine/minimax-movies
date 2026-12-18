@e17s02 @asr-grammar
Feature: ASR expected-line grammar bias for mixed final audio

  Scenario: SC-e17s02-P1-01 Expected dialogue lines are normalized into the ASR grammar env
    Given expected dialogue text with punctuation or case
    When verify_final_dialogue calls transcribe_final_audio
    Then MINIMAX_ASR_GRAMMAR carries deduplicated lowercase word phrases and manifest asr records grammar

  Scenario: SC-e17s02-P1-02 Vosk helper uses the grammar and filters unknown tokens
    Given MINIMAX_ASR_GRAMMAR with expected phrases
    When tools/vosk_transcribe.py runs
    Then the recognizer uses the phrase grammar and output words/text omit [unk]

  Scenario: SC-e17s02-P1-03 Mixed final audio transcribes the expected line and passes
    Given a final MP4 with a clean TTS stem mixed under music at the shot offset
    When assemble_movie runs ASR verification
    Then the expected line is detected inside the shot window and asr.status is passed
