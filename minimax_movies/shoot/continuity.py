"""Cross-shot continuity: extract the final frame of a dependency clip for the next shot.

Used by shots whose plan entry carries ``continue_from`` (compiled with
``--continuity previous-frame``): the next shot's first frame is the last frame of the
dependency clip instead of its independent storyboard still.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from minimax_movies.errors import ShootError


def extract_last_frame(
    clip_path: str | Path,
    out_path: str | Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    timeout: float = 120.0,
) -> Path:
    """Extract the final frame of ``clip_path`` to ``out_path`` and return the output path."""
    clip = Path(clip_path)
    out = Path(out_path)
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise ShootError(f"continuity dependency clip missing or empty: {clip}")
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-sseof",
        "-1",
        "-i",
        str(clip),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        "-update",
        "1",
        str(out),
    ]
    if run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ShootError(f"ffmpeg last-frame extraction failed to run: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(cmd)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise ShootError(f"ffmpeg last-frame extraction failed: {detail}")
    if not out.is_file() or out.stat().st_size <= 0:
        raise ShootError(f"ffmpeg last-frame extraction produced no frame: {out}")
    return out
