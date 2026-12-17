"""ComfyUI HTTP client with an injectable transport.

Owns all HTTP in the project: /system_stats, /object_info, /upload/image, /prompt, /queue,
/history/{prompt_id}, /view, /interrupt. Non-2xx statuses and ComfyUI node_errors become typed
WorkerError; only transport failures are retried, at most ``retry`` times.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from minimax_movies.errors import WorkerError

Transport = Callable[[str, str, dict[str, str], bytes | None, float], "HttpResponse"]


@dataclass
class HttpResponse:
    status: int
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)


class TransportError(Exception):
    """The HTTP transport could not complete a request (connection refused, reset, timeout)."""


def urllib_transport(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 30.0,
) -> HttpResponse:
    """Default transport built on stdlib urllib. HTTP error statuses are returned, not raised."""
    request = urllib.request.Request(url, data=body, method=method)
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(
                response.status,
                response.read(),
                dict(response.headers.items()),
            )
    except urllib.error.HTTPError as exc:
        payload = exc.read() if exc.fp is not None else b""
        exc_headers = dict(exc.headers.items()) if exc.headers is not None else {}
        return HttpResponse(exc.code, payload, exc_headers)
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise TransportError(str(exc)) from exc


def _raise_node_errors(node_errors: dict[str, Any]) -> None:
    for node_id, payload in node_errors.items():
        errors = payload.get("errors") if isinstance(payload, dict) else None
        if isinstance(errors, list) and errors:
            first = errors[0] if isinstance(errors[0], dict) else {}
            extra = first.get("extra_info") if isinstance(first.get("extra_info"), dict) else {}
            field = (
                extra.get("input_name")
                or extra.get("field")
                or first.get("field")
                or first.get("details")
                or first.get("message")
                or "unknown"
            )
            message = first.get("message") or first.get("details") or str(first)
            raise WorkerError(
                f"ComfyUI rejected the graph: node {node_id} field {field}: {message}",
                node=str(node_id),
                field=str(field),
            )
        raise WorkerError(
            f"ComfyUI rejected the graph: node {node_id}: {payload}",
            node=str(node_id),
        )


class ComfyClient:
    """One small client for all ComfyUI workers."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        retry: int = 1,
        poll_interval: float = 2.0,
        job_timeout: float = 1800.0,
        transport: Transport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.retry = max(0, int(retry))
        self.poll_interval = float(poll_interval)
        self.job_timeout = float(job_timeout)
        self._transport: Transport = transport or urllib_transport

    @classmethod
    def from_config(
        cls,
        config: Any,
        worker: str = "primary",
        transport: Transport | None = None,
    ) -> "ComfyClient":
        """Build a client for the primary or a named worker using config render_defaults."""
        if worker == "primary":
            target = config.primary
        elif worker == "overflow":
            target = config.overflow
            if target is None:
                raise WorkerError("no overflow worker configured")
        else:
            target = config.worker(worker)
        rd = config.render_defaults
        return cls(
            target.base_url,
            timeout=float(rd.get("http_timeout_seconds", 30)),
            retry=int(rd.get("retry_on_worker_error", 1)),
            poll_interval=float(rd.get("poll_interval_seconds", 2)),
            job_timeout=float(rd.get("job_timeout_seconds", 1800)),
            transport=transport,
        )

    # --- low level ---------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
    ) -> HttpResponse:
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        attempts = 0
        while True:
            try:
                response = self._transport(method, url, headers or {}, body, self.timeout)
            except TransportError as exc:
                if attempts < self.retry:
                    attempts += 1
                    continue
                raise WorkerError(f"transport error contacting {url}: {exc}") from exc
            break
        if response.status < 200 or response.status >= 300:
            snippet = ""
            if response.body:
                snippet = response.body[:300].decode("utf-8", "replace")
            raise WorkerError(
                f"HTTP {response.status} from {path}: {snippet}", status=response.status
            )
        return response

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._request(method, path, **kwargs)
        if not response.body:
            return {}
        try:
            return json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WorkerError(f"invalid JSON from {path}: {exc}") from exc

    # --- endpoints ---------------------------------------------------------

    def system_stats(self) -> dict[str, Any]:
        return self._json("GET", "/system_stats")

    def object_info(self, node: str | None = None) -> dict[str, Any]:
        if node is None:
            return self._json("GET", "/object_info")
        return self._json("GET", "/object_info/" + urllib.parse.quote(node, safe=""))

    def upload_image(self, path: str | Path) -> dict[str, Any]:
        file_path = Path(path)
        data = file_path.read_bytes()
        boundary = "----minimaxmovies" + uuid.uuid4().hex
        parts: list[bytes] = []
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="image"; filename="{file_path.name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8")
        )
        parts.append(data)
        parts.append(
            (
                f"\r\n--{boundary}\r\n"
                f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue'
                f"\r\n--{boundary}\r\n"
                f'Content-Disposition: form-data; name="type"\r\n\r\ninput'
                f"\r\n--{boundary}--\r\n"
            ).encode("utf-8")
        )
        body = b"".join(parts)
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        return self._json("POST", "/upload/image", body=body, headers=headers)

    def submit(self, prompt_graph: dict[str, Any], client_id: str | None = None) -> str:
        payload = {
            "prompt": prompt_graph,
            "client_id": client_id or uuid.uuid4().hex,
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        data = self._json("POST", "/prompt", body=body, headers=headers)
        if not isinstance(data, dict):
            raise WorkerError("submit: unexpected response shape from /prompt")
        node_errors = data.get("node_errors") or {}
        if node_errors:
            _raise_node_errors(node_errors)
        prompt_id = data.get("prompt_id")
        if not prompt_id:
            raise WorkerError("submit: response missing prompt_id")
        return str(prompt_id)

    def queue(self) -> dict[str, Any]:
        return self._json("GET", "/queue")

    def history(self, prompt_id: str) -> dict[str, Any]:
        return self._json("GET", "/history/" + urllib.parse.quote(str(prompt_id), safe=""))

    def download(
        self,
        filename: str,
        *,
        subfolder: str = "",
        folder_type: str = "output",
    ) -> bytes:
        query: dict[str, Any] = {"filename": filename, "type": folder_type}
        if subfolder:
            query["subfolder"] = subfolder
        response = self._request("GET", "/view", query=query)
        return response.body

    def interrupt(self) -> None:
        self._request("POST", "/interrupt", body=b"")

    def wait(
        self,
        prompt_id: str,
        *,
        timeout: float | None = None,
        poll_interval: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> dict[str, Any]:
        """Poll history with backoff until the job finishes, fails, or times out."""
        timeout_value = self.job_timeout if timeout is None else float(timeout)
        base_delay = self.poll_interval if poll_interval is None else float(poll_interval)
        base_delay = max(base_delay, 0.001)
        deadline = clock() + timeout_value
        delay = base_delay
        while True:
            history = self.history(prompt_id)
            record = history.get(prompt_id) if isinstance(history, dict) else None
            if isinstance(record, dict) and record:
                status = record.get("status") if isinstance(record.get("status"), dict) else {}
                status_str = status.get("status_str") or record.get("status_str") or ""
                if status_str == "error":
                    detail = _error_message(record)
                    raise WorkerError(
                        f"job {prompt_id} failed: {detail}", prompt_id=prompt_id
                    )
                completed = status.get("completed")
                if completed is True or status_str == "success" or record.get("outputs"):
                    return record
            remaining = deadline - clock()
            if remaining <= 0:
                raise WorkerError(
                    f"timeout waiting for prompt {prompt_id} after {timeout_value}s",
                    prompt_id=prompt_id,
                )
            sleep(min(delay, remaining))
            delay = min(delay * 2, max(base_delay, 30.0))


def _error_message(record: dict[str, Any]) -> str:
    status = record.get("status") if isinstance(record.get("status"), dict) else {}
    messages = status.get("messages") or record.get("messages") or []
    for item in messages:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            kind, payload = item
            if isinstance(payload, dict) and payload.get("exception_message"):
                return str(payload["exception_message"])
    return str(status.get("status_str") or "execution error")
