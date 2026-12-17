# ROADMAP — after 1.0

Items the owner has asked for that are deliberately **not** in 0.1.0.

## Web UI (owner directive 2026-12-16 — OK to delay until after 1.0)

A browser studio UI for the movie workflow. Until then the interfaces are the CLI
(`python -m minimax_movies ...`) and the agent-driven interview playbook.

Planned shape when it lands (post-1.0 release, e.g. 1.1.0):

- **Interview page** — the question bank rendered as a form/chat with proposed defaults, source
  upload (files) or link entry, anchor proposals from reference images, and the echo/confirm step.
- **Storyboard review** — contact sheet + per-shot approve/reject before motion renders.
- **Production board** — per-shot status (planned → stilled → rendered → qa_passed → assembled),
  queue depth on cruisah / jix-omen, retry buttons, QA verdicts with reasons.
- **Cut viewer** — play `final/<slug>.mp4`, view the plan and ffprobe report.

Constraints carried from 0.1.0: static/lightweight web front served by a small local server;
all state read from/written to `movies/<slug>/` manifests; no paid cloud calls; no duplicate
ComfyUI graph editor (ComfyUI's own frontend remains the graph editor).
