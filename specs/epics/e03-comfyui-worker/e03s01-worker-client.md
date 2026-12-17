# e03s01 — ComfyUI worker client and config

Epic: e03 (ComfyUI worker client and capability probe)
Risk: P1

## Story

As the pipeline, I want one small client that talks to a ComfyUI worker over HTTP and reads its
worker list from configuration, so that every render stage shares the same submit, poll, download
and error path.

## Acceptance criteria

1. `config/workers.yaml` is the only place worker URLs, roles, required nodes and thresholds live;
   the loader resolves `cruisah` as primary and `jix-omen` as overflow from it.
2. The client implements: `system_stats()`, `object_info()` (optional node filter),
   `upload_image(path)`, `submit(prompt_graph, client_id)`, `queue()`, `history(prompt_id)`,
   `download(filename)` and `interrupt()`, using stdlib `urllib`.
3. Errors: a non-2xx HTTP status or a ComfyUI `node_errors` payload raises `WorkerError` carrying
   the node id and field; nothing is swallowed or retried forever.
4. Timeouts are finite, polling backs off and is bounded by `render_defaults.job_timeout_seconds`;
   retry applies only to transport errors, at most `retry_on_worker_error` times.
5. The HTTP transport is injectable, so unit tests run against a fake ComfyUI server and never
   hit the network.
6. `python -m minimax_movies doctor --live` prints cruisah's ComfyUI version, GPU name and VRAM
   and exits 0 when the primary answers.

## Notes

Base URL and timeouts come from `config/workers.yaml` + `render_defaults`. The client owns all
HTTP in the project; pure stages receive parsed dicts.

## Verification Script

1. Run `python -m pytest tests/worker/test_client.py`: submit, poll, download and interrupt are
   exercised against the fake server.
2. Run `python -m pytest tests/worker/test_errors.py`: HTTP error and node_errors surface as typed
   WorkerError naming the node and field.
3. Run `python -m minimax_movies doctor --live` from the repo root on a machine that can reach
   cruisah: it prints version, GPU and VRAM and exits 0.
