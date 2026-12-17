# e09s01 — Structured H3 prompts and configurable sampler quality settings

Epic: e09 (H3 structured prompts, sampler quality and native audio)
Risk: P1

## Story

As the director, I want the H3 graph to send prompts in the official structured 3-field grammar
and to run at configurable sampler quality (steps, sampler, optional turbo LoRA), so shots move
with more fidelity than the 4-step draft schedule and every setting is explicit in config.

## Acceptance criteria

1. `minimax_movies/shoot/h3_prompt.py` exposes `build_h3_prompt(shot, engine, sound=None)`
   producing the documented MiniMax H3 structure: for I2V an instruction line referencing
   `<Picture 1>` at 0.00 s, then `integrated_multimodal_description:` with `[Shot 1]`, style/setting
   text, camera motion, action, character anchors and dialogue lines as `Speaker says: <d>[English]
   words</d>`; then `overall_soundscape:` from brief ambience + shot sfx (or `N/A`); then
   `non_diegetic_music: N/A` (the Music 3 bed is mixed separately).
2. `build_h3_graph` uses that structured prompt; it reads sampler settings from
   `render_defaults`: `h3_sampler` (default `res_multistep`), `h3_steps` (default 20),
   `h3_turbo_mode` (default false), `h3_turbo_steps` (default 8) and `h3_turbo_lora` preference.
   Turbo mode inserts `LoraLoaderModelOnly` using a LoRA name from the capability snapshot
   (`LoraLoaderModelOnly.lora_name`) and fails closed with `CapabilityError` when none is probed.
3. The capability probe records `LoraLoaderModelOnly.lora_name` choices filtered by the H3
   markers, so turbo availability comes from the live worker, never a hardcoded file name.
4. A live sweep test renders one real-action 4 s shot at the 4-step baseline, turbo LoRA and
   20-step settings and proves each clip passes the ffprobe probe while recording time and QA.

## Notes

Official Comfy template default is `res_multistep` + `simple` + 20 steps; the turbo LoRA
(`minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors`) is applied at strength 1.0 with an
8-step schedule. The plan and storyboard prompt stay unchanged; the H3 prompt builder wraps the
shot fields at graph build time.

## Verification Script

1. Run `python -m pytest tests/shoot/test_h3_prompt.py`: structured prompt fields, dialogue
   tagging, soundscape, I2V instruction line and R2V shape.
2. Run `python -m pytest tests/shoot/test_h3_graph.py`: default 20 steps + res_multistep, turbo
   LoRA insertion from capability, and capability failure when the LoRA is absent.
3. Run `python -m pytest -m live tests/live/test_h3_step_sweep.py`: baseline, turbo and 20-step 4 s
   shot all render and pass the probe; timings and QA verdicts are recorded.
