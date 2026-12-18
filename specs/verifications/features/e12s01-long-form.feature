@e12s01 @scale
Feature: Long-form (>30 s) planning, 60 s music bed and benchmark brief

  Scenario: SC-e12s01-P1-01 A 60 second brief passes the gate and plans eight deterministic shots
    Given the long-winter-train benchmark brief with 60 s runtime and 8 max shots
    When it is gated and compiled twice
    Then the gate has no gaps, the plan has 8 shots totaling 60 s, and both compiles are byte-identical

  Scenario: SC-e12s01-P1-02 The music graph supports a 60 second bed
    Given a 60 second music brief
    When the MiniMax Music 3 graph is built
    Then the latent audio node requests seconds 60

  Scenario: SC-e12s01-P1-03 The benchmark suite covers seven briefs and 32 planned shots
    Given the h3-mini suite including long-winter-train
    When the suite is evaluated offline
    Then 7 briefs plan ok with 32 planned shots and the long brief reports 60 s / 8 shots
