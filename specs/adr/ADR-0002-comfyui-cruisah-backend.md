# ADR-0002 — ComfyUI on cruisah is the render backend

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none

## Context

Renders must run somewhere with enough GPU VRAM for MiniMax H3. Measured 2026-12-16:
- **cruisah** (`http://cruisah.localdomain:8188`, LAN `192.168.1.189`): ComfyUI **0.49.0**, RTX 3060
  **12 GB**, 1322 nodes, templates 0.11.139, MiniMax H3 and MiniMax Music 3 nodes installed, queue
  empty, HTTP 200. Runs as a systemd unit and survives reboot.
- **skadoosh** (this box): 8 GB GPU per earlier notes — not viable for H3.
- **jix-omen**: ComfyUI `:8188` did not answer on 2026-12-16 and the box sleeps overnight;
  Ollama (qwen2.5vl:7b) is live for vision.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| cruisah ComfyUI HTTP API | Live, up to date, H3 native, systemd-managed, 12 GB VRAM | SMB/network latency; 12 GB limits shot length |
| jix-omen as primary | Desktop with Ollama | Asleep at night, ComfyUI not running |
| Comfy Cloud / fal / Hailuo APIs | Unlimited model sizes | Per-call cost, remote dependency, breaks local-only rule |

## Decision

All renders (stills, MiniMax H3 video, MiniMax Music 3 audio) are submitted over the ComfyUI HTTP
API to **cruisah** (`config/workers.yaml` → `workers.cruisah.url`). The client uses the standard
endpoints (`/system_stats`, `/object_info`, `/upload/image`, `/prompt`, `/queue`,
`/history/{prompt_id}`, `/view`, `/interrupt`). No stage hard-codes the URL; it reads the worker
config. jix-omen can take overflow stills only when its probe succeeds.

## Consequences

- Positive: uses the already-maintained, always-on ComfyUI with the right nodes; no paid calls.
- Negative: 12 GB VRAM forces context windows and short shots; the studio depends on cruisah being up.
- Guardrail: `doctor --live` must report the worker's version/VRAM/nodes; if H3 node set changes, the
  capability probe fails the plan instead of silently mis-rendering.
