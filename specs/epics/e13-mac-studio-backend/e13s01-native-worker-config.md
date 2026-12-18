# e13s01 — Native h3-metal worker config and Mac Studio SSH client

Epic: e13 (Native mac-studio h3-metal shoot backend)
Risk: P1

## Story

As the operator, I want `config/workers.yaml` to select mac-studio as the native FastH3 shot worker
and a tested SSH/scp client to run `h3-metal`, so MiniMax H3 clips render locally on the M5 Max
without going through cruisah ComfyUI.

## Acceptance criteria

1. `config/workers.yaml` defines a `mac-studio` worker with `kind: h3-metal` and native settings
   (`ssh_target`, `host`, `binary`, `model_dir`, `remote_dir`, `env_path`, `ssh_options`, and
   `render` flags `fasth3`, `steps`, `use_int8_row_fc2`, `vae_bf16`). `worker_policy.shot_worker`
   is `mac-studio` for H3 shots while `worker_policy.primary` remains `cruisah` for storyboard and
   Music 3 ComfyUI stages.
2. `WorkersConfig.shot_worker` resolves `worker_policy.shot_worker` (defaulting to `primary` when
   absent) and rejects an unknown or disabled worker. The config loader requires an http(s) URL
   for `kind: comfyui`, requires non-empty `ssh_target`, `binary`, `model_dir` and `remote_dir` for
   `kind: h3-metal`, and rejects unsupported worker kinds with `WorkerConfigError`.
3. `minimax_movies.shoot.native.H3MetalClient` builds argv lists for ssh/scp (no shell=True),
   creates a per-job remote directory, uploads the first-frame image, runs `h3-metal` with the
   configured FastH3 flags and shot prompt/seed/geometry, downloads the MP4, removes the remote
   job directory, and raises `WorkerError` on any command or artifact failure.
4. The native client validates H3-metal geometry: width and height are multiples of 32, at least
   32, and their product is at most 768*1344; invalid geometry raises `WorkerError` before any
   SSH call. Ref2VA/reference-image input is rejected fail-closed because Ref2VA weights are not
   installed on mac-studio.

## Notes

The SSH target is the existing `mac-studio` ssh-config alias (hostname 192.168.1.134, user jix,
ed25519 key). Command construction and local file handling are unit-tested with an injected
command runner; no test touches the network. The remote command quotes every argument separately.

## Verification Script

1. Run `python -m pytest tests/shoot/test_native_config.py`: config schema and validation,
   shot-worker resolution, command argv construction, first-frame upload/render/download flow,
   geometry/Ref2VA/failure cases, and remote cleanup.
