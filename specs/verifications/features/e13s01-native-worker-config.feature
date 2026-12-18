@e13s01 @native-backend
Feature: Native h3-metal worker config and Mac Studio SSH client

  Scenario: SC-e13s01-P1-01 Config selects mac-studio as the native shot worker
    Given the repo workers.yaml
    When workers config is loaded
    Then primary remains cruisah for ComfyUI while shot_worker is mac-studio kind h3-metal

  Scenario: SC-e13s01-P1-02 Native worker validation fails closed
    Given an h3-metal worker missing required native fields or an unsupported kind or disabled shot worker
    When workers config is loaded
    Then WorkerConfigError names the missing or invalid field

  Scenario: SC-e13s01-P1-03 Native client uploads first frame renders over ssh and downloads clip
    Given an injected command runner and a tiny first-frame PNG
    When H3MetalClient renders a shot
    Then argv lists upload the frame, run h3-metal with FastH3 int8 flags and prompt geometry, download the MP4 and clean the remote job dir

  Scenario: SC-e13s01-P1-04 Native client rejects invalid geometry and Ref2VA before SSH
    Given invalid width/height or reference images
    When H3MetalClient renders
    Then WorkerError is raised and no SSH or scp command runs
