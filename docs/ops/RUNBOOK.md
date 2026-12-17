# Runbook — minimax-movies

## What runs where

| Thing | Where | How |
| --- | --- | --- |
| CLI + tests + ffmpeg assembly | Skadoosh (this box) | `python -m minimax_movies ...`, `python -m pytest` |
| ComfyUI renders (stills, MiniMax H3, Music 3) | cruisah `http://cruisah.localdomain:8188` | HTTP API, systemd unit `comfyui.service` (survives reboot) |
| Vision QA | local DeepSeek 1214 `http://192.168.1.200:8000/v1`, local Qwen4 `http://192.168.1.251:8888/v1`, jix-omen Ollama `:11434` | HTTP OpenAI-compatible |
| Overflow stills | jix-omen ComfyUI `:8188` when started | HTTP API; optional |

## Gates before merging

```bash
bash scripts/validate-specs-yaml.sh
bash scripts/golden-g12-status-consistency.sh
bash scripts/audit-compliance.sh specs/verifications/features --dry-run
python -m pytest
```

A failing golden-g12 means `specs/execution-status.yaml` and an epic capsule disagree on a story
status — fix the source of truth, then the capsule.

## Daily checks

```bash
python -m minimax_movies doctor --live                      # cruisah + jix-omen + vision backends
python -m minimax_movies doctor --live --write .cache/capabilities.json
curl -s http://cruisah.localdomain:8188/queue                # queue_running / queue_pending
```

## Recovery

| Symptom | Action |
| --- | --- |
| `bigpowers init` fails with EPERM | `bash sync-scripts.sh` |
| cruisah ComfyUI unreachable | On cruisah check `systemctl status comfyui` (systemd unit restarts it); probe `/system_stats` |
| ComfyUI rejects a graph with `node_errors` | The error names node + field; re-run `doctor --live --write` to refresh node/model names |
| H3 shot is slow or VRAM-poor | Lower `render.max_shot_seconds`, reduce resolution, keep `MiniMaxH3ContextWindows` on |
| Vision judge chain all down | `qa_unavailable` is recorded (not a pass); check the three endpoints in `config/workers.yaml`; `--qa-strict` turns it into a failed run |
| jix-omen unreachable | Warning only. Desktop sleeps ~00:30–06:30; wake with the `jix-wol` procedure, start ComfyUI if overflow is wanted |
| A run stops mid-movie | Re-run the same command — manifests skip completed work; `--force` redoes a stage |
| A failed shot | `status <movie>` lists shot state; `shoot <movie> --only sNN` re-renders one shot |
| Assembly refuses | A shot is not done or required audio is missing; finish the shot or pass `--allow-partial` / `--no-music` explicitly |

## Exit codes / contracts

- Non-zero on any named failure (missing node, missing model, unresolved source, clip mismatch,
  QA unavailable under `--qa-strict`, unfinished shot at assembly).
- `movies/<slug>/` is disposable output; `specs/` and `src/` are the source of truth.
