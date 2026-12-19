"""Emotional progression target curve validation and helpers (e23)."""

from __future__ import annotations

import copy
from typing import Any

from minimax_movies.errors import ContractError


def validate_emotion_curve(value: Any, shot_id: str = "movie") -> list[dict[str, float]]:
    """Validate a target emotional curve: sorted time points with 0..1 cheerfulness/unease."""
    if not isinstance(value, list) or len(value) < 2:
        raise ContractError(
            f"{shot_id}: emotional_curve must be a list of at least two time points",
            shot_id,
        )
    points: list[dict[str, float]] = []
    last_seconds = None
    for index, item in enumerate(value):
        where = f"emotional_curve[{index}]"
        if not isinstance(item, dict):
            raise ContractError(f"{shot_id}: {where} must be a mapping", shot_id)
        allowed = {"seconds", "cheerfulness", "unease"}
        bad = sorted(set(item) - allowed)
        if bad:
            raise ContractError(
                f"{shot_id}: {where} has unknown key(s): {', '.join(str(k) for k in bad)}",
                shot_id,
            )
        for key in ("seconds", "cheerfulness", "unease"):
            if key not in item:
                raise ContractError(f"{shot_id}: {where}.{key} is required", shot_id)
            raw = item[key]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ContractError(f"{shot_id}: {where}.{key} must be a number", shot_id)
        seconds = float(item["seconds"])
        cheerfulness = float(item["cheerfulness"])
        unease = float(item["unease"])
        if seconds < 0:
            raise ContractError(f"{shot_id}: {where}.seconds must be >= 0", shot_id)
        if last_seconds is not None and seconds <= last_seconds:
            raise ContractError(
                f"{shot_id}: {where}.seconds must be strictly increasing", shot_id
            )
        for key, val in (("cheerfulness", cheerfulness), ("unease", unease)):
            if not (0.0 <= val <= 1.0):
                raise ContractError(
                    f"{shot_id}: {where}.{key} must be between 0 and 1", shot_id
                )
        points.append(
            {"seconds": seconds, "cheerfulness": cheerfulness, "unease": unease}
        )
        last_seconds = seconds
    return copy.deepcopy(points)


def interpolate_emotion(points: list[dict[str, float]], seconds: float) -> dict[str, float]:
    """Linearly interpolate cheerfulness and unease at ``seconds``."""
    if not points:
        return {"cheerfulness": 0.0, "unease": 0.0}
    if seconds <= points[0]["seconds"]:
        return {
            "cheerfulness": points[0]["cheerfulness"],
            "unease": points[0]["unease"],
        }
    if seconds >= points[-1]["seconds"]:
        last = points[-1]
        return {"cheerfulness": last["cheerfulness"], "unease": last["unease"]}
    for left, right in zip(points, points[1:]):
        if left["seconds"] <= seconds <= right["seconds"]:
            span = right["seconds"] - left["seconds"]
            ratio = 0.0 if span <= 0 else (seconds - left["seconds"]) / span
            return {
                "cheerfulness": left["cheerfulness"]
                + (right["cheerfulness"] - left["cheerfulness"]) * ratio,
                "unease": left["unease"] + (right["unease"] - left["unease"]) * ratio,
            }
    return {"cheerfulness": 0.0, "unease": 0.0}


def emotion_windows(
    points: list[dict[str, float]], duration_seconds: float
) -> list[dict[str, float]]:
    """Build successive measurement windows (start, end, sample_time) from the curve."""
    if not points or duration_seconds <= 0:
        return []
    windows: list[dict[str, float]] = []
    for index, point in enumerate(points):
        start = float(point["seconds"])
        end = (
            float(points[index + 1]["seconds"])
            if index + 1 < len(points)
            else float(duration_seconds)
        )
        end = min(end, float(duration_seconds))
        if end <= start:
            continue
        windows.append(
            {
                "seconds": start,
                "end_seconds": end,
                "sample_time": round((start + end) / 2.0, 3),
            }
        )
    return windows
