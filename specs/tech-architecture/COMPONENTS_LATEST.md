# COMPONENTS_LATEST.md — planned module boundaries (release 0.1.0)

Each component is owned by one story; the CLI composes them. A component never imports another
component's private helpers — data crosses as the documented files in the movie workspace.

| Module (planned) | Story | Responsibility | Pure? |
| --- | --- | --- | --- |
| `interview/question_bank.py` | e01s01 | Load `specs/product/INTERVIEW_QUESTION_BANK.yaml`; validate slot shape, expose slots in section order, resolve `ask_when` against a brief | yes |
| `brief.py` | e01s01 | Versioned brief dict, dotted get/set, schema validation, required-slot gap report, digest | yes |
| `sources/intake.py` | e01s03 | Resolve brief file/URL slots: copy local files or download http(s) links into `sources/`, sniff kind, sha256, write `sources/manifest.json`; unresolved sources block the brief gate | I/O |
| `sources/anchors.py` | e01s03 | Propose character appearance anchors from ingested reference images via the vision judge chain; proposals recorded as derived | I/O |
| `interview/session.py` | e01s01 | `next_questions(brief)` (≤3, required first), `answer(brief, slot, value)` with provenance, `summary(brief)` echo text | yes |
| `plan/compiler.py` | e02s01 | Brief → shot plan: beats → shots, duration split, prompt/motion/reference assembly, seed derivation, `plan.md` renderer | yes |
| `comfy/workers.py` | e03s01/e13s01 | Load `config/workers.yaml`; intent → worker (`primary` / `shot_worker` / `overflow`); comfyui + h3-metal worker validation; endpoint resolution | yes |
| `comfy/client.py` | e03s01 | ComfyUI HTTP: system_stats, object_info, upload image, submit prompt, queue, history, view, interrupt; injected transport; retries/timeouts | I/O |
| `comfy/capability.py` | e03s02 | Probe required nodes + model choices; write `capabilities.json`; raise named missing-node/model errors | I/O |
| `comfy/router.py` | e07s01 | Overflow policy: send a still to jix-omen only when it is reachable and cruisah queue depth exceeds the threshold; video H3 shots stay on cruisah | yes |
| `storyboard/stills.py` | e04s01 | Still prompts from shot + look + anchors; generate per shot, resume, download; contact sheet | I/O |
| `shoot/h3_graph.py` | e05s01 | Build the MiniMax H3 image-to-video workflow graph from a shot + capability file names + context window settings | yes |
| `shoot/native.py` | e13s01 | Native mac-studio h3-metal client: ssh/scp argv lists, first-frame upload, FastH3 render, clip download and remote cleanup | I/O |
| `shoot/runner.py` | e05s01/e13s02 | Dispatch each shot to ComfyUI or native h3-metal; submit/render/download; write `shot.json`; resume; retry once on worker error | I/O |
| `shoot/clip_probe.py` | e05s01 | ffprobe a clip; compare duration (±1 frame), resolution, fps, streams against the plan | I/O |
| `contracts.py` | e14s01 | Validate per-shot scene contracts and expand them into deterministic requirement strings | yes |
| `qa/vision.py` | e05s02/e14s01 | Sample frames → contact sheet → legacy qa-v1 judge; dispatch contract shots to two-pass blind-observation + contract comparison (`qa-contract-v1`) with fail-closed checks | I/O |
| `qa/video_backend.py` | e14s02 | Optional pluggable video-capable QA backend interface, disabled until configured; env-var secret and inline video_url review | I/O |
| `qa/retry.py` | e05s02 | Retry budget from `deliverable.quality_mode` (draft 1 take, polished 3); next seed per attempt | yes |
| `audio/music.py` | e06s02 | MiniMax Music 3 graph (encode → sampler → decode) from brief `sound.music`; write `audio/music.wav` | I/O |
| `audio/dialogue.py` | e06s02 | Map `words.dialogue` to shots; produce/attach `shots/<id>/dialogue.wav` or mark as unavailable with a named reason | I/O |
| `assemble/cut.py` | e06s01 | ffmpeg normalize + concat + audio mux; `final/<slug>.mp4`; manifest of ffmpeg args | I/O |
| `assemble/title_card.py` | e06s01 | Title/credits card from `movie.title` + `look.palette`; optional subtitles | I/O |
| `cli.py` | each | Verb dispatch: `interview next|answer|summary`, `brief check`, `plan`, `doctor`, `storyboard`, `shoot`, `music`, `assemble`, `status` | thin |

## Workspace files (contract between stages)

| File | Written by | Read by |
| --- | --- | --- |
| `brief.yaml` | interview | plan, every downstream stage |
| `sources/manifest.json`, `sources/<src-id>-*` | sources intake | storyboard, shoot, audio, assemble |
| `plan.yaml` (+ `plan.md`) | plan | storyboard, shoot, qa, audio, assemble |
| `capabilities.json` | doctor | plan, storyboard, shoot, music |
| `storyboard/<shot>.png`, `contact-sheet.png` | storyboard | shoot, user review |
| `shots/<shot>/clip.mp4`, `shot.json`, `dialogue.wav` | shoot, qa, audio | assemble, status |
| `audio/music.wav` | music | assemble |
| `final/<slug>.mp4`, `manifest.json` | assemble | user, ffprobe gate |

## Failure contract

All stage errors are typed and carry machine-readable context: `BriefError(slot)`,
`SourceError(origin, reason)`, `WorkerError(status, node, field)`, `CapabilityError(node_or_model)`, `ClipProbeError(shot, expected, actual)`,
`QaUnavailable(backend)`, `AssemblyError(shot, reason)`. The CLI prints the error and exits non-zero;
no error is turned into a successful-looking default.
