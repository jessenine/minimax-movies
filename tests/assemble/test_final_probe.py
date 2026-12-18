"""ffprobe final-cut gate and real ffmpeg assembly integration (e06s01 t04)."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from minimax_movies.assemble.cut import assemble_movie, probe_final
from minimax_movies.brief import load_brief, write_brief
from minimax_movies.errors import AssembleError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from tests.assemble.conftest import REPO, EXAMPLE, FakeFfmpeg, make_movie, passthrough_probe


def _ffprobe_json(
    format_name="mov,mp4,m4a,3gp,3g2,mj2",
    duration="30.0",
    video=True,
    audio=True,
    width=1280,
    height=720,
):
    streams = []
    if video:
        streams.append(
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": width,
                "height": height,
                "avg_frame_rate": "24/1",
            }
        )
    if audio:
        streams.append({"codec_type": "audio", "codec_name": "aac"})
    return json.dumps(
        {"streams": streams, "format": {"format_name": format_name, "duration": duration}}
    )


def _runner(payload: str, returncode: int = 0, stderr: str = ""):
    calls = []

    def run(cmd):
        calls.append(list(cmd))
        return returncode, payload, stderr

    run.calls = calls
    return run


def test_probe_final_ok():
    runner = _runner(_ffprobe_json())
    stats = probe_final("final/tiny-robot-mars.mp4", 30.0, True, run=runner)
    assert stats["has_video"] is True
    assert stats["has_audio"] is True
    assert stats["duration"] == pytest.approx(30.0)
    assert stats["width"] == 1280 and stats["height"] == 720
    cmd = runner.calls[0]
    assert cmd[0] == "ffprobe"
    assert "-print_format" in cmd and "json" in cmd
    assert "-show_streams" in cmd and "-show_format" in cmd


def test_probe_final_wrong_container_names_expected_and_actual():
    with pytest.raises(AssembleError) as exc:
        probe_final("cut.mp4", 30.0, True, run=_runner(_ffprobe_json(format_name="matroska,webm")))
    err = exc.value
    assert err.expected == "mp4"
    assert "matroska" in str(err.actual)
    message = str(err)
    assert "expected" in message.lower() and "mp4" in message
    assert "matroska,webm" in message


def test_probe_final_missing_video_stream_fails():
    with pytest.raises(AssembleError) as exc:
        probe_final("cut.mp4", 30.0, True, run=_runner(_ffprobe_json(video=False, audio=True)))
    err = exc.value
    assert err.expected == "video stream"
    assert err.actual == "none"
    assert "video" in str(err).lower()


def test_probe_final_missing_audio_when_required_fails():
    with pytest.raises(AssembleError) as exc:
        probe_final("cut.mp4", 30.0, True, run=_runner(_ffprobe_json(audio=False)))
    err = exc.value
    assert err.expected == "audio stream"
    assert err.actual == "none"
    assert "audio" in str(err).lower()

    stats = probe_final("cut.mp4", 30.0, False, run=_runner(_ffprobe_json(audio=False)))
    assert stats["has_audio"] is False


def test_probe_final_duration_mismatch_fails_naming_expected_and_actual():
    with pytest.raises(AssembleError) as exc:
        probe_final("cut.mp4", 33.0, True, run=_runner(_ffprobe_json(duration="30.0")))
    err = exc.value
    assert err.expected == pytest.approx(33.0)
    assert err.actual == pytest.approx(30.0)
    message = str(err)
    assert "33.0" in message and "30.0" in message
    assert "expected" in message.lower()


def test_probe_final_duration_within_half_second_is_accepted():
    stats = probe_final("cut.mp4", 33.0, True, run=_runner(_ffprobe_json(duration="33.4")))
    assert stats["duration"] == pytest.approx(33.4)
    with pytest.raises(AssembleError):
        probe_final("cut.mp4", 33.0, True, run=_runner(_ffprobe_json(duration="32.4")))


def test_probe_final_ffprobe_failure_raises():
    with pytest.raises(AssembleError) as exc:
        probe_final("cut.mp4", 30.0, True, run=_runner("", returncode=1, stderr="Invalid data"))
    message = str(exc.value)
    assert "ffprobe" in message.lower()
    assert "Invalid data" in message


def test_assemble_fails_when_probe_gate_fails_and_no_manifest_written(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path)
    ff = FakeFfmpeg()

    def failing_probe(path, expected_duration, audio_required):
        raise AssembleError(
            f"final cut duration expected {expected_duration:.2f}s, got 10.00s",
            expected=expected_duration,
            actual=10.0,
        )

    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=ff, probe_fn=failing_probe)
    assert exc.value.expected == pytest.approx(30.0)
    assert exc.value.actual == pytest.approx(10.0)
    assert not (movie / "final" / "manifest.json").exists()
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()


def test_cli_assemble_reports_output(tmp_path, capsys, monkeypatch):
    from minimax_movies.cli import main

    def fake_assemble(movie_dir, allow_partial=False, no_music=False, native_audio=False, config=None):
        return {
            "shots": [{"shot": "s01"}],
            "cards": [],
            "probe": {"duration": 8.0},
            "output": {"file": "final/tiny-robot-mars.mp4", "sha256": "abc123def4567890"},
        }

    monkeypatch.setattr("minimax_movies.assemble.cut.assemble_movie", fake_assemble)
    code = main(["assemble", str(tmp_path), "--allow-partial", "--no-music"])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert "wrote" in out.lower()
    assert "tiny-robot-mars.mp4" in out


def test_real_ffmpeg_assembly_with_music_and_gate(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("ffmpeg/ffprobe not installed")
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    brief["format"]["resolution"] = "320x180"
    brief["format"]["target_runtime_seconds"] = 2
    brief["render"]["max_shot_seconds"] = 1
    brief["deliverable"]["max_shots"] = 2
    brief["deliverable"]["title_cards"] = False
    brief["deliverable"]["credits"] = False
    brief["deliverable"]["subtitles"] = False
    brief["sound"]["music"]["enabled"] = True
    brief["words"]["dialogue"] = []
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank(), check=False)
    plan["format"]["resolution"] = "320x180"
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    assert [s["duration_seconds"] for s in plan["shots"]] == [1, 1]

    for shot in plan["shots"]:
        shot_dir = movie / "shots" / shot["id"]
        shot_dir.mkdir(parents=True)
        clip = shot_dir / "clip.mp4"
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
                "color=c=0x335577:s=320x180:d=1:r=24",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(clip),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        meta = {"shot": shot["id"], "status": "done", "seed": shot["seed"]}
        (shot_dir / "shot.json").write_text(json.dumps(meta), encoding="utf-8")

    (movie / "audio").mkdir()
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
            "sine=frequency=440:duration=2",
            "-c:a",
            "pcm_s16le",
            str(movie / "audio" / "music.wav"),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )

    manifest = assemble_movie(movie)
    final = movie / "final" / "tiny-robot-mars.mp4"
    assert final.is_file() and final.stat().st_size > 0
    assert manifest["expected_duration_seconds"] == pytest.approx(2.0)
    assert manifest["audio_required"] is True
    stats = manifest["probe"]
    assert stats["has_video"] is True and stats["has_audio"] is True
    assert stats["duration"] == pytest.approx(2.0, abs=0.5)
    assert stats["width"] == 320 and stats["height"] == 180
    assert manifest["output"]["sha256"] == hashlib.sha256(final.read_bytes()).hexdigest()
    assert (movie / "final" / "manifest.json").is_file()
