"""QA frame sampling: five ffmpeg frames tiled into qa-contact-sheet.png (e05s02 t01)."""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from minimax_movies.errors import QaError
from minimax_movies.qa.vision import prepare_qa_frames, sample_contact_sheet
from tests.conftest import tiny_png


def _shot():
    return {"id": "s01", "duration_seconds": 8, "fps": 24, "width": 1280, "height": 720, "seed": 1234}


def _fake_ffmpeg_run(cmd):
    out = Path(cmd[-1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(tiny_png(1600, 180))
    _fake_ffmpeg_run.calls.append(cmd)
    return 0, "", ""


_fake_ffmpeg_run.calls = []


def test_sample_contact_sheet_uses_five_frame_tile_and_records_in_shot_json(tmp_path):
    movie = tmp_path / "movie"
    shot_dir = movie / "shots" / "s01"
    shot_dir.mkdir(parents=True)
    (shot_dir / "shot.json").write_text(json.dumps({"shot": "s01", "status": "done"}), encoding="utf-8")
    clip = shot_dir / "clip.mp4"
    clip.write_bytes(b"fake-clip")
    _fake_ffmpeg_run.calls = []
    info = prepare_qa_frames(movie, _shot(), clip, run=_fake_ffmpeg_run, thumb_width=320, thumb_height=180)

    sheet = shot_dir / "qa-contact-sheet.png"
    assert sheet.is_file() and sheet.stat().st_size > 0
    rel = "shots/s01/qa-contact-sheet.png"
    assert info["contact_sheet"] == rel
    assert info["frames"] == [rel]
    meta = json.loads((shot_dir / "shot.json").read_text(encoding="utf-8"))
    assert meta["qa"]["frames"] == [rel]
    assert meta["qa"]["contact_sheet"] == rel

    cmd = _fake_ffmpeg_run.calls[0]
    assert cmd[0] == "ffmpeg"
    assert str(clip) in cmd
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=" in vf
    assert "tile=5x1" in vf
    assert "scale=320:180" in vf
    assert "-frames:v" in cmd and cmd[cmd.index("-frames:v") + 1] == "1"
    assert str(sheet) in cmd


def test_sample_contact_sheet_with_real_ffmpeg_from_synthetic_clip(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    clip = tmp_path / "synthetic.mp4"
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
            "testsrc=duration=2:size=160x90:rate=24",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    out = tmp_path / "qa-contact-sheet.png"
    sample_contact_sheet(
        clip, out, duration_seconds=2.0, frame_count=5, thumb_width=160, thumb_height=90
    )
    data = out.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (800, 90)


def test_prepare_qa_frames_missing_clip_raises_naming_shot(tmp_path):
    movie = tmp_path / "movie"
    with pytest.raises(QaError) as exc:
        prepare_qa_frames(movie, _shot(), movie / "shots" / "s01" / "clip.mp4", run=_fake_ffmpeg_run)
    assert exc.value.shot == "s01"
    assert "clip" in str(exc.value).lower()


def test_prepare_qa_frames_ffmpeg_failure_raises_naming_shot(tmp_path):
    movie = tmp_path / "movie"
    clip = movie / "shots" / "s01" / "clip.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"fake-clip")

    def failing(cmd):
        return 1, "", "Invalid data found when processing input"

    with pytest.raises(QaError) as exc:
        prepare_qa_frames(movie, _shot(), clip, run=failing)
    assert exc.value.shot == "s01"
    assert "invalid data" in str(exc.value).lower()
