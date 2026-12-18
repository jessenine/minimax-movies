@e10s01 @bench
Feature: Benchmark suite runner and graded contact-sheet rubric

  Scenario: SC-e10s01-P1-01 Rubric judge parses strict graded JSON and falls back on bad backend replies
    Given a shot contact sheet and two configured vision backends where the first returns non-JSON
    When the rubric judge runs
    Then it scores five dimensions 0..4 from the second backend and records the first attempt error

  Scenario: SC-e10s01-P1-02 Rubric rejects missing dimensions, out-of-range scores and non-strict JSON
    Given a backend reply with missing dimensions, values outside 0..4, booleans, strings or extra keys
    When the rubric parser runs
    Then it raises a parse error instead of coercing the score

  Scenario: SC-e10s01-P1-03 Suite briefs compile deterministically and unrendered shots stay planned
    Given the h3-mini suite of 6 briefs and an empty movies root
    When the suite is evaluated offline
    Then all 6 briefs plan ok with 24 planned shots, identical on a second compile, and no shot is claimed rendered

  Scenario: SC-e10s01-P1-04 Rendered artifacts record takes, retries, QA verdict, probe and stream gates
    Given a rendered shot workspace with shot.json showing two QA attempts
    When the suite is evaluated
    Then takes is 2, retries is 1, the final QA verdict is pass, and probe/resolution/fps/duration plus audio stream gates pass

  Scenario: SC-e10s01-P1-05 Probe or stream gate failures are recorded honestly
    Given a rendered shot whose clip probe fails or whose clip has no audio stream
    Then its artifact gate fails, the error is recorded, and it is not counted as a passed gate

  Scenario: SC-e10s01-P2-01 CLI bench writes report.json and report.md with aggregate metrics
    Given a suite and an empty movies root
    When the bench command runs with --no-rubric
    Then it exits 0, prints the summary, and writes JSON and Markdown reports with the aggregate counts
