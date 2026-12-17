"""Shot QA frames and the vision judge backend chain (ADR-0007).

Frames: five frames sampled with ffmpeg and tiled into shots/<shot-id>/qa-contact-sheet.png.
Judge: fixed versioned prompt sent to config/workers.yaml vision_qa.backends in order
(local DeepSeek 1214 -> local Qwen4 -> jix-omen Ollama). Each request carries at most 4 images;
reasoning lanes get max_tokens >= 1500 and only the ``content`` field is parsed. Replies must be
strict JSON {"verdict": "pass"|"fail", "reason": "..."}; parse failures and backend errors move to
the next backend and are recorded. Every backend failing raises QaUnavailable.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Callable

from minimax_movies import vision as base_vision
from minimax_movies.errors import QaError, QaUnavailable

JUDGE_PROMPT_VERSION = "qa-v1"
DEFAULT_FRAME_COUNT = 5
DEFAULT_THUMB_WIDTH = 320
DEFAULT_THUMB_HEIGHT = 180


def sample_contact_sheet(
    clip_path: str | Path,
    out_path: str | Path,
    *,
    duration_seconds: float,
    frame_count: int = DEFAULT_FRAME_COUNT,
    thumb_width: int = DEFAULT_THUMB_WIDTH,
    thumb_height: int = DEFAULT_THUMB_HEIGHT,
    ffmpeg_bin: str = "ffmpeg",
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    timeout: float = 120.0,
) -> Path:
    """Sample ``frame_count`` frames across the clip and tile them into one PNG."""
    clip = Path(clip_path)
    out = Path(out_path)
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise QaError(f"clip missing or empty: {clip}")
    duration = float(duration_seconds)
    if duration <= 0:
        raise QaError(f"clip duration must be positive (got {duration})")
    if frame_count < 1:
        raise QaError("frame_count must be at least 1")
    out.parent.mkdir(parents=True, exist_ok=True)
    rate = frame_count / duration
    filter_complex = (
        f"fps={rate:.6f},"
        f"scale={thumb_width}:{thumb_height}:force_original_aspect_ratio=decrease,"
        f"pad={thumb_width}:{thumb_height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"tile={frame_count}x1"
    )
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(clip),
        "-vf",
        filter_complex,
        "-frames:v",
        "1",
        str(out),
    ]
    if run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise QaError(f"ffmpeg sampling failed to run: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(cmd)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise QaError(f"ffmpeg sampling failed: {detail}")
    if not out.is_file() or out.stat().st_size <= 0:
        raise QaError(f"ffmpeg sampling produced no contact sheet: {out}")
    return out


def prepare_qa_frames(
    movie_dir: str | Path,
    shot: dict,
    clip_path: str | Path,
    *,
    frame_count: int = DEFAULT_FRAME_COUNT,
    thumb_width: int = DEFAULT_THUMB_WIDTH,
    thumb_height: int = DEFAULT_THUMB_HEIGHT,
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
) -> dict[str, Any]:
    """Create shots/<shot-id>/qa-contact-sheet.png and record it in shot.json qa.frames."""
    movie = Path(movie_dir)
    shot_id = str(shot.get("id") or "?")
    clip = Path(clip_path)
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise QaError(f"shot {shot_id}: clip missing or empty: {clip}", shot=shot_id)
    rel = f"shots/{shot_id}/qa-contact-sheet.png"
    out = movie / rel
    try:
        sample_contact_sheet(
            clip,
            out,
            duration_seconds=float(shot.get("duration_seconds") or 0),
            frame_count=frame_count,
            thumb_width=thumb_width,
            thumb_height=thumb_height,
            run=run,
        )
    except QaError as exc:
        if exc.shot is None:
            raise QaError(f"shot {shot_id}: {exc}", shot=shot_id) from exc
        raise
    meta_path = movie / "shots" / shot_id / "shot.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                meta = loaded
        except ValueError:
            meta = {}
    qa = meta.setdefault("qa", {})
    if not isinstance(qa, dict):
        qa = {}
        meta["qa"] = qa
    qa["frames"] = [rel]
    qa["contact_sheet"] = rel
    qa["frame_count"] = frame_count
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = meta_path.with_name(meta_path.name + ".tmp")
    tmp.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    tmp.replace(meta_path)
    return {"contact_sheet": rel, "frames": [rel], "frame_count": frame_count}


def build_judge_prompt(shot: dict, *, prompt_version: str = JUDGE_PROMPT_VERSION) -> str:
    """Fixed, versioned judge prompt carrying the shot intent (prompt + expected action)."""
    shot_id = shot.get("id") or "?"
    prompt = str(shot.get("prompt") or "").strip()
    action = str(shot.get("action") or "").strip()
    return (
        f"Shot QA judge ({prompt_version}) for shot {shot_id}.\n"
        "You are shown a contact sheet of five frames sampled from the rendered clip.\n"
        "Judge whether the clip visually matches the shot intent below.\n\n"
        f"SHOT PROMPT:\n{prompt}\n\n"
        f"EXPECTED ACTION:\n{action}\n\n"
        "Reply with STRICT JSON only, with no prose and no code fences:\n"
        '{"verdict": "pass" | "fail", "reason": "..."}\n'
        "Use \"pass\" only when the clip follows the shot intent, and \"fail\" with a short reason "
        "when it does not."
    )


def parse_verdict(content: str) -> dict[str, str]:
    """Parse strict JSON verdict from the reply content; raise ValueError on anything else."""
    if not isinstance(content, str):
        raise ValueError("verdict content must be a string")
    text = content.strip()
    if not text:
        raise ValueError("empty verdict content")
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"verdict is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("verdict JSON must be an object")
    verdict = data.get("verdict")
    if verdict not in ("pass", "fail"):
        raise ValueError(f"verdict must be 'pass' or 'fail' (got {verdict!r})")
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("verdict reason must be a non-empty string")
    return {"verdict": verdict, "reason": reason.strip()}


def judge(
    images: list[Path | str],
    prompt: str,
    *,
    backends: list[dict] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
) -> dict[str, Any]:
    """Try each backend in order; return the first strict-JSON verdict.

    Raises QaUnavailable with the attempted backend names and per-backend errors if every
    backend errors or returns an unparseable verdict.
    """
    if backends is None:
        backends = base_vision.load_vision_backends()
    else:
        backends = base_vision.validate_vision_backends(list(backends))
    post = transport or base_vision._http_post
    paths = [Path(p) for p in images]
    attempted: list[str] = []
    errors: list[dict[str, str]] = []
    for backend in backends:
        name = str(backend.get("name") or backend.get("model") or "backend")
        attempted.append(name)
        try:
            url, payload = base_vision._build_request(backend, paths, prompt)
            timeout = float(backend.get("timeout_seconds", 180))
            response = post(url, payload, timeout)
            content = base_vision._extract_content(backend, response)
            parsed = parse_verdict(content)
            return {
                "verdict": parsed["verdict"],
                "reason": parsed["reason"],
                "backend": name,
                "raw": content,
                "errors": errors,
                "attempted_backends": attempted,
            }
        except Exception as exc:  # backend error or unparseable reply: try the next backend
            errors.append({"backend": name, "error": str(exc)})
            continue
    raise QaUnavailable(
        attempted,
        f"all vision backends failed or returned invalid verdicts: {errors}",
        errors=errors,
    )


def judge_shot(
    shot: dict,
    contact_sheet: str | Path,
    *,
    backends: list[dict] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
    prompt_version: str = JUDGE_PROMPT_VERSION,
) -> dict[str, Any]:
    """Judge one shot's contact sheet and return a versioned verdict record."""
    prompt = build_judge_prompt(shot, prompt_version=prompt_version)
    result = judge([contact_sheet], prompt, backends=backends, transport=transport)
    return {
        "verdict": result["verdict"],
        "reason": result["reason"],
        "backend": result["backend"],
        "prompt_version": prompt_version,
        "errors": result["errors"],
        "attempted_backends": result["attempted_backends"],
    }
