"""Worker config loader: config/workers.yaml is the only source of worker facts (e03s01 t01)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from minimax_movies.comfy.workers import (
    WorkerConfigError,
    WorkersConfig,
    load_workers_config,
)

REPO = Path(__file__).resolve().parents[2]


def test_default_config_resolves_repo_workers_yaml():
    cfg = load_workers_config()
    assert isinstance(cfg, WorkersConfig)
    assert cfg.path.name == "workers.yaml"
    assert cfg.version == 1
    assert cfg.worker_policy["primary"] == "cruisah"
    assert cfg.worker_policy["overflow"] == "jix-omen"
    assert cfg.worker_policy["overflow_required_for_release"] is False
    assert cfg.worker_policy["overflow_queue_depth"] == 2


def test_primary_and_overflow_workers():
    cfg = load_workers_config()
    primary = cfg.primary
    assert primary.name == "cruisah"
    assert primary.role == "primary"
    assert primary.kind == "comfyui"
    assert primary.base_url == "http://cruisah.localdomain:8188"
    assert primary.enabled is True
    assert primary.required_for_release is True
    assert len(primary.required_nodes) == 9
    for node in (
        "MiniMaxH3ImageToVideo",
        "MiniMaxH3ReferenceToVideo",
        "MiniMaxH3ContextWindows",
        "MiniMaxH3ImageConditioning",
        "MiniMaxH3AddGuide",
        "MiniMaxH3SigmaShift",
        "EmptyMiniMaxH3LatentAV",
        "MiniMaxMusic3TextEncode",
        "EmptyMiniMaxMusic3LatentAudio",
    ):
        assert node in primary.required_nodes
    assert [p["name"] for p in primary.probes] == ["system_stats", "object_info", "queue"]

    overflow = cfg.overflow
    assert overflow is not None
    assert overflow.name == "jix-omen"
    assert overflow.role == "overflow"
    assert overflow.base_url == "http://192.168.1.215:8188"
    assert overflow.required_for_release is False
    assert overflow.required_nodes == []


def test_render_defaults_and_vision_backends_exposed():
    cfg = load_workers_config()
    rd = cfg.render_defaults
    assert rd["width"] == 1280
    assert rd["height"] == 720
    assert rd["fps"] == 24
    assert rd["max_shot_seconds"] == 8
    assert rd["poll_interval_seconds"] == 2
    assert rd["job_timeout_seconds"] == 5400
    assert rd["retry_on_worker_error"] == 1
    names = [b["name"] for b in cfg.vision_qa["backends"]]
    assert names == ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"]


def test_env_override_and_base_url_trailing_slash(tmp_path, monkeypatch):
    custom = {
        "version": 1,
        "worker_policy": {"primary": "alpha", "overflow": None},
        "workers": {
            "alpha": {
                "role": "primary",
                "kind": "comfyui",
                "url": "http://alpha.local:8188/",
                "enabled": True,
                "required_for_release": False,
                "required_nodes": ["SomeNode"],
                "probes": [{"name": "system_stats", "path": "/system_stats"}],
            }
        },
        "render_defaults": {"poll_interval_seconds": 1, "job_timeout_seconds": 60, "retry_on_worker_error": 0},
        "vision_qa": {"backends": []},
    }
    path = tmp_path / "workers.yaml"
    path.write_text(yaml.safe_dump(custom), encoding="utf-8")
    monkeypatch.setenv("MINIMAX_MOVIES_WORKERS", str(path))
    cfg = load_workers_config()
    assert cfg.primary.name == "alpha"
    assert cfg.primary.base_url == "http://alpha.local:8188"
    assert cfg.overflow is None
    assert cfg.render_defaults["retry_on_worker_error"] == 0


def test_worker_lookup_by_name(tmp_path):
    cfg = load_workers_config()
    assert cfg.worker("cruisah").name == "cruisah"
    assert cfg.worker("jix-omen").name == "jix-omen"
    with pytest.raises(WorkerConfigError) as exc:
        cfg.worker("nope")
    assert "nope" in str(exc.value)


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "workers.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_missing_worker_policy_primary_raises(tmp_path):
    path = _write(
        tmp_path,
        {"version": 1, "worker_policy": {"overflow": "b"}, "workers": {}},
    )
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(path)
    assert "worker_policy.primary" in str(exc.value)


def test_primary_not_in_workers_raises(tmp_path):
    path = _write(
        tmp_path,
        {
            "version": 1,
            "worker_policy": {"primary": "ghost"},
            "workers": {"a": {"role": "primary", "kind": "comfyui", "url": "http://a:8188"}},
        },
    )
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(path)
    assert "ghost" in str(exc.value)


def test_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_workers_config(tmp_path / "absent.yaml")
