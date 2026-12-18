"""Title and credits cards built with ffmpeg lavfi color + drawtext.

Cards carry only audience-facing text (title, credits marker); production prompt/look metadata
must never leak onto a card. Each card is a short mp4 clip at the plan resolution/fps with a
recorded duration (1.5 s) so the final probe gate accounts for it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from minimax_movies.errors import AssembleError

TITLE_CARD_DURATION = 1.5
CREDITS_CARD_DURATION = 1.5
CARD_BACKGROUND = "#14161d"


def find_font() -> str | None:
    for candidate in (
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


def _escape_font(path: str) -> str:
    return path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _escape_text(value: str) -> str:
    text = str(value)
    text = text.replace("\\", "\\\\")
    text = text.replace(":", "\\:")
    text = text.replace("'", "\\'")
    text = text.replace("%", "\\%")
    return text


def _drawtext(text: str, font: str | None, fontsize: int, y_expr: str) -> str:
    font_opt = f"fontfile='{_escape_font(font)}':" if font else ""
    return (
        f"drawtext={font_opt}text='{_escape_text(text)}':fontcolor=white:"
        f"fontsize={fontsize}:x=(w-text_w)/2:y={y_expr}"
    )


def _card_args(
    primary_text: str,
    secondary_text: str,
    width: int,
    height: int,
    fps: int,
    out_path: str | Path,
    duration: float,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    font = find_font()
    primary_size = max(24, int(height * 0.09))
    secondary_size = max(12, int(height * 0.03))
    filters = [
        _drawtext(primary_text, font, primary_size, f"(h-text_h)/2-{int(height * 0.06)}")
    ]
    if secondary_text.strip():
        filters.append(
            _drawtext(
                secondary_text, font, secondary_size, f"(h-text_h)/2+{int(height * 0.06)}"
            )
        )
    source = f"color=c={CARD_BACKGROUND}:s={width}x{height}:d={duration}:r={fps}"
    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        source,
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=48000:cl=stereo",
        "-vf",
        ",".join(filters),
        "-t",
        f"{duration}",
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
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        str(out_path),
    ]


def title_card_args(
    title: str,
    palette: str,
    style: str,
    width: int,
    height: int,
    fps: int,
    out_path: str | Path,
    *,
    duration: float = TITLE_CARD_DURATION,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    # palette/style are accepted for call compatibility but are look metadata, not card copy.
    return _card_args(
        str(title),
        "",
        width,
        height,
        fps,
        out_path,
        float(duration),
        ffmpeg_bin,
    )


def credits_card_args(
    title: str,
    palette: str,
    style: str,
    width: int,
    height: int,
    fps: int,
    out_path: str | Path,
    *,
    duration: float = CREDITS_CARD_DURATION,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    # Credits carry audience-facing text only; never leak palette/style prompt metadata.
    return _card_args(
        "CREDITS",
        str(title),
        width,
        height,
        fps,
        out_path,
        float(duration),
        ffmpeg_bin,
    )


def _run_card(args: list[str], out_path: Path, kind: str, run=None) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if run is None:
        try:
            completed = subprocess.run(args, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AssembleError(f"{kind} card ffmpeg failed to run: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(args)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise AssembleError(f"{kind} card ffmpeg failed: {detail}")
    if not out_path.is_file() or out_path.stat().st_size <= 0:
        raise AssembleError(f"{kind} card produced no file: {out_path}")
    return out_path


def build_title_card(
    title: str,
    palette: str,
    style: str,
    width: int,
    height: int,
    fps: int,
    out_path: str | Path,
    *,
    duration: float = TITLE_CARD_DURATION,
    run=None,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    args = title_card_args(
        title, palette, style, width, height, fps, out_path, duration=duration, ffmpeg_bin=ffmpeg_bin
    )
    return _run_card(args, Path(out_path), "title", run=run)


def build_credits_card(
    title: str,
    palette: str,
    style: str,
    width: int,
    height: int,
    fps: int,
    out_path: str | Path,
    *,
    duration: float = CREDITS_CARD_DURATION,
    run=None,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    args = credits_card_args(
        title, palette, style, width, height, fps, out_path, duration=duration, ffmpeg_bin=ffmpeg_bin
    )
    return _run_card(args, Path(out_path), "credits", run=run)
