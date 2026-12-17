# ADR-0005 — jix-omen is the overflow worker, never on the critical path

- **Status:** accepted; vision-QA part superseded by ADR-0007 (local DeepSeek 1214 → local Qwen4 → jix-omen chain)
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** none
- **Superseded by:** ADR-0007 for the vision judge backend order

## Context

The owner asked for "comfyui on cruisah, and jix-omen, when other workers are needed". Measured on
jix-omen (192.168.1.215) 2026-12-16: Ollama answers on `:11434` with `qwen2.5vl:7b`; ComfyUI `:8188`
did not answer; the desktop sleeps ~00:30–06:30 (scheduled tasks, wake via `jix-wol`); SSH from this
box was denied. A second worker can add throughput for independent jobs (keyframe stills) but must
not make the studio flaky.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Ignore jix-omen | Simple | Wastes a worker the owner named |
| Make it a required peer | More capacity | Movies fail whenever the desktop is asleep |
| Overflow only, optional | Uses it when reachable, degrades gracefully | Needs a probe and explicit routing policy |

## Decision

jix-omen is the overflow worker: keyframe stills overflow to its ComfyUI `:8188` only when its
probe succeeds and the cruisah queue depth exceeds `worker_policy.overflow_queue_depth` (2).
MiniMax H3 video shots, music generation and QA stay on their assigned backends. A missing
jix-omen is a warning, never a release gate failure; overflow jobs keep the same prompt and seed
so the artifact does not depend on which worker rendered it. The worker is recorded per job. The
vision judge order is decided separately in ADR-0007 (jix-omen Ollama is the last-resort judge).

## Consequences

- Positive: extra capacity when the desktop is on; failure of jix-omen never blocks a movie.
- Negative: ComfyUI may need to be started on jix-omen; availability varies by time of day.
- Guardrail: if jix-omen latency or availability becomes unstable enough to fail runs, demote it
  to a manual opt-in in a follow-up ADR rather than retry-looping.
