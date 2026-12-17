@e01s03 @sources
Feature: User-supplied source files and links are ingested before confirmation
  Style images, character images, voice samples and reference music may be given as paths or URLs.

  Scenario: SC-e01s03-P1-01 A local image is ingested with a hash
    Given a movie brief listing a local character reference image path
    When sources ingest runs
    Then the image is copied into sources/ and the manifest records role, sha256 and status ingested

  Scenario: SC-e01s03-P1-02 A link is downloaded by the test HTTP server
    Given a movie brief listing an http link served by the test server
    When sources ingest runs
    Then the local copy exists under sources/ and origin keeps the URL

  Scenario: SC-e01s03-P1-03 Re-running intake does not duplicate work
    Given a movie whose sources were already ingested
    When sources ingest runs again with unchanged files
    Then no new manifest entries appear and no download is repeated

  Scenario: SC-e01s03-P1-04 An unresolved source blocks the brief gate
    Given a movie brief listing a missing local file
    When sources ingest and brief check run
    Then the source is unresolved with a reason and brief check exits non-zero naming the origin

  Scenario: SC-e01s03-P2-01 A dropped source no longer blocks
    Given an unresolved source the user explicitly drops
    When brief check runs
    Then the manifest records the source as dropped and the brief gate no longer blocks

  Scenario: SC-e01s03-P2-02 A reference image proposes appearance anchors
    Given a character with an ingested reference image and anchors set to propose
    When sources anchors runs with the injected vision chain
    Then three to four candidate anchors come back with the backend name recorded

  Scenario: SC-e01s03-P2-03 No anchors are invented when vision is down
    Given a character reference image and every vision backend failing
    When sources anchors runs
    Then QaUnavailable is raised and the brief keeps no invented anchors
