# Movie Loop — describe → interview → brief → plan → stills → shots → sound → cut

The end-to-end pipeline. Each stage is one epic in `specs/release-plan.yaml`; every stage reads the
movie workspace and writes files plus a manifest so a session can resume anywhere.

```
movies/<slug>/brief.yaml      (confirmed creative contract; may name files or links in sources)
        │   sources ingest
        ▼
movies/<slug>/sources/        (local copies/downloads of user-supplied files and links + manifest)
        │   plan
        ▼
movies/<slug>/plan.yaml + plan.md   (deterministic shot list + storyboard script)
        │   storyboard
        ▼
movies/<slug>/storyboard/<shot>.png  (+ contact-sheet.png)
        │   shoot  (MiniMax H3 on cruisah)
        ▼
movies/<slug>/shots/<shot>/clip.mp4  + shot.json (+ dialogue.wav)
        │   qa  (contact sheet + DeepSeek 1214 / Qwen4 / jix-omen verdict, retry policy)
        │   music (MiniMax Music 3)
        ▼
movies/<slug>/audio/music.wav
        │   assemble  (ffmpeg concat + mux + ffprobe gate)
        ▼
movies/<slug>/final/<slug>.mp4 + manifest.json
```

## Stage contracts

| Stage | Command | Input | Output | Fails when |
| --- | --- | --- | --- | --- |
| Interview / brief | `interview next|answer`, `brief check` | Question bank + user answers | `brief.yaml` + echo | required slot missing; unknown key; unconfirmed brief |
| Sources | `sources ingest <movie>` | brief file/URL slots (`look.reference_files`, `characters[].reference_files`, `characters[].voice_sample`, `words.narration.voice_sample`, `sound.music.reference_audio`) | `sources/<src-id>-*`, `sources/manifest.json` | missing file, unreachable URL, unsupported type → unresolved (blocks brief gate until fixed or dropped) |
| Plan | `plan <movie> [--continuity previous-frame]` | `brief.yaml` | `plan.yaml`, `plan.md`, `brief_digest` | durations cannot meet runtime; empty prompt; unknown character referenced |
| Doctor | `doctor --live [--write]` | `config/workers.yaml` | `capabilities.json` | required node or model file absent on primary worker |
| Storyboard | `storyboard <movie>` | `plan.yaml`, look, character anchors | `storyboard/<shot>.png`, contact sheet | still missing/zero bytes; worker error |
| Shoot | `shoot <movie> [--only sNN]` | `plan.yaml`, stills (or previous clip for continuity), capabilities | `shots/sNN/clip.mp4`, `shots/sNN/continuity.png` (when chained), `shot.json` | H3 node/model missing; clip duration/resolution mismatch; job timeout |
| QA | `shoot --qa` / `qa <movie>` | clip, contact sheet, plan intent | verdict in `shot.json` | all vision backends down → `qa_unavailable` (never silently pass) |
| Music / words | `music <movie>` | brief sound/words, plan cues | `audio/music.wav`, `shots/sNN/dialogue.wav` | music enabled and generation fails; dialogue speaker unknown |
| Assemble | `assemble <movie>` | done shots + audio | `final/<slug>.mp4`, `manifest.json` | any shot not done (unless `--allow-partial`); ffprobe mismatch; audio required but absent |
| Status | `status <movie>` | all manifests | table | — |

## Workers

- **cruisah** — primary, `http://cruisah.localdomain:8188`. ComfyUI 0.49.0, RTX 3060 12 GB, 1322
  nodes. Owns MiniMax H3 video (image-to-video, reference-to-video, context windows, latent AV) and
  MiniMax Music 3 (text-to-audio) renders. 12 GB VRAM means every graph is built with context
  windows; shots are capped by `render.max_shot_seconds` (default 8 s).
- **jix-omen** — overflow stills and last-resort vision judge, `192.168.1.215`. ComfyUI `:8188`
  can take keyframe stills when the cruisah queue is deeper than
  `worker_policy.overflow_queue_depth`; Ollama `qwen2.5vl:7b` on `:11434` is the third judge in the
  vision chain. It sleeps ~00:30–06:30 and is never required for a release gate or smoke test.
- **Vision judge chain** — per-shot QA sends one contact sheet image (≤4 images per request) to the
  local DeepSeek 1214 lane (`http://192.168.1.200:8000/v1`, `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2`)
  first, then local Qwen4 (`http://192.168.1.251:8888/v1`, `Qwen4-35B-A3B`), then jix-omen Ollama.
  Reasoning lanes get `max_tokens` >= 1500 and only `content` is read.

## Graph shapes (to be built by e04/e05/e06)

- **Still** — image model graph seeded per shot; prompt = look.style + look.setting +
  character anchors for referenced characters + shot.prompt. Ingested style and character reference
  images are passed as image conditioning when the installed nodes accept them (probed from
  `object_info`); otherwise the anchors carry the likeness and the manifest says so.
- **MiniMax H3 image-to-video** — model/clip/vae loaders from capability-probed file names;
  `MiniMaxH3ImageToVideo` (clip, vae, prompt, width, height, length) fed by the still;
  `MiniMaxH3ContextWindows` for sequences longer than one window; sampler → decode → video output.
  Length = `duration_seconds × fps`; `EmptyMiniMaxH3LatentAV` carries the audio latent when the
  engine returns audio.
- **MiniMax Music 3** — `MiniMaxMusic3TextEncode` (caption = genre/mood, lyrics, seed,
  max_duration, cfg_scale, top_k) → sampler → audio decode → `audio/music.wav`.

Exact node graphs are settled against `object_info` on cruisah at e05 build time; nothing is
hard-coded from memory. Cloud nodes (`ComfyCloudMiniMaxH3*`, `MinimaxHailuo*`) are out of scope.

## Determinism and resume

- Every stage writes a JSON/YAML manifest with the inputs digest, worker, prompt id, seed, and
  artifact paths.
- A stage skips artifacts that are present, non-empty and match the manifest digest; `--force`
  reruns. A failed shot names its shot id and is retried at most once automatically (QA retries
  follow `deliverable.quality_mode`: draft 1 take, polished 3).

## Guardrails

- No render starts before `confirmation.confirmed_by_user` is true.
- Sources are ingested before confirmation: a render reads the local copy under `sources/`, never a
  remote URL. An unresolved source blocks the brief gate until it is fixed or explicitly dropped.
- No silent fallback: an unreachable VLM is `qa_unavailable`, a missing music track fails the cut
  unless `--no-music` is explicit.
- Nothing is written outside `movies/<slug>/` and `.cache/`. Media is never committed.
