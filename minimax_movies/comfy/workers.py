"""Worker configuration loader: config/workers.yaml is the single source of worker facts."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ENV_WORKERS = "MINIMAX_MOVIES_WORKERS"


class WorkerConfigError(Exception):
    """The worker configuration is missing a required block or names an unknown worker."""


@dataclass(frozen=True)
class Worker:
    name: str
    role: str
    kind: str
    url: str
    enabled: bool
    required_for_release: bool
    required_nodes: list[str] = field(default_factory=list)
    probes: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def base_url(self) -> str:
        return self.url.rstrip("/")


@dataclass(frozen=True)
class WorkersConfig:
    path: Path
    version: int
    worker_policy: dict[str, Any]
    workers: dict[str, Worker]
    render_defaults: dict[str, Any]
    vision_qa: dict[str, Any]
    video_qa: dict[str, Any] = field(default_factory=dict)
    tts: dict[str, Any] = field(default_factory=dict)
    asr: dict[str, Any] = field(default_factory=dict)

    @property
    def primary(self) -> Worker:
        return self.worker(str(self.worker_policy["primary"]))

    @property
    def shot_worker(self) -> Worker:
        """Worker that renders MiniMax H3 shots (defaults to primary)."""
        name = str(self.worker_policy.get("shot_worker") or self.worker_policy["primary"])
        worker = self.worker(name)
        if not worker.enabled:
            raise WorkerConfigError(
                f"worker_policy.shot_worker {name!r} is disabled in {self.path}"
            )
        return worker

    @property
    def overflow(self) -> Worker | None:
        name = self.worker_policy.get("overflow")
        if not name:
            return None
        return self.worker(str(name))

    def worker(self, name: str) -> Worker:
        try:
            return self.workers[name]
        except KeyError:
            raise WorkerConfigError(
                f"worker {name!r} is not defined under workers in {self.path}"
            ) from None


def resolve_workers_path(path: str | Path | None = None) -> Path:
    """Resolve config/workers.yaml: explicit path, env override, cwd ancestors, repo root."""
    if path is not None:
        return Path(path)
    env = os.environ.get(ENV_WORKERS)
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    for base in [Path.cwd(), *here.parents]:
        candidates.append(base / "config" / "workers.yaml")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "config/workers.yaml not found (set MINIMAX_MOVIES_WORKERS or run from the repo root)"
    )


def _to_worker(name: str, data: dict[str, Any], path: Path) -> Worker:
    if not isinstance(data, dict):
        raise WorkerConfigError(f"worker {name!r} must be a mapping in {path}")
    kind = str(data.get("kind") or "comfyui")
    url = str(data.get("url") or "").strip()
    if kind == "comfyui":
        if not url or not url.startswith(("http://", "https://")):
            raise WorkerConfigError(f"worker {name!r} needs an http(s) url in {path}")
    elif kind == "h3-metal":
        for field in ("ssh_target", "binary", "model_dir", "remote_dir"):
            if not str(data.get(field) or "").strip():
                raise WorkerConfigError(
                    f"worker {name!r} kind h3-metal requires {field} in {path}"
                )
        ssh_options = data.get("ssh_options")
        if ssh_options is not None and not isinstance(ssh_options, list):
            raise WorkerConfigError(
                f"worker {name!r} ssh_options must be a list in {path}"
            )
        render = data.get("render")
        if render is not None and not isinstance(render, dict):
            raise WorkerConfigError(
                f"worker {name!r} render must be a mapping in {path}"
            )
    else:
        raise WorkerConfigError(
            f"worker {name!r} has unsupported kind {kind!r} in {path}"
        )
    nodes_raw = data.get("required_nodes") or []
    if not isinstance(nodes_raw, list):
        raise WorkerConfigError(f"worker {name!r} required_nodes must be a list in {path}")
    probes_raw = data.get("probes") or []
    if not isinstance(probes_raw, list):
        raise WorkerConfigError(f"worker {name!r} probes must be a list in {path}")
    return Worker(
        name=name,
        role=str(data.get("role") or "worker"),
        kind=kind,
        url=url,
        enabled=bool(data.get("enabled", True)),
        required_for_release=bool(data.get("required_for_release", False)),
        required_nodes=[str(n) for n in nodes_raw],
        probes=[p for p in probes_raw if isinstance(p, dict)],
        raw=dict(data),
    )


def load_workers_config(path: str | Path | None = None) -> WorkersConfig:
    workers_path = resolve_workers_path(path)
    if not workers_path.is_file():
        raise FileNotFoundError(f"worker config not found: {workers_path}")
    try:
        data = yaml.safe_load(workers_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise WorkerConfigError(f"invalid YAML in {workers_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise WorkerConfigError(f"worker config {workers_path} must be a mapping")

    policy = data.get("worker_policy")
    if not isinstance(policy, dict) or not str(policy.get("primary") or "").strip():
        raise WorkerConfigError(
            f"worker_policy.primary is required in {workers_path} (names the primary worker)"
        )
    primary_name = str(policy["primary"]).strip()

    raw_workers = data.get("workers")
    if not isinstance(raw_workers, dict) or not raw_workers:
        raise WorkerConfigError(f"workers must be a mapping in {workers_path}")

    workers = {
        str(name): _to_worker(str(name), spec, workers_path)
        for name, spec in raw_workers.items()
    }
    if primary_name not in workers:
        raise WorkerConfigError(
            f"worker_policy.primary {primary_name!r} is not defined under workers in {workers_path}"
        )
    overflow_name = policy.get("overflow")
    if overflow_name and str(overflow_name) not in workers:
        raise WorkerConfigError(
            f"worker_policy.overflow {overflow_name!r} is not defined under workers in {workers_path}"
        )
    shot_name = policy.get("shot_worker")
    if shot_name:
        if str(shot_name) not in workers:
            raise WorkerConfigError(
                f"worker_policy.shot_worker {shot_name!r} is not defined under workers in {workers_path}"
            )
        if not workers[str(shot_name)].enabled:
            raise WorkerConfigError(
                f"worker_policy.shot_worker {shot_name!r} is disabled in {workers_path}"
            )

    render_defaults = data.get("render_defaults") or {}
    if not isinstance(render_defaults, dict):
        raise WorkerConfigError(f"render_defaults must be a mapping in {workers_path}")
    vision_qa = data.get("vision_qa") or {}
    if not isinstance(vision_qa, dict):
        raise WorkerConfigError(f"vision_qa must be a mapping in {workers_path}")
    video_qa = data.get("video_qa") or {}
    if not isinstance(video_qa, dict):
        raise WorkerConfigError(f"video_qa must be a mapping in {workers_path}")
    tts = data.get("tts") or {}
    if not isinstance(tts, dict):
        raise WorkerConfigError(f"tts must be a mapping in {workers_path}")
    asr = data.get("asr") or {}
    if not isinstance(asr, dict):
        raise WorkerConfigError(f"asr must be a mapping in {workers_path}")

    return WorkersConfig(
        path=workers_path,
        version=int(data.get("version") or 1),
        worker_policy=dict(policy),
        workers=workers,
        render_defaults=dict(render_defaults),
        vision_qa=dict(vision_qa),
        video_qa=dict(video_qa),
        tts=dict(tts),
        asr=dict(asr),
    )
