"""Cross-shot continuity: last-frame dependency extraction and runner conditioning."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from minimax_movies.cli import main
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import ShootError
from minimax_movies.shoot.continuity import extract_last_frame
from minimax_movies.shoot.runner import run_shots


def _stub_probe(path, shot):
    return {
        "width": shot["width"],
        "height": shot["height"],
        "fps": shot["fps"],
        "duration": shot["duration_seconds"],
    }


def test_extract_last_frame_builds_ffmpeg_command_and_returns_output(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"clip-bytes")
    out = tmp_path / "shots" / "s02" / "continuity.png"
    seen = []

    def run(cmd):
        seen.append(cmd)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG fake")
        return 0, "", ""

    result = extract_last_frame(clip, out, run=run)
    assert result == out
    assert len(seen) == 1
    cmd = seen[0]
    assert cmd[0] == "ffmpeg"
    assert "-sseof" in cmd and "-1" in cmd
    assert str(clip) in cmd and str(out) in cmd
    assert "-frames:v" in cmd and "1" in cmd


def test_extract_last_frame_missing_clip_fails_closed(tmp_path):
    with pytest.raises(ShootError):
        extract_last_frame(tmp_path / "missing.mp4", tmp_path / "out.png")


def test_extract_last_frame_ffmpeg_error_or_empty_output_fails_closed(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"clip-bytes")
    with pytest.raises(ShootError):
        extract_last_frame(
            clip, tmp_path / "out.png", run=lambda cmd: (1, "", "boom")
        )
    with pytest.raises(ShootError):
        extract_last_frame(
            clip, tmp_path / "out.png", run=lambda cmd: (0, "", "")
        )


def test_continuity_runner_uses_previous_clip_last_frame_and_records_conditioning(
    fake_comfy, movie_dir
):
    plan = yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))
    plan["continuity"] = "previous-frame"
    plan["shots"][1]["continue_from"] = plan["shots"][0]["id"]
    (movie_dir / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    # s02 storyboard still is intentionally removed: continuity must not require it.
    for suffix in (".png",):
        still = movie_dir / "storyboard" / f"{plan['shots'][1]['id']}{suffix}"
        if still.is_file():
            still.unlink()
    extracted = []

    def fake_extract(dep_clip: Path, out_path: Path) -> Path:
        extracted.append((dep_clip, out_path))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"\x89PNG continuity")
        return out_path

    run_shots(
        movie_dir,
        ComfyClient(fake_comfy.base_url),
        load_workers_config(),
        only="s01",
        clip_probe_fn=_stub_probe,
    )
    run_shots(
        movie_dir,
        ComfyClient(fake_comfy.base_url),
        load_workers_config(),
        only="s02",
        clip_probe_fn=_stub_probe,
        extract_frame_fn=fake_extract,
    )
    assert len(extracted) == 1
    dep_clip, out_path = extracted[0]
    assert dep_clip == movie_dir / "shots" / "s01" / "clip.mp4"
    assert out_path == movie_dir / "shots" / "s02" / "continuity.png"
    uploads = [c for c in fake_comfy.calls if c["path"] == "/upload/image"]
    assert any(b"continuity.png" in c["body"] for c in uploads)
    graph = fake_comfy.prompt_graphs[-1]
    load = [n for n in graph.values() if n["class_type"] == "LoadImage"][0]
    assert "continuity.png" in load["inputs"]["image"]
    meta = json.loads(
        (movie_dir / "shots" / "s02" / "shot.json").read_text(encoding="utf-8")
    )
    assert meta["conditioning"] == {
        "source": "shots/s01/clip.mp4",
        "image": "shots/s02/continuity.png",
    }


def test_continuity_runner_fails_closed_when_dependency_clip_missing(fake_comfy, movie_dir):
    plan = yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))
    plan["continuity"] = "previous-frame"
    plan["shots"][1]["continue_from"] = plan["shots"][0]["id"]
    (movie_dir / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    with pytest.raises(ShootError) as exc:
        run_shots(
            movie_dir,
            ComfyClient(fake_comfy.base_url),
            load_workers_config(),
            only="s02",
            clip_probe_fn=_stub_probe,
        )
    assert "depends on s01" in str(exc.value)
    assert fake_comfy.prompt_attempts == 0


def test_compiler_continuity_plan_and_determinism(tmp_path):
    from minimax_movies.brief import load_brief
    from minimax_movies.interview.question_bank import load_question_bank
    from minimax_movies.plan.compiler import compile_plan, plan_yaml

    brief = load_brief(Path(__file__).resolve().parents[2] / "examples" / "briefs" / "tiny-robot.yaml")
    bank = load_question_bank()
    plan = compile_plan(brief, bank, continuity="previous-frame")
    assert plan["continuity"] == "previous-frame"
    ids = [s["id"] for s in plan["shots"]]
    assert "continue_from" not in plan["shots"][0]
    assert [s.get("continue_from") for s in plan["shots"][1:]] == ids[:-1]
    assert plan_yaml(plan) == plan_yaml(compile_plan(brief, bank, continuity="previous-frame"))
    with pytest.raises(Exception):
        compile_plan(brief, bank, continuity="bogus")
    r2v = yaml.safe_load(yaml.safe_dump(brief))
    r2v["render"]["engine"] = "minimax-h3-reference-to-video"
    with pytest.raises(Exception):
        compile_plan(r2v, bank, continuity="previous-frame")


def test_plan_cli_writes_continuity_plan_and_guards_mismatch(tmp_path, capsys):
    movie = tmp_path / "movie"
    movie.mkdir()
    shutil.copy(
        Path(__file__).resolve().parents[2] / "examples" / "briefs" / "tiny-robot.yaml",
        movie / "brief.yaml",
    )
    code = main(["plan", str(movie), "--continuity", "previous-frame"])
    assert code == 0, capsys.readouterr()
    plan = yaml.safe_load((movie / "plan.yaml").read_text(encoding="utf-8"))
    assert plan["continuity"] == "previous-frame"
    assert plan["shots"][1]["continue_from"] == "s01"
    plan_md = (movie / "plan.md").read_text(encoding="utf-8")
    assert "Continuity" in plan_md
