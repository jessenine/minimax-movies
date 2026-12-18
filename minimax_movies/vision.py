"""Vision judge backend chain (ADR-0007).

Order comes from config/workers.yaml ``vision_qa.backends``: local DeepSeek 1214, then local
Qwen4, then jix-omen Ollama. Rules for every backend: at most 4 images per request, a generous
``max_tokens`` for reasoning lanes, and only the ``content`` field is read.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.errors import QaUnavailable

WORKERS_RELPATH = Path("config") / "workers.yaml"
_MAX_IMAGES = 4


def resolve_workers_config() -> Path:
    env = os.environ.get("MINIMAX_MOVIES_WORKERS")
    if env:
        return Path(env)
    starts = [Path.cwd(), Path(__file__).resolve().parent]
    for start in starts:
        for parent in (start, *start.parents):
            candidate = parent / WORKERS_RELPATH
            if candidate.is_file():
                return candidate
    raise FileNotFoundError(f"workers config not found (looked for {WORKERS_RELPATH})")


def load_workers_config(path: str | Path | None = None) -> dict:
    config_path = Path(path) if path is not None else resolve_workers_config()
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"workers config must be a mapping: {config_path}")
    return data


def validate_vision_backends(backends: Any) -> list[dict]:
    """Validate the judge chain: every entry names a worker, url, model and a sane image cap."""
    if not isinstance(backends, list) or not backends:
        raise ValueError("vision_qa.backends must be a non-empty list")
    seen: set[str] = set()
    for index, backend in enumerate(backends):
        if not isinstance(backend, dict):
            raise ValueError(f"vision_qa.backends[{index}] must be a mapping")
        name = str(backend.get("name") or "").strip()
        if not name:
            raise ValueError(f"vision_qa.backends[{index}] needs a name")
        if name in seen:
            raise ValueError(f"vision_qa.backends has duplicate backend name: {name}")
        seen.add(name)
        url = str(backend.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"vision backend {name!r} needs an http(s) url")
        if not str(backend.get("model") or "").strip():
            raise ValueError(f"vision backend {name!r} needs a model")
        kind = str(backend.get("kind") or "").strip()
        if not kind:
            raise ValueError(f"vision backend {name!r} needs a kind")
        cap = backend.get("max_images_per_request")
        if isinstance(cap, bool) or not isinstance(cap, int) or not (1 <= cap <= _MAX_IMAGES):
            raise ValueError(
                f"vision backend {name!r} max_images_per_request must be 1..{_MAX_IMAGES} (got {cap!r})"
            )
        timeout = backend.get("timeout_seconds")
        try:
            timeout_value = float(timeout)
        except (TypeError, ValueError):
            raise ValueError(
                f"vision backend {name!r} timeout_seconds must be a positive number (got {timeout!r})"
            ) from None
        if timeout_value <= 0:
            raise ValueError(
                f"vision backend {name!r} timeout_seconds must be positive (got {timeout!r})"
            )
    return list(backends)


def load_vision_backends(config: dict | None = None, path: str | Path | None = None) -> list[dict]:
    if config is None:
        config = load_workers_config(path)
    backends = (config.get("vision_qa") or {}).get("backends") or []
    if not isinstance(backends, list):
        raise ValueError("vision_qa.backends must be a list")
    return validate_vision_backends(backends)


def _http_get(url: str, timeout: float) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _probe_url(backend: dict) -> str:
    base_url = str(backend["url"]).rstrip("/")
    if backend.get("kind") == "ollama":
        return f"{base_url}/api/tags"
    return f"{base_url}/models"


def _listed_model_names(backend: dict, response: Any) -> list[str]:
    if not isinstance(response, dict):
        return []
    if backend.get("kind") == "ollama":
        models = response.get("models") or []
        return [
            str(entry.get("name") or entry.get("model") or "")
            for entry in models
            if isinstance(entry, dict)
        ]
    data = response.get("data") or []
    return [str(entry.get("id") or "") for entry in data if isinstance(entry, dict)]


def probe_vision_backends(
    backends: list[dict] | None = None,
    *,
    get: Callable[[str, float], dict] | None = None,
    probe_timeout: float = 3.0,
) -> list[dict]:
    """Probe every configured vision backend; unreachable ones are reported, never raised."""
    if backends is None:
        backends = load_vision_backends()
    getter = get or _http_get
    results: list[dict] = []
    for backend in backends:
        name = str(backend.get("name") or backend.get("model") or "backend")
        url = str(backend.get("url") or "")
        model = str(backend.get("model") or "")
        try:
            timeout = float(backend.get("probe_timeout_seconds", probe_timeout))
            response = getter(_probe_url(backend), timeout)
            names = _listed_model_names(backend, response)
            model_present = any(model == listed or listed.startswith(model) for listed in names)
            results.append(
                {
                    "name": name,
                    "url": url,
                    "model": model,
                    "reachable": bool(model_present),
                    "model_present": model_present,
                    "detail": "ok" if model_present else f"model {model!r} not listed",
                }
            )
        except Exception as exc:  # unreachable backend is a warning, never a failure
            results.append(
                {
                    "name": name,
                    "url": url,
                    "model": model,
                    "reachable": False,
                    "model_present": False,
                    "detail": str(exc),
                }
            )
    return results


def _mime_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    if suffix == ".gif":
        return "image/gif"
    return "image/png"


def _encode_image(path: Path) -> str:
    data = path.read_bytes()
    return base64.b64encode(data).decode("ascii")


def _http_post(url: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _build_request(backend: dict, images: list[Path], prompt: str) -> tuple[str, dict]:
    kind = backend.get("kind", "openai-compatible")
    limit = min(int(backend.get("max_images_per_request", _MAX_IMAGES)), _MAX_IMAGES)
    selected = images[:limit]
    base_url = str(backend["url"]).rstrip("/")
    timeout = float(backend.get("timeout_seconds", 180))

    if kind == "ollama":
        payload = {
            "model": backend["model"],
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [_encode_image(p) for p in selected],
                }
            ],
        }
        return f"{base_url}/api/chat", payload

    max_tokens = 4096 if backend.get("reasoning_lane") else 1500
    min_tokens = int(backend.get("min_max_tokens", 800))
    content: list[dict] = [{"type": "text", "text": prompt}]
    for path in selected:
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{_mime_for(path)};base64,{_encode_image(path)}"
                },
            }
        )
    payload = {
        "model": backend["model"],
        "temperature": 0,
        "max_tokens": max(max_tokens, min_tokens),
        "messages": [{"role": "user", "content": content}],
    }
    return f"{base_url}/chat/completions", payload


def _extract_content(backend: dict, response: Any) -> str:
    if not isinstance(response, dict):
        raise ValueError("response is not a JSON object")
    if backend.get("kind") == "ollama":
        content = (response.get("message") or {}).get("content")
    else:
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("response has no choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty content")
    return content


def ask(
    images: list[Path | str],
    prompt: str,
    backends: list[dict] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
) -> tuple[str, str]:
    """Ask the vision chain; returns (content, backend_name) for the first usable reply."""
    if backends is None:
        backends = load_vision_backends()
    post = transport or _http_post
    paths = [Path(p) for p in images]
    attempted: list[str] = []
    errors: list[str] = []
    for backend in backends:
        name = str(backend.get("name") or backend.get("model") or "backend")
        attempted.append(name)
        try:
            url, payload = _build_request(backend, paths, prompt)
            timeout = float(backend.get("timeout_seconds", 180))
            response = post(url, payload, timeout)
            content = _extract_content(backend, response)
            return content, name
        except Exception as exc:  # try the next backend
            errors.append(f"{name}: {exc}")
            continue
    raise QaUnavailable(attempted, f"all vision backends failed: {'; '.join(errors)}")
