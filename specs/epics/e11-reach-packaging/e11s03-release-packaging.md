# e11s03 — 0.2.0 release packaging and tag

Epic: e11 (Agent surface, storyboard viewer and 0.2.0 packaging)
Risk: P2

## Story

As a maintainer, I want the 0.2.0 changes packaged and tagged so the delivered surface (H3 quality
and native audio, benchmark harness, MCP server, viewer) has a named release.

## Acceptance criteria

1. Package version is `0.2.0` in `pyproject.toml` and `minimax_movies.__version__`.
2. `CHANGELOG.md` describes 0.2.0 (e09, e10, e11) and 0.1.0 with evidence paths.
3. `README.md` and `AGENTS.md` list the shipped epics e01–e11, benchmark/viewer/mcp commands, and
   the current release state.
4. `specs/execution-status.yaml`, `specs/planning-status.yaml`, `specs/state.yaml` and
   `specs/release-plan.yaml` record release 0.2.0 with e11 stories done and agree under G-12.
5. An annotated tag `v0.2.0` points at the release commit.
6. LICENSE is MIT (SPDX `MIT`, `LICENSE` at repo root with copyright Jesse Nine); the repo is
   published publicly at https://github.com/jessenine/minimax-movies with `main` and tags
   `v0.1.0` and `v0.2.0` pushed.

## Verification Script

1. Run `git rev-parse --verify v0.2.0` and `git tag -l v0.2.0`.
2. Run `python -m pytest` and the specs gates.
