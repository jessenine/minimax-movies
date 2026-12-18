"""Native h3-metal worker config and SSH client (e13s01)."""

from __future__ import annotations

import types
from pathlib import Path

import pytest
import yaml

from minimax_movies.comfy.workers import WorkerConfigError, load_workers_config
from minimax_movies.errors import WorkerError
from minimax_movies.shoot.native import H3MetalClient
from tests.conftest import tiny_png


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "workers.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _native_worker(**overrides) -> dict:
    config = {
        "role": "shot",
        "kind": "h3-metal",
        "enabled": True,
        "ssh_target": "mac-studio",
        "host": "192.168.1.134",
        "binary": "/Users/jix/src/h3-metal/h3",
        "model_dir": "/Users/jix/models/MiniMax-H3",
        "remote_dir": "/Users/jix/.cache/minimax-movies",
        "env_path": "/Users/jix/bin",
        "ssh_options": ["BatchMode=yes", "ConnectTimeout=15"],
        "render": {
            "fasth3": True,
            "steps": 4,
            "use_int8_row_fc2": True,
            "vae_bf16": True,
        },
    }
    config.update(overrides)
    return config


def _config(native: dict | None = None, policy: dict | None = None) -> dict:
    return {
        "version": 1,
        "worker_policy": policy or {"primary": "cruisah", "shot_worker": "mac-studio"},
        "workers": {
            "cruisah": {
                "role": "primary",
                "kind": "comfyui",
                "url": "http://cruisah.localdomain:8188",
            },
            "mac-studio": native or _native_worker(),
        },
        "render_defaults": {"width": 1280, "height": 704, "fps": 24, "job_timeout_seconds": 120},
        "vision_qa": {"backends": []},
    }


class FakeRunner:
    """Records ssh/scp argv lists and simulates the downloaded MP4."""

    def __init__(self, clip_bytes: bytes = b"fake-native-mp4", fail_substring: str | None = None):
        self.calls: list[tuple[list[str], float]] = []
        self.clip_bytes = clip_bytes
        self.fail_substring = fail_substring

    def __call__(self, argv: list[str], timeout: float):
        self.calls.append((list(argv), timeout))
        if self.fail_substring and self.fail_substring in " ".join(argv):
            return types.SimpleNamespace(returncode=1, stdout="", stderr="boom from remote")
        if argv[0] == "scp" and argv[-2].endswith("/out.mp4"):
            Path(argv[-1]).parent.mkdir(parents=True, exist_ok=True)
            Path(argv[-1]).write_bytes(self.clip_bytes)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")


def test_default_config_selects_mac_studio_native_shot_worker():
    cfg = load_workers_config()
    assert cfg.primary.name == "cruisah"
    assert cfg.primary.kind == "comfyui"
    assert cfg.shot_worker.name == "mac-studio"
    assert cfg.shot_worker.kind == "h3-metal"
    worker = cfg.shot_worker
    assert worker.raw["ssh_target"] == "mac-studio"
    assert worker.raw["host"] == "192.168.1.134"
    assert worker.raw["binary"] == "/Users/jix/src/h3-metal/h3"
    assert worker.raw["model_dir"] == "/Users/jix/models/MiniMax-H3"
    assert worker.raw["remote_dir"] == "/Users/jix/.cache/minimax-movies"
    assert worker.raw["env_path"] == "/Users/jix/bin"
    assert worker.raw["render"]["fasth3"] is True
    assert worker.raw["render"]["steps"] == 4
    assert worker.raw["render"]["use_int8_row_fc2"] is True
    assert worker.raw["render"]["vae_bf16"] is True


def test_shot_worker_defaults_to_primary_when_absent(tmp_path):
    path = _write(
        tmp_path,
        _config(policy={"primary": "cruisah"}),
    )
    cfg = load_workers_config(path)
    assert cfg.shot_worker.name == "cruisah"


