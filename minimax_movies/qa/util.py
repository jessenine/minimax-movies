"""Shared strict-JSON vision backend helper for reference/motion/emotion QA."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from minimax_movies import vision as base_vision
from minimax_movies.errors import QaUnavailable


def ask_json(
    images: list[Path],
    prompt: str,
    *,
    parser: Callable[[str], dict[str, Any]],
    backends: list[dict[str, Any]] | None = None,
    transport: Callable[[str, dict[str, float], dict], dict] | None = None,
) -> dict[str, Any]:
    """Ask configured vision backends and return the first strict-JSON parsed result."""
    if backends is None:
        configured = base_vision.load_vision_backends()
    else:
        configured = base_vision.validate_vision_backends(list(backends))
    post = transport or base_vision._http_post
    attempted: list[str] = []
    errors: list[dict[str, str]] = []
    for backend in configured:
        name = str(backend.get("name") or backend.get("model") or "backend")
        attempted.append(name)
        try:
            url, payload = base_vision._build_request(backend, images, prompt)
            timeout = float(backend.get("timeout_seconds", 180))
            response = post(url, payload, timeout)
            content = base_vision._extract_content(backend, response)
            parsed = parser(content)
            return {
                "parsed": parsed,
                "backend": name,
                "raw": content,
                "errors": errors,
                "attempted_backends": attempted,
            }
        except Exception as exc:  # backend or parse failure -> next backend
            errors.append({"backend": name, "error": str(exc)})
    raise QaUnavailable(
        attempted,
        f"all vision backends failed or returned invalid JSON: {errors}",
        errors=errors,
    )
