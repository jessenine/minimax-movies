"""Pluggable video-capable QA backend interface (disabled unless configured).

Local vision lanes are image-only. A deployment may configure an OpenAI-compatible
video-capable endpoint under ``video_qa`` in config/workers.yaml:
    video_qa:
      enabled: true
      backends:
        - name: remote-video
          kind: openai-compatible-video
          url: https://example/v1
          model: video-reviewer
          api_key_env: VIDEO_QA_API_KEY   # name of env var; secret never stored in repo
          timeout_seconds: 300
Credentials stay in the environment; no key is read at import time and no network
call happens unless review_video is explicitly called with configured backends.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Callable

from minimax_movies.errors import QaUnavailable

VIDEO_PROMPT_VERSION = "qa-video-v1"
_TRANSPORT = Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]]


def _http_post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def load_video_qa_backends(config: Any) -> list[dict[str, Any]]:
    """Return configured video-capable backends, or [] while video_qa is disabled."""
    section = config.get("video_qa") if isinstance(config, dict) else getattr(config, "video_qa", None)
    if section is None:
        return []
    if not isinstance(section, dict):
        raise ValueError("video_qa must be a mapping")
    if not bool(section.get("enabled", False)):
        return []
    backends = section.get("backends") or []
    if not isinstance(backends, list):
        raise ValueError("video_qa.backends must be a list")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, backend in enumerate(backends):
        if not isinstance(backend, dict):
            raise ValueError(f"video_qa.backends[{index}] must be a mapping")
        name = str(backend.get("name") or "").strip()
        if not name:
            raise ValueError(f"video_qa.backends[{index}] needs a name")
        if name in seen:
            raise ValueError(f"video_qa.backends duplicate name: {name}")
        seen.add(name)
        kind = str(backend.get("kind") or "").strip()
        if kind != "openai-compatible-video":
            raise ValueError(
                f"video_qa backend {name!r} kind must be 'openai-compatible-video' (got {kind!r})"
            )
        url = str(backend.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"video_qa backend {name!r} needs an http(s) url")
        model = str(backend.get("model") or "").strip()
        if not model:
            raise ValueError(f"video_qa backend {name!r} needs a model")
        api_key_env = str(backend.get("api_key_env") or "").strip()
        if not api_key_env:
            raise ValueError(
                f"video_qa backend {name!r} needs api_key_env naming the env var for its secret"
            )
        timeout = backend.get("timeout_seconds", 300)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or float(timeout) <= 0:
            raise ValueError(f"video_qa backend {name!r} timeout_seconds must be positive")
        entry = dict(backend)
        entry["name"] = name
        entry["kind"] = kind
        entry["url"] = url.rstrip("/")
        entry["model"] = model
        entry["api_key_env"] = api_key_env
        entry["timeout_seconds"] = float(timeout)
        out.append(entry)
    return out


def review_video(
    video_path: str | Path,
    prompt: str,
    *,
    backends: list[dict[str, Any]],
    transport: _TRANSPORT | None = None,
) -> tuple[str, str]:
    """Send a video-capable review request; return (content, backend_name).

    Raises QaUnavailable when no backend is configured or every configured backend fails.
    The video is sent inline as a base64 data URL for OpenAI-compatible video endpoints.
    """
    if not backends:
        raise QaUnavailable([], "no video-capable QA backend configured (video_qa disabled)")
    path = Path(video_path)
    if not path.is_file() or path.stat().st_size <= 0:
        raise QaUnavailable([], f"video file missing or empty: {path}")
    data_url = "data:video/mp4;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    post = transport or _http_post
    attempted: list[str] = []
    errors: list[dict[str, str]] = []
    for backend in backends:
        name = str(backend.get("name") or "video-backend")
        attempted.append(name)
        api_key = os.environ.get(str(backend.get("api_key_env") or ""))
        if not api_key:
            errors.append(
                {"backend": name, "error": f"missing env var {backend.get('api_key_env')}"}
            )
            continue
        payload = {
            "model": backend["model"],
            "temperature": 0,
            "max_tokens": int(backend.get("max_tokens", 4096)),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "video_url", "video_url": {"url": data_url}},
                    ],
                }
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        try:
            response = post(
                f"{backend['url']}/chat/completions",
                payload,
                headers,
                float(backend.get("timeout_seconds", 300)),
            )
            content = response["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty content")
            return content, name
        except Exception as exc:
            errors.append({"backend": name, "error": str(exc)})
    raise QaUnavailable(
        attempted,
        f"all video-capable QA backends failed: {errors}",
        errors=errors,
    )