def test_unknown_or_disabled_shot_worker_is_rejected(tmp_path):
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, _config(policy={"primary": "cruisah", "shot_worker": "ghost"})))
    assert "shot_worker" in str(exc.value)

    data = _config()
    data["workers"]["mac-studio"]["enabled"] = False
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, data))
    assert "disabled" in str(exc.value)


@pytest.mark.parametrize("field", ["ssh_target", "binary", "model_dir", "remote_dir"])
def test_h3_metal_requires_native_fields(tmp_path, field):
    native = _native_worker()
    native.pop(field)
    data = _config(native=native)
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, data))
    assert field in str(exc.value)


def test_h3_metal_validates_ssh_options_and_render_settings(tmp_path):
    native = _native_worker(ssh_options="BatchMode=yes")
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, _config(native=native)))
    assert "ssh_options" in str(exc.value)

    native = _native_worker(render="not-a-mapping")
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, _config(native=native)))
    assert "render" in str(exc.value)


def test_unsupported_worker_kind_is_rejected(tmp_path):
    native = _native_worker(kind="mystery")
    with pytest.raises(WorkerConfigError) as exc:
        load_workers_config(_write(tmp_path, _config(native=native)))
    assert "unsupported" in str(exc.value).lower()


def test_client_uploads_runs_fasth3_and_downloads_clip(tmp_path):
    cfg = load_workers_config(
        _write(tmp_path, _config())
    )
    runner = FakeRunner(b"native-mp4-bytes")
    client = H3MetalClient(
        cfg.shot_worker,
        cfg.render_defaults,
        command_runner=runner,
        job_id_factory=lambda shot_id, seed: "job-1",
    )
    first = tmp_path / "first.png"
    first.write_bytes(tiny_png())
    out = tmp_path / "out" / "clip.mp4"
    prompt = "a red fox's leap at dawn"
    job_id = client.render(
        {"id": "s01"},
        prompt=prompt,
        first_frame=first,
        seed=7,
        width=768,
        height=448,
        frames=56,
        output_path=out,
        timeout=123.0,
    )
    assert job_id == "job-1"
    assert out.read_bytes() == b"native-mp4-bytes"
    assert len(runner.calls) == 5
    argvs = [argv for argv, _timeout in runner.calls]
    assert all(argv[0] in {"ssh", "scp"} for argv in argvs)
    remote_job = "/Users/jix/.cache/minimax-movies/job-1"

    mkdir_argv = argvs[0]
    assert mkdir_argv[0] == "ssh" and mkdir_argv[-2] == "mac-studio"
    assert "mkdir -p" in mkdir_argv[-1] and remote_job in mkdir_argv[-1]

    upload_argv = argvs[1]
    assert upload_argv[0] == "scp"
    assert upload_argv[-2] == str(first)
    assert upload_argv[-1] == f"mac-studio:{remote_job}/first.png"

    render_argv, timeout = runner.calls[2]
    assert render_argv[0] == "ssh" and render_argv[-2] == "mac-studio"
    cmd = render_argv[-1]
    assert timeout == 123.0
    assert "PATH=/Users/jix/bin:$PATH" in cmd
    assert "H3_VAE_BF16=1" in cmd
    assert "/Users/jix/src/h3-metal/h3" in cmd
    assert "-d /Users/jix/models/MiniMax-H3" in cmd
    assert "--fasth3" in cmd
    assert "--use-int8-row-fc2" in cmd
    assert "--first-frame" in cmd and f"{remote_job}/first.png" in cmd
    assert "--width 768 --height 448 --frames 56 --steps 4 --seed 7" in cmd
    assert "-o" in cmd and f"{remote_job}/out.mp4" in cmd
    assert "red fox" in cmd and "'" in cmd  # prompt is shell-quoted

    download_argv = argvs[3]
    assert download_argv[0] == "scp"
    assert download_argv[-2] == f"mac-studio:{remote_job}/out.mp4"
    assert download_argv[-1] == str(out.with_name(out.name + ".native.part"))

    cleanup_argv = argvs[4]
    assert cleanup_argv[0] == "ssh" and cleanup_argv[-2] == "mac-studio"
    assert "rm -rf" in cleanup_argv[-1] and remote_job in cleanup_argv[-1]


def test_client_omits_first_frame_when_none(tmp_path):
    cfg = load_workers_config(_write(tmp_path, _config()))
    runner = FakeRunner()
    client = H3MetalClient(
        cfg.shot_worker,
        cfg.render_defaults,
        command_runner=runner,
        job_id_factory=lambda shot_id, seed: "job-2",
    )
    out = tmp_path / "clip.mp4"
    client.render(
        {"id": "s02"},
        prompt="prompt",
        first_frame=None,
        seed=1,
        width=512,
        height=512,
        frames=22,
        output_path=out,
    )
    render_cmd = runner.calls[2][0][-1]
    assert "--first-frame" not in render_cmd
    assert len(runner.calls) == 4  # mkdir, render, download, cleanup (no upload)


@pytest.mark.parametrize(
    "width,height",
    [(768, 720), (16, 64), (1344, 800), (1024, 1024)],
)
def test_client_rejects_invalid_h3_metal_geometry_before_ssh(tmp_path, width, height):
    cfg = load_workers_config(_write(tmp_path, _config()))
    runner = FakeRunner()
    client = H3MetalClient(cfg.shot_worker, cfg.render_defaults, command_runner=runner)
    with pytest.raises(WorkerError) as exc:
        client.render(
            {"id": "s01"}, prompt="p", first_frame=None, seed=0,
            width=width, height=height, frames=49, output_path=tmp_path / "o.mp4",
        )
    assert "geometry" in str(exc.value).lower()
    assert runner.calls == []


def test_client_rejects_ref2va_and_missing_first_frame_before_ssh(tmp_path):
    cfg = load_workers_config(_write(tmp_path, _config()))
    runner = FakeRunner()
    client = H3MetalClient(cfg.shot_worker, cfg.render_defaults, command_runner=runner)
    ref = tmp_path / "ref.png"
    ref.write_bytes(tiny_png())
    with pytest.raises(WorkerError) as exc:
        client.render(
            {"id": "s01"}, prompt="p", first_frame=None, references=[ref], seed=0,
            width=768, height=448, frames=49, output_path=tmp_path / "o.mp4",
        )
    assert "ref2va" in str(exc.value).lower()
    assert runner.calls == []

    with pytest.raises(WorkerError) as exc:
        client.render(
            {"id": "s01"}, prompt="p", first_frame=tmp_path / "absent.png", seed=0,
            width=768, height=448, frames=49, output_path=tmp_path / "o.mp4",
        )
    assert "first" in str(exc.value).lower() or "missing" in str(exc.value).lower()
    assert runner.calls == []


def test_client_failures_raise_worker_error_and_leave_no_output(tmp_path):
    cfg = load_workers_config(_write(tmp_path, _config()))
    runner = FakeRunner(fail_substring="--width")
    client = H3MetalClient(cfg.shot_worker, cfg.render_defaults, command_runner=runner)
    out = tmp_path / "out.mp4"
    with pytest.raises(WorkerError) as exc:
        client.render(
            {"id": "s01"}, prompt="p", first_frame=None, seed=0,
            width=768, height=448, frames=49, output_path=out,
        )
    assert "boom from remote" in str(exc.value)
    assert not out.exists()

    runner2 = FakeRunner()
    client2 = H3MetalClient(
        cfg.shot_worker, cfg.render_defaults, command_runner=runner2,
        job_id_factory=lambda shot_id, seed: "job-x",
    )
    # simulate scp download not producing a file
    runner2.clip_bytes = b""
    with pytest.raises(WorkerError):
        client2.render(
            {"id": "s01"}, prompt="p", first_frame=None, seed=0,
            width=768, height=448, frames=49, output_path=tmp_path / "out2.mp4",
        )
    assert not (tmp_path / "out2.mp4").exists()
