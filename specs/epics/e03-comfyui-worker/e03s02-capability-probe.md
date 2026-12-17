# e03s02 — Live capability probe and doctor command

Epic: e03 (ComfyUI worker client and capability probe)
Risk: P1

## Story

As the planner, I want each worker's real capability recorded from the live ComfyUI instance, so
that no plan names a node or model file that is not installed and the doctor fails loudly when
something required is missing.

## Acceptance criteria

1. `python -m minimax_movies doctor --live --write capabilities.json` records the ComfyUI version,
   GPU name and VRAM, and presence of every node listed in `workers.cruisah.required_nodes`
   (MiniMaxH3ImageToVideo, MiniMaxH3ReferenceToVideo, MiniMaxH3ContextWindows,
   MiniMaxH3ImageConditioning, MiniMaxH3AddGuide, MiniMaxH3SigmaShift, EmptyMiniMaxH3LatentAV,
   MiniMaxMusic3TextEncode, EmptyMiniMaxMusic3LatentAudio).
2. The probe extracts the model file choices offered by the H3/Music node inputs (clip/vae/model
   combo lists) into the snapshot so graph builders use probed names, never hard-coded ones.
3. A missing required node or an empty model choice fails with `CapabilityError` naming the node
   and the missing field; it is never recorded as a pass.
4. Offline tests use a recorded `/object_info` fixture for present and missing cases; the live
   probe is exercised through `doctor --live`.
5. The snapshot is written to the path given (`--write`), never to the repo root; jix-omen
   absence is a warning, not an error, because the desktop sleeps.

## Notes

The probe is what makes the H3 graph (e05s01) safe: it knows the actual loader node names and
model file strings on cruisah. `/object_info` is roughly 100 KB+; the probe filters to the nodes
it needs before storing the result.

## Verification Script

1. Run `python -m pytest tests/worker/test_probe.py`: fixture object_info yields a snapshot with
   all required nodes and model choices.
2. Run `python -m pytest tests/worker/test_probe_missing.py`: removing a node or emptying a model
   choice raises CapabilityError naming it.
3. Run `python -m minimax_movies doctor --live --write .cache/capabilities.json` on this network:
   the file contains comfyui_version 0.49.x, GPU RTX 3060, VRAM and every required node true.
