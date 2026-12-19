"""Frame sampling helpers shared by QA stages (ffmpeg subprocess, stdlib-only orchestration)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from minimax_movies.errors import QaError
from minimax_movies.storyboard.stills import make_contact_sheet


def _default_run(argv: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def extract_frame(
    clip_path: str | Path,
    seconds: float,
    out_path: str | Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    run: Callable[[list[str], float], subprocess.CompletedProcess] | None = None,
) -> Path:
    clip = Path(clip_path)
    out = Path(out_path)
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise QaError(f"clip missing or empty: {clip}")
    out.parent.mkdir(parents=True, exist_ok=True)
    argv = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, float(seconds)):.3f}",
        "-i",
        str(clip),
        "-frames:v",
        "1",
        str(out),
    ]
    runner = run or _default_run
    try:
        result = runner(argv, 120.0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise QaError(f"frame extraction failed: {exc}") from exc
    if int(getattr(result, "returncode", 1)) != 0:
        detail = getattr(result, "stderr", "") or getattr(result, "stdout", "") or "no output"
        raise QaError(f"frame extraction at {seconds}s failed: {str(detail).strip()}")
    if not out.is_file() or out.stat().st_size <= 0:
        raise QaError(f"frame extraction produced no image at {seconds}s: {out}")
    return out


def build_labeled_contact_sheet(
    entries: list[tuple[str, Path]],
    out_path: str | Path,
    *,
    thumb_width: int = 480,
    thumb_height: int = 270,
) -> Path:
    if not entries:
        raise QaError("cannot build a contact sheet with no images")
    try:
        return make_contact_sheet(
            entries, out_path, thumb_width=thumb_width, thumb_height=thumb_height
        )
    except Exception as exc:
        raise QaError(f"contact sheet build failed: {exc}") from exc


def sample_labeled_frames(
    clip_path: str | Path,
    times: list[float],
    work_dir: Path,
    *,
    prefix: str = "frame",
    ffmpeg_bin: str = "ffmpeg",
    run: Callable[[list[str], float], subprocess.CompletedProcess] | None = None,
    extract_fn: Callable[..., Path] | None = None,
) -> tuple[list[tuple[str, Path]], Path]:
    """Extract frames at ``times`` and tile them with timestamp labels."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    extractor = extract_fn or extract_frame
    entries: list[tuple[str, Path]] = []
    for index, seconds in enumerate(times):
        frame_path = work_dir / f"{prefix}-{index:02d}.png"
        frame = extractor(
            clip_path, float(seconds), frame_path, ffmpeg_bin=ffmpeg_bin, run=run
        )
        entries.append((f"{float(seconds):.1f}s", frame))
    sheet = work_dir / f"{prefix}-sheet.png"
    build_labeled_contact_sheet(entries, sheet)
    return entries, sheet
