# minimax-movies

Describe a movie in a sentence. The project interviews you for the details the render pipeline
actually needs, writes a confirmed brief, compiles it into a shot plan, and renders it in ComfyUI
on **cruisah** with MiniMax H3 (video + audio) and MiniMax Music 3, then cuts the shots into a
playable mp4 with ffmpeg. **jix-omen** is the overflow worker when extra workers are needed.

## What it looks like for you

```
you:  "A tiny robot waters the last garden on Mars."
```

1. **Interview** — the agent asks in small batches, always proposing a default derived from your
   idea: story beats, look, characters + appearance anchors, dialogue, music, runtime, format,
   deliverable. Nothing is assumed silently; you get a creative contract to approve. You can also
   hand it your own source material — local files or links for style images, character images,
   voice samples and reference music — which is ingested into `movies/<slug>/sources/` with hashes
   so every render reads a reliable local copy.
2. **Plan** — the confirmed brief compiles to a deterministic shot list (`plan.yaml` + `plan.md`):
   each shot has prompt, motion, camera, character references, dialogue, music cue, engine,
   resolution, fps, seed.
3. **Storyboard** — one keyframe still per shot, rendered on cruisah. You approve the stills.
4. **Shoot** — MiniMax H3 image-to-video (or reference-to-video, using your character reference
   images when supplied) animates each still. Resumable per shot, with QA (local DeepSeek 1214 →
   local Qwen4 → jix-omen vision) and bounded retries.
5. **Sound** — MiniMax Music 3 music bed, dialogue attached per shot.
6. **Cut** — ffmpeg assembles `movies/<slug>/final/<slug>.mp4`; ffprobe proves duration/streams.

The interview protocol the agent follows is in [`docs/INTERVIEW_PLAYBOOK.md`](docs/INTERVIEW_PLAYBOOK.md);
the question bank is [`specs/product/INTERVIEW_QUESTION_BANK.yaml`](specs/product/INTERVIEW_QUESTION_BANK.yaml).
The end-to-end pipeline design is [`docs/MOVIE_LOOP.md`](docs/MOVIE_LOOP.md).

> **Web UI:** planned for a post-1.0 release (the owner said it is fine to delay it until after
> 1.0) — see [`specs/product/ROADMAP.md`](specs/product/ROADMAP.md). For 0.1.0 the interface is the
> CLI + the agent interview playbook.

## State: release 0.1.0 planning spine

The project is scaffolded with the bigpowers planning artifacts; implementation runs epic by epic
from `specs/release-plan.yaml`. Story status lives in `specs/execution-status.yaml`.

```
specs/product/       vision, scope, interview question bank
specs/tech-architecture/   stack + planned modules (measured worker facts)
specs/adr/           8 architecture decisions (workers, engine, stack, interview contract, sources)
specs/epics/         e01..e07 capsules: epic.yaml + story spec + tasks with verify commands
specs/release-plan.yaml   WSJF-ordered 0.1.0 plan (+ after_1_0 web UI note)
specs/product/ROADMAP.md  post-1.0 scope (web studio UI)
config/workers.yaml  cruisah (primary), jix-omen (overflow + vision QA)
docs/                interview playbook, movie loop, dev/testing guides, runbook
examples/briefs/     a filled example brief
src/minimax_movies/  package root (built by the epics)
```

## Gates (must pass)

```bash
bash scripts/validate-specs-yaml.sh
bash scripts/golden-g12-status-consistency.sh
bash scripts/audit-compliance.sh specs/verifications/features --dry-run
python -m pytest
```

## Working the project

```bash
# next story in WSJF order
python -m pytest
bash scripts/lib/plan-consistency-check.sh specs/epics/e01-movie-interview
```

Use the bigpowers skills (`build-epic`, `develop-tdd`, `verify-work`, `release-branch`) for each
epic. `AGENTS.md` is the agent-facing contract.
