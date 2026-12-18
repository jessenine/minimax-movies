# e14s02 — Pluggable video-capable QA backend interface

Epic: e14 (Semantic shot acceptance and delivery hygiene)
Risk: P2

## Story

As the operator, I want an optional video-capable QA backend interface that stays disabled until a
provider and env-var secret are configured, so the local frame-sequence gate is the default and a
future video reviewer can be added without storing secrets or changing the shot contract.

## Acceptance criteria

1. `config/workers.yaml` exposes `video_qa.enabled: false` and `backends: []` by default;
   `load_workers_config().video_qa` reads it and `load_video_qa_backends(config)` returns `[]` while
   disabled.
2. When enabled, each backend must be `kind: openai-compatible-video`, have `name`, http(s) `url`,
   `model`, `api_key_env` (the name of the environment variable holding the secret), and a positive
   `timeout_seconds`; invalid entries raise `ValueError`.
3. `review_video(video_path, prompt, backends=...)` raises `QaUnavailable` with no configured
   backend or no video file; with a configured backend it sends an OpenAI-compatible chat request
   containing a text part and an inline base64 `video_url` data part with `Authorization: Bearer`
   from the environment, returns `(content, backend_name)`, and fails over through backends.
4. Secrets are read only from the environment at call time; no secret is written to the repo or
   config and no network call happens at import/test collection.

## Notes

The default shot QA remains the local two-pass frame-sequence protocol; wiring a configured video
backend into final-film review is a separate operator step once a provider/secret is selected.

## Verification Script

1. Run `python -m pytest tests/qa/test_video_backend.py tests/worker/test_workers_config.py`.
