@e14s03 @delivery-hygiene
Feature: Keep prompt look metadata off title cards

  Scenario: SC-e14s03-P1-01 Title card contains only audience-facing title
    Given a movie with look palette and style
    When title_card_args builds the ffmpeg filter
    Then the title appears once and palette/style prompt metadata never appears

  Scenario: SC-e14s03-P1-02 Credits card contains no prompt metadata
    Given a movie with look palette and style
    When credits_card_args builds the ffmpeg filter
    Then CREDITS and title appear but palette/style prompt metadata never appears

  Scenario: SC-e14s03-P1-03 Assembly card records and timings still pass
    Given title cards enabled
    When assemble_movie runs
    Then card kind, duration and expected duration are unchanged and title filter has no look metadata
