# minimax-movies

Describe a movie in a sentence. The project interviews you for the details the render pipeline
actually needs, writes a confirmed brief, compiles it into a shot plan, and renders it with native
MiniMax H3 FastH3 on **mac-studio** (video + audio) and ComfyUI on **cruisah** (storyboard stills +
MiniMax Music 3), then cuts the shots into a playable mp4 with ffmpeg. **jix-omen** is the overflow
worker when extra workers are needed.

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
4. **Shoot** — MiniMax H3 image-to-video animates each still on mac-studio's native h3-metal FastH3
   runner (`worker_policy.shot_worker`); `shoot --url` keeps legacy ComfyUI debugging. Resumable per
   shot, with QA (local DeepSeek 1214 → local Qwen4 → jix-omen vision) and bounded retries.
   Reference-to-video fails closed until Ref2VA weights are installed on mac-studio.
5. **Sound** — MiniMax Music 3 music bed; mapped dialogue is synthesized to clean per-shot WAV
   stems with local mac-studio `say` TTS or a per-movie reference voice-clone profile
   (`chatterbox-rs`) when enabled.
6. **Cut** — ffmpeg assembles `movies/<slug>/final/<slug>.mp4` at the exact delivery aspect ratio
   (1280x720 for the default 16:9 request, letterboxed from the 32-grid 1280x704 render; native
   clip audio muted by default, `--native-audio` opts in); ffprobe proves duration/streams/frame
   size and Vosk ASR verifies each dialogue line lands inside its shot window.

The interview protocol the agent follows is in [`docs/INTERVIEW_PLAYBOOK.md`](docs/INTERVIEW_PLAYBOOK.md);
the question bank is [`specs/product/INTERVIEW_QUESTION_BANK.yaml`](specs/product/INTERVIEW_QUESTION_BANK.yaml).
The end-to-end pipeline design is [`docs/MOVIE_LOOP.md`](docs/MOVIE_LOOP.md).

> **Web UI:** planned for a post-1.0 release (the owner said it is fine to delay it until after
> 1.0) — see [`specs/product/ROADMAP.md`](specs/product/ROADMAP.md). For 0.1.0 the interface is the
> CLI + the agent interview playbook.

## State: release 0.2.0

Epics e01–e11 are done and tagged `v0.2.0`:

- **0.1.0 (e01–e08)** — interview, brief gate, source intake, deterministic plan, ComfyUI worker
  client + capability doctor, storyboard stills, H3 shots with vision QA/retries, Music 3 bed,
  ffmpeg assembly with ffprobe gate, status verb.
- **Unreleased (e12–e21)** — long-form/continuity planning, native mac-studio H3 backend,
  semantic shot contracts, clean TTS dialogue stems + muted native audio + final-MP4 ASR timing
  with expected-line grammar, exact 16:9 delivery framing, character reference locking +
  storyboard sequence QA (`references`, `storyboard --continuity-lock`), per-movie
  `chatterbox-rs` reference voice-clone profiles, and reference-driven puppetry QA + finishing
  (`reference-qa`, `motion-qa`, `emotion-qa`, `voice-qa`, motion contracts, vintage presets).
- **0.2.0 (e09–e11)** — structured H3 prompt grammar, `res_multistep` 20-step default (+ optional
  8-step turbo LoRA), native H3 clip audio captured (muted by default in cuts from e16), benchmark harness
  (`bench specs/benchmarks/h3-mini` + `bench-rubric-v1`), read-only MCP stdio server
  (`mcp`), static storyboard viewer (`viewer movies/<slug>`), agent skill
  `skills/minimax-movies/SKILL.md`, and `CHANGELOG.md`.

```
specs/product/       vision, scope, interview question bank
specs/tech-architecture/   stack + planned modules (measured worker facts)
specs/adr/           architecture decisions (workers, engine, stack, interview contract, sources)
specs/epics/         e01..e11 capsules: epic.yaml + story spec + tasks with verify commands
specs/benchmarks/    h3-mini benchmark suite (7 briefs, 32 planned shots incl. 60 s long-form)
specs/release-plan.yaml   WSJF-ordered plan
config/workers.yaml  mac-studio (shot_worker, h3-metal), cruisah (ComfyUI primary), jix-omen (overflow + vision QA)
docs/                interview playbook, movie loop, dev/testing guides, runbook
examples/briefs/     a filled example brief
skills/              agent-facing minimax-movies skill
minimax_movies/      package root (CLI, stages, bench, mcp, viewer)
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
# inspect a movie workspace
python -m minimax_movies status movies/tiny-robot-mars
python -m minimax_movies viewer movies/tiny-robot-mars

# benchmark
python -m minimax_movies bench specs/benchmarks/h3-mini --no-rubric

# agent integration (read-only MCP JSON-RPC on stdio)
python -m minimax_movies mcp

# gates
python -m pytest
bash scripts/lib/plan-consistency-check.sh specs/epics/e01-movie-interview
```

Use the bigpowers skills (`build-epic`, `develop-tdd`, `verify-work`, `release-branch`) for each
epic. `AGENTS.md` is the agent-facing contract.

## License

MIT — see [`LICENSE`](LICENSE). Repository: https://github.com/jessenine/minimax-movies
