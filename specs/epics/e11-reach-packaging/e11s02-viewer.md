# e11s02 — Minimal static storyboard viewer CLI

Epic: e11 (Agent surface, storyboard viewer and 0.2.0 packaging)
Risk: P2

## Story

As the director, I want a single static HTML page generated from a movie workspace so I can review
the storyboard stills, prompts, shot states, QA summaries and final cut in a browser without a web
server or build toolchain.

## Acceptance criteria

1. `minimax_movies.viewer.generate.build_viewer(movie_dir, out_path=None)` reads `plan.yaml` and
   the status report; missing/invalid plan fails closed with `ViewerError`.
2. Default output is `movies/<slug>/viewer/index.html`; a custom `--out` path uses relative links
   computed from the output folder to workspace assets.
3. The page contains the final cut `<video>` when present, each shot's storyboard still (or a
   placeholder), prompt, action, duration, seed, worker, resolution/fps, QA verdict/backend/takes
   and reason, notes, and links to the rendered clip and QA contact sheet when present.
4. Every title/prompt/reason/note is HTML-escaped (no raw script injection); CSS is inline and no
   external dependencies or network calls are used.
5. CLI: `python -m minimax_movies viewer <movie_dir> [--out path]` prints `viewer: <path>`;
   missing workspace returns exit 1 with an `error:` message.

## Verification Script

1. Run `python -m pytest tests/viewer`: default path content + escaping + relative links, custom
   out relative links, missing plan error, CLI success and failure.
2. Run `python -m minimax_movies viewer movies/tiny-robot-mars` on the real workspace.
