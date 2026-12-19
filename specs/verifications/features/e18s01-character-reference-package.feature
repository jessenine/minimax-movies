@e18s01 @character-reference-package
Feature: Character reference packages — views, proportions, forbidden anatomy and lock gate

  Scenario: SC-e18s01-P1-01 Brief validates optional character lock fields
    Given a brief with characters[].proportions, forbidden_anatomy and required_views
    When brief check runs
    Then valid values pass and malformed values produce gaps naming the character and field

  Scenario: SC-e18s01-P1-02 Ready reference package records views and digests
    Given ingested front and side character reference images with matching sha256 digests
    When build_character_packages runs
    Then references/packages.json records proportions, forbidden anatomy, views, digests and ready true

  Scenario: SC-e18s01-P1-03 Incomplete reference package fails closed
    Given missing views, a digest mismatch, an unclassified filename or unresolved reference
    When require_ready_packages runs
    Then CharacterLockError names the gaps and file and no ready package is accepted

  Scenario: SC-e18s01-P1-04 References CLI reports gaps or ready package
    Given a movie workspace with a brief and sources manifest
    When python -m minimax_movies references runs
    Then it exits 1 printing gaps or exits 0 printing the ready package path

  Scenario: SC-e18s01-P1-05 Locked storyboard refuses render until package is ready and includes lock clauses
    Given storyboard --continuity-lock with an incomplete or ready package
    When run_storyboard runs
    Then incomplete packages fail before any worker probe/render and ready prompts include proportions and forbidden anatomy
