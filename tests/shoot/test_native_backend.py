"""Shoot runner native h3-metal backend integration (e13s02)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

import minimax_movies.shoot.runner as runner_mod
from minimax_movies.cli import main
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import ShootError, WorkerError
from minimax_movies.shoot.runner import run_shots
from minimax_movies.shoot.trim import h3_grid_length
from tests.conftest import tiny_png


def _plan(movie: Path) -> dict:
    return yaml.safe_load((movie / "plan.yaml").read_text(encoding="utf-8"))


def _write_plan(movie: Path, plan: dict) -> None:
    (movie / "plan.yaml").write_text(yaml.safe_dump(plan), encoding="utf-8")


def _meta(movie: Path, shot_id: str) -> dict:
    return json.loads((movie / "shots" / shot_id / "shot.json").read_text(encoding="utf-8"))


def _probe(path: Path, shot: dict) -> dict:
    return {
        "width": shot["width"],
        "height": shot["height"],
        "fps": shot["fps"],
        "duration": shot["duration_seconds"],
    }


class FakeNative:
    def __init__(self, clip_bytes: bytes = b"fake-native-mp4", failures: int = 0):
        self.calls: list[dict] = []
        self.clip_bytes = clip_bytes
        self.failures = failures

    def render(
        self,
        shot: dict,
        *,
        prompt: str,
        first_frame: Path | None,
        references,
        seed: int,
        width: int,
        height: int,
        frames: int,
        output_path: Path,
        timeout: float | None = None,
    ) -> str:
        self.calls.append(
            {
                "shot": dict(shot),
                "prompt": prompt,
                "first_frame": first_frame,
                "references": list(references or []),
                "seed": seed,
                "width": width,
                "height": height,
                "frames": frames,
                "output_path": output_path,
                "timeout": timeout,
            }
        )
        if self.failures > 0:
            self.failures -= 1
            raise WorkerError("native boom")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(self.clip_bytes)
        return f"native-{shot['id']}-{seed}"


def _fake_extract(dep: Path, out: Path) -> Path:
    assert dep.is_file()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(tiny_png(16, 9))
    return out


def test_native_run_renders_all_shots_with_first_frame_prompt_and_worker_provenance(movie_dir):
    cfg = load_workers_config()
    plan = _plan(movie_dir)
    fake = FakeNative()
    result = run_shots(
        movie_dir,
        None,
        cfg,
        clip_probe_fn=_probe,
        native_client=fake,
    )
    assert [entry["shot"] for entry in result["shots"]] == ["s01", "s02", "s03", "s04"]
    assert len(fake.calls) == 4
    for index, shot in enumerate(plan["shots"]):
        shot_id = shot["id"]
        call = fake.calls[index]
        clip = movie_dir / "shots" / shot_id / "clip.mp4"
        assert clip.read_bytes() == fake.clip_bytes
        meta = _meta(movie_dir, shot_id)
        assert meta["worker"] == "mac-studio"
        assert meta["prompt_id"] == f"native-{shot_id}-{shot['seed']}"
        assert meta["seed"] == shot["seed"]
        assert meta["attempts"] == 1
        assert meta["digest"] == hashlib.sha256(fake.clip_bytes).hexdigest()
        assert meta["status"] == "done"
        assert meta["file"] == f"shots/{shot_id}/clip.mp4"
        assert meta["engine"] == shot["engine"]
        assert "conditioning" not in meta
        assert call["prompt"] == shot["prompt"]
        assert call["first_frame"] == movie_dir / "storyboard" / f"{shot_id}.png"
        assert call["references"] == []
        assert call["seed"] == shot["seed"]
        assert call["width"] == shot["width"]
        assert call["height"] == shot["height"]
        expected_frames = h3_grid_length(round(shot["duration_seconds"] * shot["fps"]))
        assert call["frames"] == expected_frames
        assert call["timeout"] == cfg.render_defaults["job_timeout_seconds"]


def test_native_run_supports_resume_only_and_force(movie_dir):
    cfg = load_workers_config()
    fake = FakeNative()
    run_shots(movie_dir, None, cfg, only="s01", clip_probe_fn=_probe, native_client=fake)
    assert len(fake.calls) == 1
    assert not (movie_dir / "shots" / "s02" / "clip.mp4").exists()

    fake2 = FakeNative()
    result = run_shots(movie_dir, None, cfg, clip_probe_fn=_probe, native_client=fake2)
    statuses = {entry["shot"]: entry["status"] for entry in result["shots"]}
    assert statuses["s01"] == "skipped"
    assert statuses["s02"] == "done"
    assert len(fake2.calls) == 3

    fake3 = FakeNative()
    run_shots(movie_dir, None, cfg, force=True, only="s01", clip_probe_fn=_probe, native_client=fake3)
    assert len(fake3.calls) == 1


def test_native_continuity_passes_continuity_frame_and_records_provenance(movie_dir):
    cfg = load_workers_config()
    plan = _plan(movie_dir)
    plan["shots"][1]["continue_from"] = "s01"
    _write_plan(movie_dir, plan)
    fake = FakeNative()
    run_shots(
        movie_dir,
        None,
        cfg,
        clip_probe_fn=_probe,
        extract_frame_fn=_fake_extract,
        native_client=fake,
    )
    assert len(fake.calls) == 4
    s02_call = fake.calls[1]
    assert s02_call["first_frame"] == movie_dir / "shots" / "s02" / "continuity.png"
    meta = _meta(movie_dir, "s02")
    assert meta["worker"] == "mac-studio"
    assert meta["conditioning"] == {
        "source": "shots/s01/clip.mp4",
        "image": "shots/s02/continuity.png",
    }
    assert "conditioning" not in _meta(movie_dir, "s01")


def test_native_missing_still_fails_closed_before_render(movie_dir):
    cfg = load_workers_config()
    (movie_dir / "storyboard" / "s01.png").unlink()
    fake = FakeNative()
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, None, cfg, only="s01", clip_probe_fn=_probe, native_client=fake)
    assert "s01" in str(exc.value) and "still" in str(exc.value).lower()
    assert fake.calls == []


def test_native_missing_continuity_dependency_fails_closed_before_render(movie_dir):
    cfg = load_workers_config()
    plan = _plan(movie_dir)
    plan["shots"][1]["continue_from"] = "s01"
    _write_plan(movie_dir, plan)
    fake = FakeNative()
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, None, cfg, only="s02", clip_probe_fn=_probe, native_client=fake)
    assert "s01" in str(exc.value)
    assert fake.calls == []


def test_native_worker_error_retries_same_seed_and_records_attempts(movie_dir):
    cfg = load_workers_config()
    fake = FakeNative(failures=1)
    run_shots(movie_dir, None, cfg, only="s01", clip_probe_fn=_probe, native_client=fake)
    meta = _meta(movie_dir, "s01")
    assert meta["status"] == "done"
    assert meta["attempts"] == 2
    assert meta["worker"] == "mac-studio"
    assert [call["seed"] for call in fake.calls] == [1234, 1234]


def test_native_final_failure_writes_failed_meta_with_native_worker(movie_dir):
    cfg = load_workers_config()
    fake = FakeNative(failures=2)
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, None, cfg, only="s01", clip_probe_fn=_probe, native_client=fake)
    assert "s01" in str(exc.value)
    meta = _meta(movie_dir, "s01")
    assert meta["status"] == "failed"
    assert meta["worker"] == "mac-studio"
    assert meta["attempts"] == 2
    assert not (movie_dir / "shots" / "s01" / "clip.mp4").exists()


def test_native_qa_path_passes_and_records_native_prompt_id(movie_dir):
    cfg = load_workers_config()
    fake = FakeNative()

    def frame_run(paths):
        rel = "shots/s01/qa-contact-sheet.png"
        p = movie_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(tiny_png(8, 4))
        return 0, rel, rel

    result = run_shots(
        movie_dir,
        None,
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_probe,
        native_client=fake,
        qa_frame_run=frame_run,
        qa_judge=lambda shot, sheet: {
            "verdict": "pass",
            "reason": "matches plan",
            "backend": "local-deepseek-1214",
            "errors": [],
            "attempted_backends": ["local-deepseek-1214"],
        },
    )
    assert result["shots"][0]["status"] == "done"
    meta = _meta(movie_dir, "s01")
    assert meta["worker"] == "mac-studio"
    assert meta["qa"]["status"] == "passed"
    assert meta["qa"]["attempts"][0]["prompt_id"] == "native-s01-1234"


def test_native_contract_qa_uses_blind_observation_and_records_checks(movie_dir):
    cfg = load_workers_config()
    plan = _plan(movie_dir)
    contract = {
        "characters": [{"name": "Pip", "count": 1}],
        "required_events": ["Pip approaches the cracked condenser"],
        "forbidden": ["additional robots"],
    }
    plan["shots"][0]["contract"] = contract
    _write_plan(movie_dir, plan)
    fake = FakeNative()
    from minimax_movies.contracts import contract_requirements

    requirements = contract_requirements(contract)
    prompts = []

    def qa_transport(url, payload, timeout):
        text = payload["messages"][0]["content"][0]["text"]
        prompts.append(text)
        if "Blind clip observation" in text:
            content = json.dumps({
                "characters": [{"description": "one egg-shaped robot", "count": 1}],
                "objects": ["trowel"],
                "actions": ["0-2s robot looks at a pipe"],
                "start_state": "dry",
                "end_state": "still dry",
                "anomalies": [],
            })
        else:
            checks = [
                {"requirement": req, "result": "pass", "evidence": "0-2s visible"}
                for req in requirements
            ]
            content = json.dumps({"shot_id": "s01", "checks": checks, "reason": "matches"})
        return {"choices": [{"message": {"content": content}}]}

    def frame_run(paths):
        rel = "shots/s01/qa-contact-sheet.png"
        p = movie_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(tiny_png(8, 4))
        return 0, rel, rel

    result = run_shots(
        movie_dir,
        None,
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_probe,
        native_client=fake,
        qa_frame_run=frame_run,
        qa_transport=qa_transport,
    )
    assert result["shots"][0]["status"] == "done"
    meta = _meta(movie_dir, "s01")
    assert meta["qa"]["status"] == "passed"
    assert meta["qa"]["attempts"][0]["backend"] == "local-deepseek-1214"
    assert len(meta["qa"]["attempts"][0]["checks"]) == len(requirements)
    assert len(prompts) == 2
    assert "Blind clip observation" in prompts[0]
    assert plan["shots"][0]["prompt"] not in prompts[0]
    assert "Semantic shot contract comparison" in prompts[1]


def test_native_rejects_reference_to_video_engine(movie_dir):
    cfg = load_workers_config()
    plan = _plan(movie_dir)
    plan["shots"][0]["engine"] = "minimax-h3-reference-to-video"
    _write_plan(movie_dir, plan)
    fake = FakeNative()
    with pytest.raises(ShootError) as exc:
        run_shots(movie_dir, None, cfg, only="s01", clip_probe_fn=_probe, native_client=fake)
    assert "Ref2VA" in str(exc.value)
    assert fake.calls == []


def test_explicit_comfyui_client_keeps_legacy_backend(fake_comfy, movie_dir):
    cfg = load_workers_config()
    assert cfg.shot_worker.kind == "h3-metal"
    result = run_shots(
        movie_dir,
        ComfyClient(fake_comfy.base_url),
        cfg,
        only="s01",
        clip_probe_fn=_probe,
    )
    assert result["shots"][0]["status"] == "done"
    assert fake_comfy.prompt_attempts == 1
    assert _meta(movie_dir, "s01")["worker"] == "cruisah"


def test_cli_shoot_selects_native_by_default_and_comfy_with_url(fake_comfy, movie_dir, monkeypatch, capsys):
    captured = []

    def fake_run(movie_dir, client, cfg, **kwargs):
        captured.append({"movie_dir": movie_dir, "client": client, "cfg": cfg, "kwargs": kwargs})
        return {"shots": []}

    monkeypatch.setattr(runner_mod, "run_shots", fake_run)
    code = main(["shoot", str(movie_dir), "--only", "s01"])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert captured[0]["client"] is None
    assert captured[0]["cfg"].shot_worker.kind == "h3-metal"

    code = main(["shoot", str(movie_dir), "--only", "s01", "--url", fake_comfy.base_url])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert isinstance(captured[1]["client"], ComfyClient)
    assert captured[1]["client"].base_url == fake_comfy.base_url
