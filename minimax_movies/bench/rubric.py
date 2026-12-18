"""Benchmark rubric judge: graded VLM scoring of shot contact sheets (bench-rubric-v1).

Same backend chain and rules as the shot QA judge (qa/vision.py): config vision_qa.backends in
order, at most 4 images per request, reasoning lanes parsed from ``content`` only, strict JSON.
The reply must be {"scores": {<dimension>: 0..4 ...}, "reason": "..."} with every dimension
present and no extras. Backend/parse errors move to the next backend and are recorded.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from minimax_movies import vision as base_vision
from minimax_movies.errors import QaUnavailable

RUBRIC_VERSION = "bench-rubric-v1"
DIMENSIONS = (
    "style_adherence",
    "action_adherence",
    "character_consistency",
    "motion_quality",
    "visual_artifacts",
)
MAX_SCORE_PER_DIMENSION = 4
MAX_TOTAL = MAX_SCORE_PER_DIMENSION * len(DIMENSIONS)


def build_rubric_prompt(shot: dict, *, prompt_version: str = RUBRIC_VERSION) -> str:
    """Fixed, versioned rubric prompt carrying the shot intent and scoring scale."""
    shot_id = shot.get("id") or "?"
    prompt = str(shot.get("prompt") or "").strip()
    action = str(shot.get("action") or "").strip()
    return (
        f"Shot rubric judge ({prompt_version}) for shot {shot_id}.\n"
        "You are shown a contact sheet of five frames sampled from the rendered clip.\n"
        "Score the clip against the shot intent on five dimensions, each an integer 0..4:\n"
        "- style_adherence: matches the look/style described in the shot prompt.\n"
        "- action_adherence: shows the expected action clearly and completely.\n"
        "- character_consistency: characters keep their described look and anchors.\n"
        "- motion_quality: motion is coherent, natural and free of unwanted jumps.\n"
        "- visual_artifacts: visual cleanliness; 4 means no artifacts, 0 means severe artifacts.\n"
        "Scale: 4 = excellent, 3 = good, 2 = mixed, 1 = poor, 0 = absent/broken.\n\n"
        f"SHOT PROMPT:\n{prompt}\n\n"
        f"EXPECTED ACTION:\n{action}\n\n"
        "Reply with STRICT JSON only, with no prose and no code fences:\n"
        '{"scores": {"style_adherence": 0-4, "action_adherence": 0-4, '
        '"character_consistency": 0-4, "motion_quality": 0-4, '
        '"visual_artifacts": 0-4}, "reason": "..."}\n'
    )


def parse_rubric(content: str) -> dict[str, Any]:
    """Parse strict JSON rubric scores; raise ValueError on anything not exactly valid."""
    if not isinstance(content, str):
        raise ValueError("rubric content must be a string")
    text = content.strip()
    if not text:
        raise ValueError("empty rubric content")
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"rubric is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("rubric JSON must be an object")
    if set(data.keys()) != {"scores", "reason"}:
        raise ValueError(
            f"rubric JSON must have exactly 'scores' and 'reason' (got {sorted(data.keys())})"
        )
    scores = data.get("scores")
    if not isinstance(scores, dict):
        raise ValueError("rubric scores must be an object")
    if set(scores.keys()) != set(DIMENSIONS):
        raise ValueError(
            f"rubric scores must have exactly {list(DIMENSIONS)} (got {sorted(scores.keys())})"
        )
    clean: dict[str, int] = {}
    for dim in DIMENSIONS:
        value = scores.get(dim)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"rubric score {dim} must be an integer 0..{MAX_SCORE_PER_DIMENSION}")
        if value < 0 or value > MAX_SCORE_PER_DIMENSION:
            raise ValueError(
                f"rubric score {dim} must be 0..{MAX_SCORE_PER_DIMENSION} (got {value})"
            )
        clean[dim] = value
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("rubric reason must be a non-empty string")
    total = sum(clean.values())
    return {
        "scores": clean,
        "total": total,
        "max_total": MAX_TOTAL,
        "reason": reason.strip(),
    }


def judge_rubric(
    shot: dict,
    contact_sheet: str | Path,
    *,
    backends: list[dict] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
    prompt_version: str = RUBRIC_VERSION,
) -> dict[str, Any]:
    """Try each vision backend in order and return the first strict-JSON rubric."""
    if backends is None:
        backends = base_vision.load_vision_backends()
    else:
        backends = base_vision.validate_vision_backends(list(backends))
    post = transport or base_vision._http_post
    paths = [Path(contact_sheet)]
    prompt = build_rubric_prompt(shot, prompt_version=prompt_version)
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
            parsed = parse_rubric(content)
            return {
                "scores": parsed["scores"],
                "total": parsed["total"],
                "max_total": parsed["max_total"],
                "reason": parsed["reason"],
                "backend": name,
                "prompt_version": prompt_version,
                "raw": content,
                "errors": errors,
                "attempted_backends": attempted,
            }
        except Exception as exc:  # backend error or unparseable reply: try the next backend
            errors.append({"backend": name, "error": str(exc)})
            continue
    raise QaUnavailable(
        attempted,
        f"all vision backends failed or returned invalid rubric scores: {errors}",
        errors=errors,
    )
