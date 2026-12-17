@e03s01 @worker
Feature: One ComfyUI HTTP client serves every render stage

  Scenario: SC-e03s01-P1-01 Worker config resolves cruisah as primary
    Given config/workers.yaml
    When the worker config loader runs
    Then primary is cruisah and overflow is jix-omen with the configured thresholds

  Scenario: SC-e03s01-P1-02 Submit, poll and download round trip on the fake server
    Given a fake ComfyUI server and a prompt graph
    When the client submits, polls history and downloads the output
    Then the downloaded bytes match the fake server output

  Scenario: SC-e03s01-P1-03 ComfyUI node_errors become a typed error
    Given a prompt graph the fake server rejects with node_errors
    When the client submits it
    Then WorkerError names the node id and field and is not swallowed

  Scenario: SC-e03s01-P1-04 Polling stops at the job timeout
    Given a fake server that never finishes a prompt
    When the client polls beyond job_timeout_seconds
    Then a timeout error names the prompt id

  Scenario: SC-e03s01-P2-01 doctor --live reports cruisah
    Given reachable cruisah ComfyUI
    When doctor --live runs
    Then it prints the ComfyUI version, GPU name, VRAM and exits 0
