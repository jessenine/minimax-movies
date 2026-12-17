@e09s02 @audio
Feature: Native H3 clip audio preserved in the final cut

  Scenario: SC-e09s02-P1-01 Normalize keeps the clip audio stream
    Given a rendered H3 clip with video and audio
    When normalize runs
    Then the clip keeps an AAC stereo 48 kHz audio stream instead of -an

  Scenario: SC-e09s02-P1-02 Native clip audio is mixed under the music bed
    Given an assembled movie with music and dialogue
    When the audio mux runs
    Then the concat output native audio is mixed with the music bed and dialogue is not delayed twice

  Scenario: SC-e09s02-P1-03 Title and credits cards carry silent stereo audio
    Given title cards enabled
    When the card ffmpeg arguments are built
    Then each card has an anullsrc stereo 48 kHz AAC stream

  Scenario: SC-e09s02-P2-01 Missing dialogue provenance still fails closed
    Given a dialogue shot whose dialogue.wav is missing
    When assemble runs
    Then it raises naming the missing dialogue.wav file
