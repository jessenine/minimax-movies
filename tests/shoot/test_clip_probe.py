"""ffprobe clip gate: stream, resolution, duration and fps checks (e05s01 t03)."""

from __future__ import annotations

import json

import pytest

from minimax_movies.errors import ClipProbeError
from minimax_movies.shoot.clip_probe import probe_clip


def _shot(**overrides):
    shot = {
        "id": "s01",
        "width": 1280,
        "height": 720,
        "fps": 24,
        "duration_seconds": 8,
        "seed": 1234,
    }
    shot.update(overrides)
    return shot


def _ffprobe_json(
    width=1280,
    height=720,
    fps="24/1",
    duration="8.0",
    has_audio=True,
    format_duration=None,
):
    streams = [
        {
            "codec_type": "video",
            "codec_name": "h264",
            "width": width,
            "height": height,
            "avg_frame_rate": fps,
            "r_frame_rate": fps,
            "duration": duration,
        }
    ]
    if has_audio:
        streams.append({"codec_type": "audio", "codec_name": "aac", "duration": duration})
    payload = {
        "streams": streams,
        "format": {"duration": format_duration if format_duration is not None else duration},
    }
    return json.dumps(payload)


def _runner(payload: str, returncode: int = 0, stderr: str = ""):
    calls = []

    def run(cmd):
        calls.append(cmd)
        return returncode, payload, stderr

    run.calls = calls
    return run


def test_probe_clip_ok():
    runner = _runner(_ffprobe_json())
    stats = probe_clip("clip.mp4", _shot(), run=runner)
    assert stats["shot"] == "s01"
    assert stats["width"] == 1280
    assert stats["height"] == 720
    assert stats["fps"] == pytest.approx(24.0)
    assert stats["duration"] == pytest.approx(8.0)
    assert stats["video_codec"] == "h264"
    assert stats["has_audio"] is True
    cmd = runner.calls[0]
    assert cmd[0] == "ffprobe"
    assert "-print_format" in cmd and "json" in cmd


def test_probe_clip_uses_avg_frame_rate_or_r_frame_rate():
    payload = json.dumps(
        {
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1280,
                    "height": 720,
                    "avg_frame_rate": "0/0",
                    "r_frame_rate": "24/1",
                    "duration": "8.0",
                }
            ],
            "format": {"duration": "8.0"},
        }
    )
    stats = probe_clip("clip.mp4", _shot(), run=_runner(payload))
    assert stats["fps"] == pytest.approx(24.0)


def test_probe_clip_missing_video_stream_raises_naming_shot():
    payload = json.dumps(
        {"streams": [{"codec_type": "audio", "codec_name": "aac"}], "format": {"duration": "8.0"}}
    )
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner(payload))
    err = exc.value
    assert err.shot == "s01"
    assert "s01" in str(err)
    assert "video stream" in str(err).lower()


def test_probe_clip_wrong_resolution_raises_naming_shot_expected_actual():
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner(_ffprobe_json(width=640, height=360)))
    err = exc.value
    assert err.shot == "s01"
    assert err.expected == "1280x720"
    assert err.actual == "640x360"
    message = str(err)
    assert "s01" in message
    assert "1280x720" in message
    assert "640x360" in message


def test_probe_clip_short_duration_raises():
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner(_ffprobe_json(duration="4.0")))
    err = exc.value
    assert err.shot == "s01"
    assert err.expected == pytest.approx(8.0)
    assert err.actual == pytest.approx(4.0)
    assert "8.0" in str(err) and "4.0" in str(err)


def test_probe_clip_duration_within_one_frame_is_accepted():
    frame = 1.0 / 24
    ok = _ffprobe_json(duration=f"{8.0 + frame * 0.8:.4f}")
    stats = probe_clip("clip.mp4", _shot(), run=_runner(ok))
    assert stats["duration"] == pytest.approx(8.0 + frame * 0.8, abs=1e-3)

    bad = _ffprobe_json(duration=f"{8.0 + frame * 2.0:.4f}")
    with pytest.raises(ClipProbeError):
        probe_clip("clip.mp4", _shot(), run=_runner(bad))


def test_probe_clip_wrong_fps_raises():
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner(_ffprobe_json(fps="30/1")))
    err = exc.value
    assert err.shot == "s01"
    assert err.expected == pytest.approx(24.0)
    assert err.actual == pytest.approx(30.0)
    assert "s01" in str(err)


def test_probe_clip_fps_within_tolerance_is_accepted():
    stats = probe_clip("clip.mp4", _shot(), run=_runner(_ffprobe_json(fps="24005/1000")))
    assert stats["fps"] == pytest.approx(24.005)


def test_probe_clip_ffprobe_failure_raises():
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner("", returncode=1, stderr="Invalid data found"))
    err = exc.value
    assert err.shot == "s01"
    assert "ffprobe" in str(err).lower()
    assert "Invalid data found" in str(err)


def test_probe_clip_invalid_json_raises():
    with pytest.raises(ClipProbeError) as exc:
        probe_clip("clip.mp4", _shot(), run=_runner("not json"))
    assert exc.value.shot == "s01"
    assert "json" in str(exc.value).lower()
