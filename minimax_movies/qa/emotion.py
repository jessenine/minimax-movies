"""Independent emotional-progression QA (emotion-qa-v1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from minimax_movies.emotion import (
    emotion_windows,
    interpolate_emotion,
    validate_emotion_curve,
)
from minimax_movies.errors import ContractError, QaError, QaUnavailable
from minimax_movies.qa.frames import sample_labeled_frames
from minimax_movies.qa.util import ask_json

EMOTION_QA_VERSION = "emotion-qa-v1"


def build_emotion_qa_prompt(
    shot: dict[str, Any],
    windows: list[dict[str, float]],
    *,
    prompt_version: str = EMOTION_QA_VERSION,
) -> str:
    shot_id = str(shot.get("id") or "?")
    window_specs = "\n".join(
        f"- window {w['seconds']:g}-{w['end_seconds']:g}s (sample frame at {w['sample_time']:g}s)"
        for w in windows
    )
    return (
        f"Independent emotional progression QA ({prompt_version}) for shot {shot_id}.\n"
        "The attached contact sheet shows each successive window's sample frame with a timestamp "
        "label. WITHOUT assuming an intended story or target curve, describe the observed "
        "emotional tone of each window and score it.\n"
        "Windows to report:\n"
        f"{window_specs}\n"
        "Reply with STRICT JSON only, no prose and no code fences:\n"
        '{"windows":[{"seconds":0,"end_seconds":2,"description":"observed tone",'
        '"cheerfulness":0.0,"unease":0.0}],"reason":"..."}\n'
        "cheerfulness and unease are numbers from 0 to 1. Include every window exactly once with "
        "its exact seconds/end_seconds boundaries."
    )


def parse_emotion_result(
    content: str, shot_id: str, windows: list[dict[str, float]]
) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("emotion QA content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"emotion QA is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("emotion QA JSON must be an object")
    items = data.get("windows")
    if not isinstance(items, list):
        raise ValueError("emotion QA windows must be a list")
    if len(items) != len(windows):
        raise ValueError(f"emotion QA expected {len(windows)} windows, got {len(items)}")
    parsed_windows: list[dict[str, Any]] = []
    for index, (item, expected) in enumerate(zip(items, windows)):
        if not isinstance(item, dict):
            raise ValueError(f"emotion QA windows[{index}] must be an object")
        secs = item.get("seconds")
        end = item.get("end_seconds")
        if isinstance(secs, bool) or not isinstance(secs, (int, float)):
            raise ValueError(f"emotion QA windows[{index}].seconds must be a number")
        if isinstance(end, bool) or not isinstance(end, (int, float)):
            raise ValueError(f"emotion QA windows[{index}].end_seconds must be a number")
        if abs(float(secs) - expected["seconds"]) > 1e-3 or abs(float(end) - expected["end_seconds"]) > 1e-3:
            raise ValueError(f"emotion QA windows[{index}] boundaries do not match")
        for key in ("description", "cheerfulness", "unease"):
            if key not in item:
                raise ValueError(f"emotion QA windows[{index}] missing {key}")
        description = item["description"]
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"emotion QA windows[{index}].description must be non-empty")
        scores = {}
        for key in ("cheerfulness", "unease"):
            raw = item[key]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"emotion QA windows[{index}].{key} must be a number")
            if not (0.0 <= float(raw) <= 1.0):
                raise ValueError(f"emotion QA windows[{index}].{key} must be 0..1")
            scores[key] = float(raw)
        parsed_windows.append(
            {
                "seconds": float(secs),
                "end_seconds": float(end),
                "description": description.strip(),
                "cheerfulness": scores["cheerfulness"],
                "unease": scores["unease"],
            }
        )
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("emotion QA reason must be non-empty")
    return {"shot_id": shot_id, "windows": parsed_windows, "reason": reason.strip()}


def compare_to_targets(
    observed: dict[str, Any],
    target_points: list[dict[str, float]],
    *,
    tolerance: float = 0.25,
) -> dict[str, Any]:
    comparisons: list[dict[str, Any]] = []
    failures: list[str] = []
    for window in observed["windows"]:
        sample = float(window["seconds"]) + (
            float(window["end_seconds"]) - float(window["seconds"])
        ) / 2.0
        target = interpolate_emotion(target_points, sample)
        delta_cheer = abs(float(window["cheerfulness"]) - target["cheerfulness"])
        delta_unease = abs(float(window["unease"]) - target["unease"])
        ok = delta_cheer <= tolerance and delta_unease <= tolerance
        comparisons.append(
            {
                "seconds": window["seconds"],
                "end_seconds": window["end_seconds"],
                "description": window["description"],
                "observed": {
                    "cheerfulness": window["cheerfulness"],
                    "unease": window["unease"],
                },
                "target": target,
                "delta": {
                    "cheerfulness": round(delta_cheer, 3),
                    "unease": round(delta_unease, 3),
                },
                "ok": ok,
            }
        )
        if not ok:
            failures.append(
                f"window {window['seconds']:g}-{window['end_seconds']:g}s off target "
                f"(cheerfulness delta {delta_cheer:.3f}, unease delta {delta_unease:.3f} > {tolerance:g})"
            )
    return {
        "status": "passed" if not failures else "failed",
        "tolerance": tolerance,
        "comparisons": comparisons,
        "failures": failures,
    }


def run_emotion_qa(
    movie_dir: str | Path,
    shot: dict[str, Any],
    clip_path: str | Path,
    plan: dict[str, Any],
    *,
    backends: list[dict[str, Any]] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
    tolerance: float = 0.25,
    ffmpeg_bin: str = "ffmpeg",
    extract_fn: Callable[..., Path] | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    movie = Path(movie_dir)
    shot_id = str(shot.get("id") or "?")
    curve = plan.get("emotional_curve")
    if curve is None:
        raise QaError("plan has no emotional_curve to verify")
    try:
        points = validate_emotion_curve(curve)
    except ContractError as exc:
        raise QaError(str(exc)) from exc
    duration = float(shot.get("duration_seconds") or 0.0)
    windows = emotion_windows(points, duration)
    if not windows:
        raise QaError("emotional_curve produced no windows for this shot")
    shot_dir = movie / "shots" / shot_id
    work_dir = shot_dir / "qa-emotion"
    sample_times = [w["sample_time"] for w in windows]
    _entries, sheet = sample_labeled_frames(
        clip_path,
        sample_times,
        work_dir,
        prefix="emotion",
        ffmpeg_bin=ffmpeg_bin,
        extract_fn=extract_fn,
    )
    prompt = build_emotion_qa_prompt(shot, windows)
    try:
        result = ask_json(
            [sheet],
            prompt,
            parser=lambda content: parse_emotion_result(content, shot_id, windows),
            backends=backends,
            transport=transport,
        )
    except QaUnavailable as exc:
        report = {
            "schema_version": 1,
            "shot": shot_id,
            "provider": "emotion-qa-v1",
            "status": "qa_unavailable",
            "prompt_version": EMOTION_QA_VERSION,
            "reason": str(exc),
            "errors": list(getattr(exc, "errors", [])),
            "attempted_backends": list(getattr(exc, "backends", [])),
            "contact_sheet": str(sheet.relative_to(movie)).replace("\\", "/"),
        }
        if write_report:
            report_path = shot_dir / "emotion_qa.json"
            report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise
    observed = result["parsed"]
    comparison = compare_to_targets(observed, points, tolerance=tolerance)
    report = {
        "schema_version": 1,
        "shot": shot_id,
        "provider": "emotion-qa-v1",
        "prompt_version": EMOTION_QA_VERSION,
        "backend": result["backend"],
        "status": comparison["status"],
        "target_curve": points,
        "observed_windows": observed["windows"],
        "reason": observed["reason"],
        "tolerance": tolerance,
        "comparisons": comparison["comparisons"],
        "failures": comparison["failures"],
        "attempted_backends": result["attempted_backends"],
        "errors": result["errors"],
        "contact_sheet": str(sheet.relative_to(movie)).replace("\\", "/"),
    }
    if write_report:
        report_path = shot_dir / "emotion_qa.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if comparison["status"] != "passed":
        raise QaError(
            f"emotion QA failed for shot {shot_id}: {'; '.join(comparison['failures'])}"
        )
    return report
