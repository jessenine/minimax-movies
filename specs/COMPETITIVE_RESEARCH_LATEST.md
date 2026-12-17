# Competitive research — minimax-movies 0.1.0 vs 2026 AI film pipelines

_Research date: 2026-12-17. Sources: public GitHub READMEs and GitHub API metadata (stars/forks/
licence/pushed_at), project docs, arXiv papers, a 50+-pipeline 2026 review, vendor pages._
_Snapshot only; our own project is local and unpublished._

## Our outcome (yardstick)

- `v0.1.0` "First Reel": 8 epics / 13 stories, ~7.7k LOC source + ~8.2k LOC tests, 375 tests
  passing (5 live skipped), spec/compliance gates green.
- Delivered film: `movies/tiny-robot-mars/final/tiny-robot-mars.mp4` — 31.5 s (30 s shots + 1.5 s
  title card), 1280x704 @ 24 fps, h264+aac, 4 shots (8/8/7/7 s) by MiniMax H3 on RTX 3060 12 GB,
  MiniMax Music 3 30 s bed, s04 dialogue track, title card, ffprobe gate passed.
- Pipeline: confirmed interview -> brief gate -> deterministic plan -> capability probe ->
  storyboard stills -> H3 I2V (resumable, seeds/digests) -> ffprobe clip gate -> vision QA chain
  (DeepSeek 1214 -> Qwen4 -> jix-omen Ollama, strict JSON, bounded retries) -> Music 3 + dialogue
  provenance -> ffmpeg assemble + clip/final ffprobe gates -> `status` state machine.
- Observed timing: ~12 min per 8 s shot on the 3060; QA caught a semantic miss on s03 take 1
  (draft), polished take 2 passed.

## Peers (grouped)

| Peer | What it is | Signal | Relation to us |
| --- | --- | --- | --- |
| Nomi (github.com/aqm857886159/Nomi) | Desktop AI video canvas (AGPL-3.0): script -> shots -> timeline -> MP4, 125 models (Seedance/Kling/Veo/Hailuo H3/Suno V6/local ComfyUI), agent + MCP, 90 s promo film | 708 stars, active daily, v0.25.0 | Much broader UX/models; ours is CI-like CLI + contract |
| KupkaProd Cinema Pipeline | Local prompt/screenplay -> script -> Z-Image storyboard with review gate -> LTX-2.3/LTX-AV takes (1-10) -> take reviewer -> assemble; 10-min doc demo | 207 stars, Jul 2026, NOASSERTION | Closest local prompt->film peer; ours adds confirmed brief, QA chain, ffprobe gates, deterministic plan |
| ComfyReel (comfyreel.org) | Open-source ComfyUI infinite canvas for AI film: script/shots, character consistency, image/video/music/voice, timeline, 3D scene blocking, agent + MCP | Docs live Nov 2026 | Much larger feature surface; ours lean pipeline |
| OpenVideo (agent-next/video-agent) | "Ollama for local H3": pull/status/run, official H3 prompt grammar + hard validator, opt-in VLM judge with bounded retries, agent skill; multi-shot still experimental | 128 stars, Apache-2.0 | Nearest H3-only peer; stronger H3 prompt grammar/packaging, ours already ships full movie |
| ViMax (HKUDS, arXiv 2606.07649) | Multi-agent long-form: screenwriting, shot planning, styling, video gen, VLM best-of-k QA, graph-based cross-shot dependency, transition videos, ViMax-Bench | ~12.3k stars | Research-grade consistency; ours has per-shot QA/retry only |
| Co-Director (arXiv 2604.24842) | Multi-agent storytelling with bandit global optimisation + MLLM refinement, GenAd-Bench (400 scenarios) | Research | Global quality optimisation vs our local retries |
| MoneyPrinterTurbo | Topic -> script -> TTS -> stock footage -> subtitles HD short; MIT; no GPU needed | 149.6k stars, active | Different niche (stock/TTS content factory), not generative film |
| ShortGPT | YouTube Shorts automation (LLM + TTS + stock) | 8.3k stars, MIT, inactive since Feb 2025 | Inactive, same stock niche |
| Pixelle-Video, OpenMontage, Hypit, Artcraft, LTX Desktop, Toonflow, ArcReel, etc. | 2026 wave of short-drama / novel->drama / canvas / desktop tools | 1-31k stars each | Crowded; many rework-heavy automation |
| Commercial: Veo 3/3.1 + Flow, Runway Gen-4 References/Aleph, Hailuo | Hosted models with native audio/dialogue (Veo), reference-image world/character consistency (Runway), multi-shot adherence (Sora 2, product discontinued Apr 2026) | Paid cloud | Better per-clip fidelity/speed; no local deterministic contract/QA gates |

