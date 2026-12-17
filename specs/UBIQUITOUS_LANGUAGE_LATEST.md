# UBIQUITOUS_LANGUAGE_LATEST.md — minimax-movies glossary

| Term | Meaning |
| --- | --- |
| **Logline** | The user's original description, verbatim. Seed for defaults; never rewritten. |
| **Question bank** | `specs/product/INTERVIEW_QUESTION_BANK.yaml` — every slot the pipeline needs, its question, default and consumer. |
| **Slot** | One entry in the bank, addressed by its dotted key (e.g. `look.style`). |
| **Interview** | The adaptive conversation that fills the brief from the bank, at most 3 questions per batch. |
| **Brief** | `movies/<slug>/brief.yaml` — the confirmed creative contract. `schema_version: 1`. |
| **Echo** | The creative-contract summary shown to the user before locking, with defaulted slots labelled. |
| **Confirmation** | The user's plain-words yes recorded as `confirmation.confirmed_by_user: true`. |
| **Plan** | `plan.yaml` — deterministic shot list compiled from a confirmed brief; `plan.md` is its readable storyboard script. |
| **Shot** | One planned clip: prompt, motion, camera, references, dialogue, music cue, engine, size, fps, seed. |
| **Still / storyboard** | The keyframe image rendered for a shot before motion. |
| **Take** | One render attempt of a shot with a given seed. Retrying creates a new take. |
| **Clip** | The rendered video file of a shot, `shots/<shot-id>/clip.mp4`. |
| **QA verdict** | Strict JSON `{verdict: pass|fail, reason}` returned by the vision judge chain. |
| **`qa_unavailable`** | Status recorded when no vision backend returned a parseable verdict. Never a pass. |
| **Cut / final** | `final/<slug>.mp4` — shots concatenated in plan order with cards and audio, proven by ffprobe. |
| **Worker** | A ComfyUI instance. `cruisah` primary; `jix-omen` overflow. Configured in `config/workers.yaml`. |
| **Capability snapshot** | `capabilities.json` — probed ComfyUI version, GPU, nodes and model choices a worker actually has. |
| **Engine** | The video model path for a shot: `minimax-h3-image-to-video` or `minimax-h3-reference-to-video`. |
| **Overflow** | Routing a still job to jix-omen when it is reachable and the cruisah queue is deep. |
| **Vision judge chain** | local DeepSeek 1214 → local Qwen4 → jix-omen Ollama, tried in order for a QA verdict. |
