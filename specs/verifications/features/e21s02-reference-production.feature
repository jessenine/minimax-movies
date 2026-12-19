@e21s02 @reference-production
Feature: Reference-versus-output visual QA with timestamped discrepancy evidence

  Scenario: SC-e21s02-P1-01 Valid configuration and inputs pass strict validation
    Given the stage configuration and valid shot or clip inputs
    When the stage runs
    Then the strict JSON or filter contract passes and status is passed

  Scenario: SC-e21s02-P1-02 Invalid or failing inputs fail closed
    Given malformed configuration, missing evidence or a failing check
    When the stage runs
    Then an explicit error is raised and failed state is never recorded as passed
