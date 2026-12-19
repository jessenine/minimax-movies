"""Deterministic post-production camera/compositing and vintage TV finishing presets (e24)."""

from __future__ import annotations

import copy
import re
from typing import Any

from minimax_movies.errors import FinishingError

DEFAULT_FINISHING: dict[str, Any] = {
    "detail_resolution": None,
    "chroma_softness": 0.35,
    "saturation": 0.87,
    "contrast": 0.94,
    "black_level": 0.02,
    "horizontal_chroma_offset": 1,
    "luminance_noise": 0.015,
    "temporal_instability": 0.0,
    "vignette": 0.25,
    "camera_push": {
        "enabled": False,
        "start_scale": 1.0,
        "end_scale": 1.25,
        "duration_seconds": None,
    },
    "freeze": {"at_seconds": None, "hold_seconds": None},
}
TOP_KEYS = set(DEFAULT_FINISHING) | {"preset"}
PUSH_KEYS = set(DEFAULT_FINISHING["camera_push"])
FREEZE_KEYS = set(DEFAULT_FINISHING["freeze"])


def _number(value: Any, where: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FinishingError(f"finishing {where} must be a number")
    value = float(value)
    if not (low <= value <= high):
        raise FinishingError(f"finishing {where} must be between {low} and {high}")
    return value


def parse_resolution(value: Any, where: str = "detail_resolution") -> tuple[int, int]:
    match = re.match(r"^\s*(\d+)\s*x\s*(\d+)\s*$", str(value or ""))
    if not match:
        raise FinishingError(f"finishing {where} must look like WIDTHxHEIGHT")
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise FinishingError(f"finishing {where} dimensions must be positive")
    return width, height


def validate_finishing_config(value: Any) -> dict[str, Any]:
    """Validate and normalize a render.finishing mapping."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise FinishingError("finishing must be a mapping")
    bad = sorted(set(value) - TOP_KEYS)
    if bad:
        raise FinishingError(f"finishing has unknown key(s): {', '.join(str(k) for k in bad)}")
    out: dict[str, Any] = copy.deepcopy(DEFAULT_FINISHING)
    if "preset" in value:
        preset = value.get("preset")
        if not isinstance(preset, str) or not preset.strip():
            raise FinishingError("finishing.preset must be a non-empty string")
        out["preset"] = preset.strip()
    if "detail_resolution" in value and value.get("detail_resolution") is not None:
        w, h = parse_resolution(value.get("detail_resolution"))
        out["detail_resolution"] = f"{w}x{h}"
    for key, low, high in (
        ("chroma_softness", 0.0, 2.0),
        ("saturation", 0.5, 1.25),
        ("contrast", 0.75, 1.15),
        ("black_level", -0.1, 0.2),
        ("luminance_noise", 0.0, 0.1),
        ("temporal_instability", 0.0, 1.0),
        ("vignette", 0.0, 1.0),
    ):
        if key in value:
            out[key] = _number(value[key], key, low, high)
    if "horizontal_chroma_offset" in value:
        raw = value["horizontal_chroma_offset"]
        if isinstance(raw, bool) or not isinstance(raw, int) or not (0 <= raw <= 4):
            raise FinishingError(
                "finishing horizontal_chroma_offset must be an integer between 0 and 4"
            )
        out["horizontal_chroma_offset"] = raw
    if "camera_push" in value:
        raw = value["camera_push"]
        if not isinstance(raw, dict):
            raise FinishingError("finishing.camera_push must be a mapping")
        bad = sorted(set(raw) - PUSH_KEYS)
        if bad:
            raise FinishingError(
                f"finishing.camera_push has unknown key(s): {', '.join(str(k) for k in bad)}"
            )
        push = copy.deepcopy(out["camera_push"])
        if "enabled" in raw:
            if not isinstance(raw["enabled"], bool):
                raise FinishingError("finishing.camera_push.enabled must be true or false")
            push["enabled"] = raw["enabled"]
        if "start_scale" in raw:
            push["start_scale"] = _number(raw["start_scale"], "camera_push.start_scale", 1.0, 2.0)
        if "end_scale" in raw:
            push["end_scale"] = _number(raw["end_scale"], "camera_push.end_scale", 1.0, 2.0)
        if push["end_scale"] < push["start_scale"]:
            raise FinishingError("finishing.camera_push.end_scale must be >= start_scale")
        if "duration_seconds" in raw and raw["duration_seconds"] is not None:
            push["duration_seconds"] = _number(
                raw["duration_seconds"], "camera_push.duration_seconds", 0.1, 3600.0
            )
        out["camera_push"] = push
    if "freeze" in value:
        raw = value["freeze"]
        if not isinstance(raw, dict):
            raise FinishingError("finishing.freeze must be a mapping")
        bad = sorted(set(raw) - FREEZE_KEYS)
        if bad:
            raise FinishingError(
                f"finishing.freeze has unknown key(s): {', '.join(str(k) for k in bad)}"
            )
        freeze = copy.deepcopy(out["freeze"])
        if "at_seconds" in raw and raw["at_seconds"] is not None:
            freeze["at_seconds"] = _number(raw["at_seconds"], "freeze.at_seconds", 0.0, 3600.0)
        if "hold_seconds" in raw and raw["hold_seconds"] is not None:
            freeze["hold_seconds"] = _number(
                raw["hold_seconds"], "freeze.hold_seconds", 0.0, 3600.0
            )
        out["freeze"] = freeze
    out.pop("preset", None) if "preset" not in value else None
    return out


def finishing_filter(config: dict[str, Any], width: int, height: int, duration_seconds: float) -> str:
    """Return a deterministic ffmpeg video filter chain for the finishing preset."""
    cfg = validate_finishing_config(config) if config else {}
    if not cfg:
        return ""
    filters: list[str] = []
    detail = cfg.get("detail_resolution")
    if detail:
        dw, dh = parse_resolution(detail)
        filters.append(f"scale={dw}:{dh}:flags=bicubic")
        filters.append(f"scale={width}:{height}:flags=bicubic")
    filters.append(
        f"eq=saturation={cfg['saturation']:.3f}:contrast={cfg['contrast']:.3f}:"
        f"brightness={cfg['black_level']:.3f}"
    )
    chroma_offset = int(cfg.get("horizontal_chroma_offset") or 0)
    if chroma_offset:
        filters.append(f"rgbashift=rh={chroma_offset}:bh=-{chroma_offset}")
    softness = float(cfg.get("chroma_softness") or 0.0)
    if softness > 0:
        filters.append(f"gblur=sigma={softness:.3f}")
    noise = float(cfg.get("luminance_noise") or 0.0)
    temporal = float(cfg.get("temporal_instability") or 0.0)
    if noise > 0 or temporal > 0:
        strength = max(1, round((noise + temporal * 0.01) * 100))
        filters.append(f"noise=alls={strength}:allf=t+u")
    vignette = float(cfg.get("vignette") or 0.0)
    if vignette > 0:
        filters.append(f"vignette=angle={vignette:.3f}")
    push = cfg.get("camera_push") or {}
    if push.get("enabled"):
        start = float(push.get("start_scale") or 1.0)
        end = float(push.get("end_scale") or start)
        span = float(push.get("duration_seconds") or duration_seconds or 1.0)
        span = max(span, 0.1)
        if end > start:
            zoom_expr = f"{start:.4f}+({end - start:.4f})*min(t/{span:.3f},1)"
            filters.append(
                f"crop=w='iw/({zoom_expr})':h='ih/({zoom_expr})':"
                f"x='(iw-ow)/2':y='(ih-oh)/2'"
            )
            filters.append(f"scale={width}:{height}:flags=bicubic")
    freeze = cfg.get("freeze") or {}
    at = freeze.get("at_seconds")
    if at is not None and float(at) < float(duration_seconds):
        hold = freeze.get("hold_seconds")
        if hold is None:
            hold = float(duration_seconds) - float(at)
        filters.append(f"trim=start=0:end={float(at):.3f},setpts=PTS-STARTPTS")
        filters.append(f"tpad=stop_mode=clone:stop_duration={float(hold):.3f}")
    return ",".join(filters)
