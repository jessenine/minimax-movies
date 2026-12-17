@e09s01 @h3
Feature: Structured H3 prompts and configurable sampler quality settings

  Scenario: SC-e09s01-P1-01 H3 prompts follow the official three-field structure
    Given a planned shot with camera, action, dialogue and sound fields
    When the H3 prompt builder runs for image-to-video
    Then the prompt has the Picture 1 instruction line, integrated_multimodal_description, overall_soundscape and non_diegetic_music fields

  Scenario: SC-e09s01-P1-02 Default sampler settings match the official template
    Given a capability snapshot without turbo mode enabled
    When the H3 graph is built
    Then the scheduler uses 20 steps with 
