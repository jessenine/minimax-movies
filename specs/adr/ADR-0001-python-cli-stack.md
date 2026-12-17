# ADR-0001 — Python CLI package on this box, not a Node/TypeScript app

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

The studio is an orchestrator: it reads YAML specs, calls a ComfyUI HTTP API, builds JSON workflow
graphs, polls jobs, and runs ffmpeg. It lives on `Y:` (SMB share), so a heavy dependency tree is a
liability (`bigpowers init` already EPERMs on symlinks there; pnpm stalls on SMB). The bigpowers
validators are bash + Python and already require PyYAML. Skadoosh has Python 3.14.6, pytest 9.1.1,
PyYAML and ffmpeg 8.1.2 installed.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Python stdlib + PyYAML + pytest | Zero install for HTTP/YAML/JSON/subprocess; validators already use it; ffmpeg via subprocess | No typed HTTP client; typing is optional |
| Node + TypeScript (as other Y: projects) | Typed, npm works | npm tree on SMB, extra toolchain to maintain, no shared code with validators |
| Shell scripts only | Smallest | Untestable pure logic; JSON graph building painful |

## Decision

Build the product as a Python 3.11+ package `src/minimax_movies/` invoked with
`python -m minimax_movies`. Dependencies: stdlib (`urllib.request`, `json`, `hashlib`,
`subprocess`, `pathlib`, `dataclasses`) + PyYAML. Tests are pytest. ffmpeg/ffprobe are invoked with
argument lists, never `shell=True`. No third-party HTTP, imaging, ML or video libraries.

## Consequences

- Positive: works on the share with no install; pure modules unit-testable; shares PyYAML with the gates.
- Negative: no static type checker enforced by default; must keep HTTP handling disciplined in one client.
- Guardrail: if the package grows a need for a real HTTP/retry library or typed models, revisit with a
  new ADR rather than importing half a framework.
