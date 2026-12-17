@e07s01 @worker
Feature: jix-omen takes overflow stills and vision falls back down the configured chain

  Scenario: SC-e07s01-P2-01 The vision backend chain is ordered DeepSeek 1214, Qwen4, jix-omen
    Given config/workers.yaml vision_qa.backends
    When the vision config loader runs
    Then the order is local-deepseek-1214, local-qwen4, jix-omen-ollama with urls, models and max_images_per_request 4

  Scenario: SC-e07s01-P2-02 Doctor reports an unreachable jix-omen as a warning
    Given jix-omen ComfyUI does not answer
    When doctor probes the workers
    Then jix-omen is a warning and the run does not fail

  Scenario: SC-e07s01-P2-03 Stills overflow only when the queue is deep and jix-omen is reachable
    Given cruisah queue depth above overflow_queue_depth and jix-omen reachable
    When the overflow router is asked for a keyframe still
    Then the chosen worker is jix-omen

  Scenario: SC-e07s01-P2-04 Video shots never overflow
    Given cruisah queue depth above the threshold and jix-omen reachable
    When the overflow router is asked for a MiniMax H3 video shot
    Then the chosen worker is cruisah

  Scenario: SC-e07s01-P2-05 Same still prompt and seed on either worker
    Given the same still job description routed to cruisah or jix-omen
    When the manifest is built
    Then prompt and seed are identical and only worker and prompt id differ

  Scenario: SC-e07s01-P2-06 A jix-omen submit failure falls back to cruisah
    Given jix-omen is chosen but its submit errors
    When the still job runs
    Then cruisah renders it and the manifest records the fallback

  Scenario: SC-e07s01-P2-07 All vision backends failing raises QaUnavailable
    Given every vision backend returns an error
    When the judge chain runs
    Then QaUnavailable lists every backend attempted