## Where we are strong

- Creative contract rigour: confirmed interview -> brief gate -> byte-identical deterministic plan
  -> storyboard review. Most peers start from a one-line prompt or unverified LLM script. Industry
  review notes "one-click output is watchable, not publishable... the honest architecture keeps a
  human review gate per scene".
- Fail-closed verification: capability probe, clip ffprobe gate, final ffprobe gate, strict JSON
  vision verdict with fallback chain, never a false pass; recorded `qa_unavailable` /
  `dialogue_unavailable`. QA caught a real bad take (s03).
- Reproducibility/resume: per-shot seed/digest skip, stage manifests, `status` state machine, 375
  tests including golden graphs and fake worker/server.
- Real local end-to-end movie: unlike OpenVideo v0.1.0 (single clips) and many demo repos, we
  produced a multi-shot cut with music, dialogue, title card and green gates.

## Where we trail

1. H3 render settings aggressive: our graph uses 4 sampler steps; Comfy docs say default 20 steps,
   optional 8-step Lightning turbo LoRA (warns short schedules soften motion/audio). Likely part of
   the s03 motion miss; cheapest quality lever.
2. H3 native audio ignored: H3 generates 32 kHz stereo audio, speech/SFX/music, 11-language
   dialogue; our assembly strips clip audio (`-an`) and s04 `dialogue.wav` is merely the clip's
   audio track extracted, not synthesized speech. No TTS/lip-sync/voice clone; brief sfx/ambience
   not implemented.
3. Consistency single-shot prompt-only in practice: Ref2VA paths and reference images exist in
   code but the example run used prompt anchors only; no cross-shot dependency graph / transition
   videos (ViMax), no reference-image casting (Nomi, Runway Gen-4), no simultaneous best-of-k.
4. Scale: 30 s / 4 shots, 8 s max shot, one Music 3 bed; peers demo 10-min docs, 90 s films,
   dozens of shots.
5. Reach/ecosystem: CLI only (no canvas/timeline/take-review UI), no MCP/agent skill, no LICENSE,
   no public repo/remote, no benchmark numbers (vs ViMax-Bench, GenAd-Bench, MovieGenBench/VBench).
6. Evaluation: one anecdote (4/4 shots passed after one retry) and no repeatable benchmark harness.

## Recommended next steps (cheapest -> biggest lift)

1. H3 quality sweep: 4 vs 8 (turbo LoRA) vs 20 steps on a real-action shot; adopt official 3-field
   prompt grammar/guide (OpenVideo's grammar is a good reference); re-run e2e.
2. Use H3 native audio: keep clip audio for dialogue shots, add voice/lip-sync or native dialogue/
   SFX; implement or explicitly mark brief sfx/ambience unsupported.
3. Cross-shot consistency: exercise Ref2VA with ingested character refs; extend with ViMax-style
   dependencies or transition clips.
4. Reach: LICENSE, publish repo, agent skill/MCP surface, minimal storyboard/timeline viewer or
   ComfyUI integration.
5. Honest evaluation: small internal benchmark (5-10 briefs, contact-sheet VLM rubric, retry
   counts, duration/stream gates) akin to a miniature ViMax-Bench, publish numbers.

## Bottom line

Not the most capable movie generator in 2026 (Nomi, ComfyReel, KupkaProd, hosted models have
broader models/UI/audio/consistency), but a credible, unusually disciplined local production
pipeline whose distinguishing asset is trustworthiness/reproducibility. Biggest gaps: render
quality settings, native audio/dialogue, cross-shot consistency, reach (UI/MCP/licence/publishing).
