@e14s02 @semantic-qa
Feature: Pluggable video-capable QA backend interface

  Scenario: SC-e14s02-P2-01 Video QA is disabled by default
    Given the repo workers.yaml with video_qa enabled false
    When config and video QA backends are loaded
    Then no video backend is enabled and review_video raises QaUnavailable

  Scenario: SC-e14s02-P2-02 Enabled video backend validates config and env-var secret
    Given a video_qa backend missing kind, model, url or api_key_env or with non-positive timeout
    When backends are loaded
    Then ValueError names the invalid field

  Scenario: SC-e14s02-P2-03 Configured backend sends a base64 video_url request
    Given an enabled openai-compatible-video backend and its env secret
    When review_video is called
    Then the request carries Authorization Bearer from env and inline video_url data and returns content and backend name
