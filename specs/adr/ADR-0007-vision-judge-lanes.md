# ADR-0007 — Vision QA judges run on the local DeepSeek 1214 lane, then local Qwen4, then jix-omen

- **Status:** accepted
- **Date:** 2026-12-16
- **Deciders:** project owner
- **Supersedes:** the vision-QA part of ADR-0005 (jix-omen is now the last-resort judge, not the primary)

## Context

Per-shot QA needs a vision model to read a contact sheet (5 frames) and answer whether the clip
matches the shot intent. Measured 2026-12-16:
- **Local DeepSeek 1214 lane** — `http://192.168.1.200:8000/v1`, served model id
  `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2` (vLLM, `max_model_len` 1,048,576). It is a reasoning
  model: `max_tokens` below ~1500 can return empty `content` (all budget spent in reasoning), and
  the lane is launched with `--limit-mm-per-prompt image:4` — a request with more than 4 images is
  rejected HTTP 400. The older `192.168.1.200:8888` (1017 TF lane) refused connections on
  2026-12-16, so the port must come from config, not memory.
- **Local Qwen4** — `http://192.168.1.251:8888/v1`, `Qwen4-35B-A3B`, `vision: true`, 512k context,
  `max_images_per_request: 4`. Live.
- **jix-omen Ollama** — `http://192.168.1.215:11434`, `qwen2.5vl:7b`. Live, but the desktop sleeps
  ~00:30–06:30 and is a 7B fallback.

The owner asked for "local deepseek 1214 ... or local qwen4" for vision.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Local DeepSeek 1214 → local Qwen4 → jix-omen chain | Strongest local model first; alternates on outage; free/private | 4-image cap, reasoning token budget, lane uptime varies |
| jix-omen Ollama only (previous ADR-0005) | Small endpoint | Weaker 7B judgment; unavailable when the desktop sleeps |
| Paid cloud VLM | No local ops | Cost, external dependency, out of scope |

## Decision

Vision QA uses the chain configured in `config/workers.yaml` → `vision_qa.backends`:
1. `local-deepseek-1214` (`http://192.168.1.200:8000/v1`, `DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2`)
2. `local-qwen4` (`http://192.168.1.251:8888/v1`, `Qwen4-35B-A3B`)
3. `jix-omen-ollama` (`http://192.168.1.215:11434`, `qwen2.5vl:7b`)

Rules for every backend: at most 4 images per request (contact sheets are tiled into a single image
so one image carries all frames); `max_tokens` >= 1500 for reasoning lanes; read only `content`
(never reasoning fields); the verdict is strict JSON `{verdict: pass|fail, reason}`. A failed or
unparseable backend moves to the next; all down raises `QaUnavailable` and records the attempts —
never a silent pass. Endpoints, model ids and caps live in config so a port or model move is one
file edit.

## Consequences

- Positive: strongest local vision model first, two more local fallbacks, no cost, private.
- Negative: DeepSeek/Qwen4 lanes are shared infrastructure (may be busy or restarting); reasoning
  calls are slower than a 7B.
- Guardrail: if more than 4 frames are ever needed, tile them into one contact sheet image rather
  than raising the image count; if verdicts disagree between backends repeatedly, record the backend
  per verdict (already done) before trusting a model.
