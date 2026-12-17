# Testing guide

## Levels

| Level | Command | What it covers |
| --- | --- | --- |
| Unit (default) | `python -m pytest` | Pure logic and fake-worker round trips; no network, no real ffmpeg where avoidable |
| Live worker proofs | `python -m pytest -m live` | Real cruisah ComfyUI (stills, one H3 shot), MiniMax Music 3, the vision chain |
| Doc/gate guard tests | included in unit | Playbook ↔ question-bank coverage, example brief provenance, agent entrypoint routing |

## Rules

- Unit tests never hit the network: the worker client takes an injected transport and tests run
  against a local fake ComfyUI server.
- Live tests are marked `@pytest.mark.live`, are never part of the offline gate, and must assert a
  measured fact (PNG dimensions, ffprobe JSON, parsed verdict) — not just "returned 200".
- Vision lane tests must respect the lanes' real limits: at most 4 images per request, `max_tokens`
  >= 1500 for reasoning lanes, verdict read from `content` only.
- ffprobe/ffmpeg assertions parse JSON output; no substring greps.
- Every task's `verify:` command is runnable from the repo root and must be able to fail.

## Fixtures

- `examples/briefs/tiny-robot.yaml` — the confirmed example brief used by interview, plan and
  pipeline tests.
- Fake ComfyUI server / recorded `/object_info` fixture (created by e03s01/e03s02) for worker tests.
- Fake HTTP server for source-link downloads (e01s03).
