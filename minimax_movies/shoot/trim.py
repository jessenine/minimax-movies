"""MiniMax H3 frame grid and trimming rendered clips back to the planned duration.

MiniMax H3 takes ``length`` on a 17k+5 frame grid (5, 22, 39, ..., 124, 141, 158, 175, 192, ...)
and snaps an off-grid request up to the next grid value. At 24 fps a 7 s plan shot is 168 frames,
which H3 renders as 175 frames (7.29 s); the shoot runner trims the clip back to the planned frame
count so the clip probe gate and the final cut keep the planned duration exactly.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from minimax_movies.errors import ShootError

H3_MIN_FRAMES = 5
H3_FRAME_GRID_STEP = 17


def h3_grid_length(frames: int) -> int:
    """Smallest MiniMax H3 grid length (17k + 5) at or above ``frames``."""
    frames = int(frames)
    if frames < 1:
        raise ValueError(f"frame count must be positive (got {frames})")
    if frames <= H3_MIN_FRAMES:
        return H3_MIN_FRAMES
    steps = -(-(frames - H3_MIN_FRAMES) // H3_FRAME_GRID_STEP)  # ceil division
    return H3_FRAME_GRID_STEP * steps + H3_MIN_FRAMES


def trim_clip_to_frames(
    clip_path: str | Path,
    frames: int,
    fps: int,
    *,
    ffmpeg_bin: str = "ffmpeg",
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    timeout: float = 300.0,
) -> Path:
    """Cut an H3 clip down to ``frames`` at ``fps`` (video re-encoded, audio trimmed to match)."""
    clip = Path(clip_path)
    frames = int(frames)
    fps = int(fps)
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise ShootError(f"trim: clip missing or empty: {clip}")
    if frames < 1:
        raise ShootError(f"trim: frame count must be positive (got {frames})")
    if fps < 1:
        raise ShootError(f"trim: fps must be positive (got {fps})")
    tmp = clip.with_name(clip.name + ".trim.mp4")
    duration = f"{frames / fps:.6f}"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(clip),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-vf",
        f"fps={fps}",
        "-frames:v",
        str(frames),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-t",
        duration,
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    if run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ShootError(f"trim: ffmpeg failed to run: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(cmd)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        if tmp.exists():
            tmp.unlink()
        raise ShootError(f"trim: ffmpeg failed: {detail}")
    if not tmp.is_file() or tmp.stat().st_size <= 0:
        raise ShootError(f"trim: ffmpeg produced no clip for {clip}")
    tmp.replace(clip)
    return clip
