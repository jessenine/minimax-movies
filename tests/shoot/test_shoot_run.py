"""Shoot runner: submit/poll/download, resume, --only, retry and failure (e05s01 t02)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.cli import main
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import ClipProbeError, ShootError
from minimax_movies.shoot import clip_probe as clip_probe_mod
from minimax_movies.shoot.runner import run_shots
from tests.shoot.conftest import write_sources_manifest


def _plan(movie: Path) -> dict:
    return yaml.safe_load((movie / "plan.yaml").read_text(encoding="utf-8"))


def _shot_json(movie: Path, shot_id: str) -> dict:
    return json.loads((movie / "shots" / shot_id / "shot.json").read_text(encoding="utf-8"))


def _stub_probe(path: Path, shot: dict) -> dict:
    return {"width": shot["width"], "height": shot["height"], "fps": shot["fps"], "duration": shot["duration_seconds"]}


def _client(fake_comfy) -> ComfyClient:
    return ComfyClient(fake_comfy.base_url)


def _cfg():
    return load_workers_config()


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_run_shots_renders_all_and_writes_shot_json(fake_comfy, movie_dir):
    plan = _plan(movie_dir)
    result = run_shots(
        movie_dir, _client(fake_comfy), _cfg(), clip_probe_fn=_stub_probe
    )
    assert [entry["shot"] for entry in result["shots"]] == ["s01", "s02", "s03", "s04"]
    assert fake_comfy.prompt_attempts == 4
    assert len(fake_comfy.prompt_graphs) == 4
    uploads = [c for c in fake_comfy.calls if c["path"] == "/upload/image"]
    assert len(uploads) == 4  # one still uploaded per shot
    for index, shot in enumerate(plan["shots"]):
        shot_id = shot["id"]
        clip = movie_dir / "shots" / shot_id / "clip.mp4"
        assert clip.is_file()
        data = clip.read_bytes()
        assert data == fake_comfy.video_bytes
        meta = _shot_json(movie_dir, shot_id)
        assert meta["shot"] == shot_id
        assert meta["prompt_id"] == f"pid-shot-{index + 1}"
        assert meta["worker"] == "cruisah"
        assert meta["seed"] == shot["seed"]
        assert meta["attempts"] == 1
        assert meta["duration"] == shot["duration_seconds"]
        assert meta["file"] == f"shots/{shot_id}/clip.mp4"
        assert meta["digest"] == hashlib.sha256(data).hexdigest()
        assert meta["status"] == "done"
        graph = fake_comfy.prompt_graphs[index]
        by_class = {n["class_type"]: n for n in graph.values()}
        assert by_class["RandomNoise"]["inputs"]["noise_seed"] == shot["seed"]
        assert by_class["LoadImage"]["inputs"]["image"] == f"{shot_id}.png"
        assert by_class["SaveVideo"]["inputs"]["filename_prefix"] == f"shots/{shot_id}"


def test_resume_skips_done_shots_with_matching_digest(fake_comfy, movie_dir):
    run_shots(movie_dir, _client(fake_comfy), _cfg(), clip_probe_fn=_stub_probe)
    attempts_before = fake_comfy.prompt_attempts
    metas_before = {sid: _shot_json(movie_dir, sid) for sid in ["s01", "s02", "s03", "s04"]}

    result = run_shots(movie_dir, _client(fake_comfy), _cfg(), clip_probe_fn=_stub_probe)
    assert fake_comfy.prompt_attempts == attempts_before
    assert all(entry["status"] == "skipped" for entry in result["shots"])
    assert {sid: _shot_json(movie_dir, sid) for sid in metas_before} == metas_before


def test_missing_clip_is_rerendered_and_force_rerenders_all(fake_comfy, movie_dir):
    run_shots(movie_dir, _client(fake_comfy), _cfg(), clip_probe_fn=_stub_probe)
    assert fake_comfy.prompt_attempts == 4
    (movie_dir / "shots" / "s02" / "clip.mp4").unlink()

    run_shots(movie_dir, _client(fake_comfy), _cfg(), clip_probe_fn=_stub_probe)
    assert fake_comfy.prompt_attempts == 5  # only missing s02 redone

    run_shots(movie_dir, _client(fake_comfy), _cfg(), force=True, clip_probe_fn=_stub_probe)
    assert fake_comfy.prompt_attempts == 9  # all four redone


def test_only_renders_one_shot(fake_comfy, movie_dir):
    result = run_shots(
        movie_dir, _client(fake_comfy), _cfg(), only="s02", clip_probe_fn=_stub_probe
    )
    assert [entry["shot"] for entry in result["shots"]] == ["s02"]
    assert fake_comfy.prompt_attempts == 1
    assert (movie_dir / "shots" / "s02" / "clip.mp4").is_file()
    assert not (movie_dir / "shots" / "s01" / "clip.mp4").exists()
    assert not (movie_dir / "shots" / "s03" / "clip.mp4").exists()


def test_unknown_only_shot_raises(fake_comfy, movie_dir):
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s99", clip_probe_fn=_stub_probe)
    assert "s99" in str(exc.value)


def test_worker_error_retried_once_with_same_seed_and_attempts_recorded(fake_comfy, movie_dir):
    fake_comfy.prompt_failure_statuses = [500]
    run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    meta = _shot_json(movie_dir, "s01")
    assert meta["status"] == "done"
    assert meta["attempts"] == 2
    assert fake_comfy.prompt_attempts == 2
    assert len(fake_comfy.prompt_graphs) == 1
    noise = [n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "RandomNoise"][0]
    assert noise["inputs"]["noise_seed"] == meta["seed"]


def test_final_failure_leaves_status_failed_and_names_shot(fake_comfy, movie_dir, capsys):
    fake_comfy.prompt_failure_statuses = [500, 500]
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    assert "s01" in str(exc.value)
    meta = _shot_json(movie_dir, "s01")
    assert meta["status"] == "failed"
    assert meta["attempts"] == 2
    assert not (movie_dir / "shots" / "s01" / "clip.mp4").exists()

    fake_comfy.prompt_failure_statuses = [500, 500]
    code, out, err = _run(
        capsys, "shoot", str(movie_dir), "--only", "s01", "--url", fake_comfy.base_url
    )
    assert code == 1
    assert "s01" in (out + err)


def test_missing_output_fails_naming_shot(fake_comfy, movie_dir):
    fake_comfy.drop_video_outputs = True
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    message = str(exc.value)
    assert "s01" in message
    assert "output" in message.lower()
    meta = _shot_json(movie_dir, "s01")
    assert meta["status"] == "failed"


def test_zero_byte_clip_fails_naming_shot(fake_comfy, movie_dir):
    fake_comfy.video_bytes = b""
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    message = str(exc.value)
    assert "s01" in message
    assert "zero" in message.lower()


def test_missing_storyboard_still_fails_naming_shot(fake_comfy, movie_dir):
    (movie_dir / "storyboard" / "s01.png").unlink()
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    message = str(exc.value)
    assert "s01" in message
    assert "still" in message.lower()


def test_clip_probe_failure_marks_shot_failed(fake_comfy, movie_dir):
    def failing_probe(path, shot):
        raise ClipProbeError(
            f"shot {shot['id']}: resolution expected 1280x720, got 640x360",
            shot=shot["id"],
            expected="1280x720",
            actual="640x360",
        )

    with pytest.raises(ClipProbeError) as exc:
        run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=failing_probe)
    assert exc.value.shot == "s01"
    meta = _shot_json(movie_dir, "s01")
    assert meta["status"] == "failed"
    assert "expected" in meta["error"].lower()


def test_uses_existing_capabilities_json_without_probing(fake_comfy, movie_dir):
    snap = json.loads((movie_dir / "capabilities.json").read_text(encoding="utf-8"))
    snap["model_choices"]["UNETLoader"]["unet_name"] = ["snapshot-only_fl2va.safetensors"]
    (movie_dir / "capabilities.json").write_text(json.dumps(snap), encoding="utf-8")
    fake_comfy.object_info = {}
    fake_comfy.calls.clear()
    run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    assert not any("/object_info" in call["path"] for call in fake_comfy.calls)
    unet = [n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "UNETLoader"][0]
    assert unet["inputs"]["unet_name"] == "snapshot-only_fl2va.safetensors"


def test_reference_engine_uploads_character_refs(fake_comfy, movie_dir):
    plan = _plan(movie_dir)
    plan["shots"][0]["engine"] = "minimax-h3-reference-to-video"
    (movie_dir / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    write_sources_manifest(
        movie_dir,
        [
            {"id": "src-001", "name": "pip.png", "role": "character_ref", "character": "Pip"},
            {"id": "src-002", "name": "other.png", "role": "character_ref", "character": "Nobody"},
        ],
    )
    run_shots(movie_dir, _client(fake_comfy), _cfg(), only="s01", clip_probe_fn=_stub_probe)
    uploads = [c for c in fake_comfy.calls if c["path"] == "/upload/image"]
    assert len(uploads) == 1  # only Pip's character reference for shot s01
    assert b"src-001-pip.png" in uploads[0]["body"]
    graph = fake_comfy.prompt_graphs[0]
    classes = [n["class_type"] for n in graph.values()]
    assert "MiniMaxH3ReferenceToVideo" in classes
    assert "MiniMaxH3ImageToVideo" not in classes


def test_cli_shoot_renders_with_probe(fake_comfy, movie_dir, capsys, monkeypatch):
    monkeypatch.setattr(clip_probe_mod, "probe_clip", _stub_probe)
    code, out, err = _run(capsys, "shoot", str(movie_dir), "--url", fake_comfy.base_url)
    assert code == 0, out + err
    assert fake_comfy.prompt_attempts == 4
    assert (movie_dir / "shots" / "s01" / "clip.mp4").is_file()
    code, out, err = _run(
        capsys, "shoot", str(movie_dir), "--only", "s02", "--url", fake_comfy.base_url
    )
    assert code == 0, out + err
    assert fake_comfy.prompt_attempts == 4  # s02 already done: skipped
