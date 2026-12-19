@e20s01 @asr
Feature: Vosk grammar lexicon fallback and trailing-e expected-token matching

  Scenario: SC-e20s01-P1-01 Expected proper name matches lexicon form in transcript
    Given expected dialogue "I'm Lady Elaine Fairchilde. Welcome to my spinning museum!"
    And ASR words include "fairchild" at the expected place and inside the shot window
    When verify_dialogue_transcript runs
    Then verification passes and records the detected fairchild word timing

  Scenario: SC-e20s01-P1-02 Missing or late words still fail closed
    Given a transcript missing a word or saying the line outside the shot window
    When verify_dialogue_transcript runs
    Then AudioError is raised with not found or outside expected window

  Scenario: SC-e20s01-P1-03 Vosk helper maps OOV trailing-e grammar words to model vocabulary
    Given the small Vosk model knows "fairchild" but not "fairchilde"
    When MINIMAX_ASR_GRAMMAR includes the expected line
    Then the helper builds the recognizer grammar with "fairchild" and decodes the full line

  Scenario: SC-e20s01-P1-04 Live movie assembly passes ASR
    Given the assembled lady-elaine-spinning-museum final cut with cloned dialogue
    When assemble runs final-MP4 ASR verification
    Then manifest asr status is passed with timing inside the 8 second shot
