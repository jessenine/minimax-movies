# Interview Playbook — how the studio turns a description into a confirmed brief

This is the conversational protocol the agent runs whenever the user describes a movie. The
question bank (`specs/product/INTERVIEW_QUESTION_BANK.yaml`) is the source of truth for every
question; this playbook is the procedure around it.

## Why an interview exists

The render pipeline (MiniMax H3 on cruisah, 12 GB VRAM) needs specific facts to plan a shot list
and write prompts: format, runtime, look, character anchors, words, sound, deliverable and
render limits. Guessing them silently produces a movie the user did not ask for. Asking everything
up front produces a questionnaire nobody finishes. So the interview:

- asks **only** slots the pipeline consumes (each slot's `why` names the stage);
- asks at most **3 questions per message**, required slots first;
- **always proposes a default derived from the user's idea** — accept it with "ok"/"default", or
  override;
- **echoes the whole creative contract** before locking; defaulted slots are labelled; nothing is
  assumed silently;
- writes `movies/<slug>/brief.yaml` only after the user confirms in plain words.

## Phases

### 0. Seed

Record the user's description verbatim as `movie.logline`. Do not rewrite it. If they gave a title
or runtime, capture those too. Choose a slug from the title or two words of the logline
(`lowercase-kebab`).

### 1. Story (`story` section — always asked first)

Slots: `movie.title` (default `derive`), `story.genre`, `story.tone`, `story.beats.beginning`,
`story.beats.middle`, `story.beats.ending`, `story.audience` (optional).

Ask in one or two batches. For every slot show the slot label, your proposed default, and invite
override. Example:

> **Story** — here is what I read from your idea:
> 1. **Title** → default: *The Last Garden*
> 2. **Genre** → default: gentle sci-fi fable
> 3. **Tone** → default: warm, melancholy, hopeful
>
> Want these as proposed, or change any?

### 2. Format and runtime (`format`)

Slots: `format.aspect_ratio`, `format.resolution`, `format.fps` (optional),
`format.target_runtime_seconds`, `format.tempo` (optional). Show the render-cost consequence of a
long runtime: roughly one 6-8 s shot per ~7 s of film, each a MiniMax H3 render. If
`format.target_runtime_seconds` divided by `render.max_shot_seconds` exceeds what fits a
comfortable session, say the shot count out loud and let the user choose draft or a shorter
runtime.

### 3. Look and world (`look`)

Slots: `look.style`, `look.references` (optional), `look.reference_files` (optional image files or
links), `look.palette`, `look.lighting` (optional), `look.setting`, `look.camera_language`
(optional). Propose concrete image language, not adjectives alone — it becomes the prompt style
prefix.

**Source material:** the user can supply local file paths or http(s) links at any point in the
interview — style/mood images (`look.reference_files`), character images
(`characters[].reference_files`), voice samples (`characters[].voice_sample`,
`words.narration.voice_sample`), reference music (`sound.music.reference_audio`). Offer this
explicitly in this phase and again in the characters and sound phases. Before the echo, run
sources intake (`python -m minimax_movies sources ingest movies/<slug>` once e01s03 is built; before
that, copy/download into `movies/<slug>/sources/` by hand and note it) so every file or link is
validated and recorded. A missing file, unreachable link or unsupported type is **unresolved**:
show it in the echo and do not lock the brief until the user fixes it or explicitly drops it.
Renders never use a remote URL — only the ingested local copy.

### 4. Characters (`characters`)

First ask `characters` (name, role, description). Then for each character ask
`characters[].appearance_anchors` (3-4 fixed visual details), `characters[].reference_files`
(images) and optionally `characters[].voice_sample` (a local audio path or link) and
`characters[].voice` (a description). The anchors are copied verbatim into every
still and motion prompt; they are what keeps a character consistent across shots. When the user
supplies a reference image and says `propose` (or leaves anchors empty), ask the vision judge chain
(local DeepSeek 1214 → local Qwen4 → jix-omen Ollama) to draft 3-4 anchors from the image (the
`sources anchors` helper once e01s03 is built), show the draft, and record what the user confirms
as derived from the reference.

### 5. Words (`words`)

Slots: `words.dialogue` (speaker, exact line, shot hint), `words.narration` (language, voice,
lines, optional `voice_sample` path or link), `words.on_screen_text`. "none" is a complete answer
for all three.

### 6. Sound and music (`sound`)

Slots: `sound.music.enabled`; if on, `sound.music.genre`, `sound.music.mood`,
`sound.music.instrumental`, `sound.music.lyrics` (only when instrumental is false),
`sound.music.duration_seconds` (default = runtime), `sound.music.reference_audio` (optional file or
link), `sound.ambience`, `sound.sfx`. Music defaults are derived from `story.tone`.

### 7. Deliverable and render (`deliverable`, `render`)

Slots: `deliverable.kind` (short_film / trailer / scene / animatic), `deliverable.title_cards`,
`deliverable.credits`, `deliverable.subtitles`, `deliverable.quality_mode` (draft | polished),
`deliverable.max_shots`; `render.engine` (image-to-video default, reference-to-video when
characters need reference anchoring), `render.seed`, `render.max_shot_seconds`. These are shown as
settings, not open questions.

### 8. Echo and lock

Emit the creative contract:

```
THE LAST GARDEN — gentle sci-fi fable (30 s, 16:9, 1280x720, 24 fps)
  Look:       painterly 2.5D animation, warm dust haze, rust/ochre/green palette
  World:      abandoned Mars greenhouse dome, late 21st century
  Characters: Pip — palm-sized garden robot; anchors: cream-white chipped shell, amber eye lens,
              squeaky red wheel, trowel hand
  Words:      "One more seed." (Pip, planting the last seed)
  Sound:      ambient chamber folk, wistful → quietly triumphant; thin Martian wind
  Deliverable: short film, draft, title card, up to 4 shots
  Defaulted slots: look.palette, look.lighting, sound.sfx, render.seed ...
  Open slots: (none)
```

Only when the user agrees, set `confirmation.confirmed_by_user: true` with
`confirmation.confirmed_at` and the list of defaulted keys in `confirmation.answered_by_default`.
Then run the brief gate:

```bash
python -m minimax_movies brief check movies/<slug>/brief.yaml
```

If the CLI is not built yet (before story e01s01 lands), write the brief from the template
(`specs/templates/brief.template.yaml`) and check it by reading it back to the user — and say
plainly that the automated gate is not available yet.

## Rules the agent must follow

1. **Never** start planning or rendering before the user confirms the echo.
2. **Never** silently fill a required slot. Either the user answered it or it is a labelled default
   the user accepted in the echo.
3. **Never** ask a question with no consumer. If a slot's `why` cannot name a stage, it is not asked.
4. **Never** rewrite the user's logline; propose a title instead.
5. **Always** re-ask only what changed: after a confirmed brief, edits go through
   `movies/<slug>/brief.yaml` and the brief check again.
6. If the user says "just surprise me", propose defaults for every slot in one echo and ask for one
   confirmation — do not skip the echo.

## Slot → stage map

| Section | Consumed by |
| --- | --- |
| `story.*` | `plan` (beat coverage, shot selection), title card |
| `format.*` | `plan` (shot splitting), every still + H3 graph, `assemble` ffprobe gate |
| `look.*` (incl. `reference_files`) | `storyboard` still prompts + conditioning, `shoot` motion prompts, music mood |
| `characters[]` (incl. `reference_files`, `voice_sample`) | `sources` intake, `storyboard` reference sheet + prompts, `shoot` reference-to-video, `audio` dialogue voice reference |
| `words.*` (incl. narration `voice_sample`) | `audio` dialogue/narration tracks, `assemble` subtitles |
| `sound.*` (incl. `reference_audio`) | `music` (MiniMax Music 3), `assemble` mux |
| `deliverable.*` | `assemble` title cards, `qa` retry budget, plan shot cap |
| `render.*` | `plan` engine selection, `shoot` graph + seed, capability bounds |
