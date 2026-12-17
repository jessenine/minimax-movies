"""H3 frame-grid snapping and trimming rendered clips back to the planned duration (e05s01)."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from minimax_movies.errors import ShootError
from minimax_movies.shoot.h3_graph import build_h3_graph
from minimax_movies.shoot.trim import h3_grid_length, trim_clip_to_frames
from tests.shoot.conftest import capability_snapshot


def test_h3_grid_length_snaps_up_to_17k_plus_5():
    assert h3_grid_length(5) == 5
    assert h3_grid_length(90) == 90  # 17*5 + 5
    assert h3_grid_length(124) == 124
    assert h3_grid_length(168) == 175  # 7 s at 24 fps
    assert h3_grid_length(175) == 175
    assert h3_grid_length(192) == 192  # 8 s at 24 fps
    assert h3_grid_length(193) == 209


def test_h3_grid_length_rejects_non_positive():
    with pytest.raises(ValueError):
        h3_grid_length(0)
    with pytest.raises(ValueError):
        h3_grid_length(-4)


def _shot(**overrides):
    shot = {
        "id": "s01",
        "order": 1,
        "scene": 1,
        "duration_seconds": 8,
        "prompt": "painterly Mars dome.",
        "motion": "slow push-in",
        "camera": "locked-off",
        "references": [],
        "audio": {"dialogue": [], "sfx": []},
        "music_cue": "main-theme",
        "engine": "minimax-h3-image-to-video",
        "width": 1280,
        "height": 704,
        "fps": 24,
        "seed": 1234,
    }
    shot.update(overrides)
    return shot


def test_graph_snaps_seven_second_shot_to_175_frames():
    from minimax_movies.comfy.workers import load_workers_config

    cfg = load_workers_config()
    graph = build_h3_graph(
        _shot(duration_seconds=7), "s01.png", capability_snapshot(), cfg.render_defaults
    )
    by_class = {node["class_type"]: node for node in graph.values()}
    assert by_class["MiniMaxH3ImageToVideo"]["inputs"]["length"] == 175


def _ffprobe_video_duration_and_frames(path):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    streams = json.loads(out.stdout)["streams"]
    video = [s for s in streams if s.get("codec_type") == "video"][0]
    return int(video.get("nb_frames") or 0), float(video.get("duration") or 0)


def test_trim_clip_to_frames_clips_175_frames_to_planned_168(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    src = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=8:size=160x90:rate=24",
            "-frames:v",
            "175",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    frames, duration = _ffprobe_video_duration_and_frames(src)
    assert frames == 175 and duration == pytest.approx(175 / 24, abs=0.05)

    trim_clip_to_frames(src, 168, 24)
    frames, duration = _ffprobe_video_duration_and_frames(src)
    assert frames == 168
    assert duration == pytest.approx(7.0, abs=0.01)


def test_trim_clip_rejects_missing_file(tmp_path):
    with pytest.raises(ShootError):
        trim_clip_to_frames(tmp_path / "nope.mp4", 168, 24)


def test_runner_trims_only_shots_off_the_h3_grid(fake_comfy, movie_dir):
    from minimax_movies.comfy.client import ComfyClient
    from minimax_movies.comfy.workers import load_workers_config
    from minimax_movies.errors import ClipProbeError
    from minimax_movies.shoot.runner import run_shots
    import yaml

    calls = []
    trimmed: set[str] = set()

    def trim_fn(path, frames, fps):
        calls.append((path.parent.name, frames, fps))
        trimmed.add(path.parent.name)

    def stub_probe(path, shot):
        shot_id = shot["id"]
        if shot["duration_seconds"] == 7 and shot_id not in trimmed:
            # H3 renders 7 s (168 frames) as 175 frames on its 17k+5 grid
            raise ClipProbeError(
                f"shot {shot_id}: duration expected 7.00s, got 7.29s",
                shot=shot_id,
                expected=7.0,
                actual=175 / 24,
            )
        return {
            "width": shot["width"],
            "height": shot["height"],
            "fps": shot["fps"],
            "duration": shot["duration_seconds"],
        }

    result = run_shots(
        movie_dir,
        ComfyClient(fake_comfy.base_url),
        load_workers_config(),
        clip_probe_fn=stub_probe,
        trim_fn=trim_fn,
    )
    plan = yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))
    # s01/s02 are 8 s = 192 frames (on the 17k+5 grid); s03/s04 are 7 s = 168 -> 175 rendered
    assert [c[0] for c in calls] == ["s03", "s04"]
    assert [c[1] for c in calls] == [168, 168]
    assert all(c[2] == 24 for c in calls)
    assert all(entry["status"] == "done" for entry in result["shots"])
    assert plan["shots"][2]["duration_seconds"] == 7
    for shot_id in ("s03", "s04"):
        meta = json.loads(
            (movie_dir / "shots" / shot_id / "shot.json").read_text(encoding="utf-8")
        )
        assert meta["clip"]["duration"] == 7
        assert meta["digest"] == __import__("hashlib").sha256(
            (movie_dir / "shots" / shot_id / "clip.mp4").read_bytes()
        ).hexdigest()
