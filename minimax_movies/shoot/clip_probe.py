"""ffprobe clip gate: stream, resolution, duration and fps must match the plan."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Callable

from minimax_movies.errors import ClipProbeError


def _parse_fps(raw) -> float | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text == "N/A":
        return None
    try:
        if "/" in text:
            num, den = text.split("/", 1)
            den_value = float(den)
            if den_value == 0:
                return None
            return float(num) / den_value
        return float(text)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def probe_clip(
    path: str | Path,
    shot: dict,
    *,
    ffprobe_bin: str = "ffprobe",
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    timeout: float = 60.0,
) -> dict:
    """Run ffprobe -print_format json and validate the clip against the shot plan."""
    shot_id = str(shot.get("id") or "?")
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    if run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ClipProbeError(f"shot {shot_id}: ffprobe failed to run: {exc}", shot=shot_id) from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(cmd)

    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise ClipProbeError(f"shot {shot_id}: ffprobe failed: {detail}", shot=shot_id)
    try:
        data = json.loads(stdout)
    except (TypeError, ValueError) as exc:
        raise ClipProbeError(f"shot {shot_id}: ffprobe returned invalid JSON: {exc}", shot=shot_id) from exc

    streams = data.get("streams") if isinstance(data, dict) else None
    streams = [s for s in (streams or []) if isinstance(s, dict)]
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    if not video_streams:
        raise ClipProbeError(
            f"shot {shot_id}: no video stream found (expected a video stream, got none)",
            shot=shot_id,
            expected="video stream",
            actual="none",
        )
    video = video_streams[0]

    expected_width = int(shot["width"])
    expected_height = int(shot["height"])
    actual_width = int(video.get("width") or 0)
    actual_height = int(video.get("height") or 0)
    if (actual_width, actual_height) != (expected_width, expected_height):
        expected = f"{expected_width}x{expected_height}"
        actual = f"{actual_width}x{actual_height}"
        raise ClipProbeError(
            f"shot {shot_id}: resolution expected {expected}, got {actual}",
            shot=shot_id,
            expected=expected,
            actual=actual,
        )

    expected_fps = float(shot["fps"])
    actual_fps = _parse_fps(video.get("avg_frame_rate")) or _parse_fps(
        video.get("r_frame_rate")
    ) or 0.0
    if abs(actual_fps - expected_fps) > 0.01:
        raise ClipProbeError(
            f"shot {shot_id}: fps expected {expected_fps:g}, got {actual_fps:g}",
            shot=shot_id,
            expected=expected_fps,
            actual=actual_fps,
        )

    expected_duration = float(shot["duration_seconds"])
    raw_duration = video.get("duration")
    if raw_duration in (None, "N/A", ""):
        raw_duration = (data.get("format") or {}).get("duration") if isinstance(data.get("format"), dict) else None
    try:
        actual_duration = float(raw_duration)
    except (TypeError, ValueError):
        actual_duration = 0.0
    tolerance = 1.0 / max(expected_fps, 1e-9)
    if abs(actual_duration - expected_duration) > tolerance:
        raise ClipProbeError(
            f"shot {shot_id}: duration expected {expected_duration:.2f}s, got "
            f"{actual_duration:.2f}s (one-frame tolerance {tolerance:.4f}s)",
            shot=shot_id,
            expected=expected_duration,
            actual=actual_duration,
        )

    return {
        "shot": shot_id,
        "width": actual_width,
        "height": actual_height,
        "fps": round(actual_fps, 6),
        "duration": round(actual_duration, 6),
        "video_codec": str(video.get("codec_name") or ""),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }
