"""Shared fake ComfyUI HTTP server for all tests (no network beyond localhost)."""

from __future__ import annotations

import json
import re
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest


def tiny_png(width: int = 32, height: int = 18, color: tuple[int, int, int] = (90, 150, 210)) -> bytes:
    """A valid solid-colour 8-bit RGB PNG built with stdlib only."""
    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


class FakeComfyServer:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.last_prompt: dict | None = None
        self.last_upload: dict | None = None
        self.prompt_graphs: list[dict] = []
        self.prompt_response = {"prompt_id": "pid-123", "number": 1, "node_errors": {}}
        self.history_entry = {
            "status": {"status_str": "success", "completed": True},
            "outputs": {"9": {"gifs": [{"filename": "out.mp4"}]}},
        }
        self.history_by_id: dict[str, dict] = {}
        self.images: dict[str, bytes] = {}
        self.videos: dict[str, bytes] = {}
        self.audio: dict[str, bytes] = {}
        self.still_bytes: bytes | None = None  # None -> synthesize tiny_png()
        self.video_bytes: bytes = b"fake-h3-clip"
        self.audio_bytes: bytes = b"fake-audio-flac"
        self.drop_still_outputs = False
        self.drop_video_outputs = False
        self.prompt_error_status: int | None = None
        self.prompt_failure_statuses: list[int] = []
        self.prompt_attempts = 0
        self.prompt_counter = 0
        self.queue_running_count = 0
        self.queue_pending_count = 0
        self.view_bytes = b"fake-mp4-bytes"
        self.system_stats = {
            "system": {
                "os": "linux",
                "comfyui_version": "0.49.0",
                "python_version": "3.12.0",
                "pytorch_version": "2.9.0",
            },
            "devices": [
                {
                    "name": "cuda:0 NVIDIA GeForce RTX 3060 : cudaMallocAsync",
                    "type": "cuda",
                    "index": 0,
                    "vram_total": 12884901888,
                    "vram_free": 10000000000,
                }
            ],
        }
        self.object_info = {
            "MiniMaxH3ImageToVideo": {
                "input": {
                    "required": {
                        "model": [["minimax_h3.safetensors"]],
                        "vae": [["minimax_h3_vae.safetensors"]],
                    }
                }
            },
            "MiniMaxH3ReferenceToVideo": {
                "input": {"required": {"model": [["minimax_h3.safetensors"]]}}
            },
            "MiniMaxH3ContextWindows": {"input": {"required": {}}},
            "MiniMaxH3ImageConditioning": {"input": {"required": {}}},
            "MiniMaxH3AddGuide": {"input": {"required": {}}},
            "MiniMaxH3SigmaShift": {"input": {"required": {}}},
            "EmptyMiniMaxH3LatentAV": {"input": {"required": {}}},
            "MiniMaxMusic3TextEncode": {
                "input": {"required": {"clip": [["minimax_music_clip.safetensors"]]}}
            },
            "EmptyMiniMaxMusic3LatentAudio": {"input": {"required": {}}},
        }
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> None:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 - silence test output
                pass

            def _record(self, method: str, path: str, body: bytes) -> None:
                outer.calls.append({"method": method, "path": path, "body": body})

            def _send_json(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_bytes(self, status: int, data: bytes, content_type: str = "application/octet-stream") -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parsed = urlparse(self.path)
                self._record("GET", self.path, b"")
                path = parsed.path
                query = parse_qs(parsed.query)
                if path == "/system_stats":
                    self._send_json(200, outer.system_stats)
                elif path == "/object_info":
                    self._send_json(200, outer.object_info)
                elif path.startswith("/object_info/"):
                    name = path.split("/object_info/", 1)[1]
                    if name in outer.object_info:
                        self._send_json(200, {name: outer.object_info[name]})
                    else:
                        self._send_json(404, {"error": f"unknown node {name}"})
                elif path == "/queue":
                    running = [{"prompt_id": f"run-{i}"} for i in range(outer.queue_running_count)]
                    pending = [{"prompt_id": f"pend-{i}"} for i in range(outer.queue_pending_count)]
                    self._send_json(200, {"queue_running": running, "queue_pending": pending})
                elif path.startswith("/history/"):
                    prompt_id = path.split("/history/", 1)[1]
                    if prompt_id in outer.history_by_id:
                        self._send_json(200, {prompt_id: outer.history_by_id[prompt_id]})
                    elif prompt_id == "pid-123":
                        self._send_json(200, {prompt_id: outer.history_entry})
                    else:
                        self._send_json(200, {})
                elif path == "/view":
                    filename = (query.get("filename") or [""])[0]
                    if filename in outer.images:
                        self._send_bytes(200, outer.images[filename], "image/png")
                    elif filename in outer.videos:
                        self._send_bytes(200, outer.videos[filename], "video/mp4")
                    elif filename in outer.audio:
                        self._send_bytes(200, outer.audio[filename], "audio/flac")
                    elif filename == "out.mp4":
                        self._send_bytes(200, outer.view_bytes, "video/mp4")
                    else:
                        self._send_json(404, {"error": f"missing file {filename}"})
                else:
                    self._send_json(404, {"error": f"unknown path {path}"})

            def do_POST(self):
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length else b""
                self._record("POST", self.path, body)
                if parsed.path == "/prompt":
                    outer.prompt_attempts += 1
                    if outer.prompt_failure_statuses:
                        status = outer.prompt_failure_statuses.pop(0)
                        self._send_json(status, {"error": "scheduled failure"})
                        return
                    if outer.prompt_error_status is not None:
                        self._send_json(outer.prompt_error_status, {"error": "boom"})
                        return
                    payload = json.loads(body.decode("utf-8"))
                    outer.last_prompt = payload
                    graph = payload.get("prompt") or {}
                    outer.prompt_graphs.append(graph)
                    save_node = None
                    if isinstance(graph, dict):
                        for node_id, node in graph.items():
                            if isinstance(node, dict) and node.get("class_type") in (
                                "SaveImage",
                                "SaveVideo",
                                "SaveAudio",
                                "SaveAudioAdvanced",
                            ):
                                save_node = (node_id, node)
                                break
                    if save_node is not None:
                        outer.prompt_counter += 1
                        node_id, node = save_node
                        inputs = node.get("inputs") if isinstance(node.get("inputs"), dict) else {}
                        prefix = inputs.get("filename_prefix") or f"output_{outer.prompt_counter}"
                        if node.get("class_type") in ("SaveAudio", "SaveAudioAdvanced"):
                            prompt_id = f"pid-audio-{outer.prompt_counter}"
                            basename = prefix.rsplit("/", 1)[-1]
                            subfolder = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
                            filename = f"{basename}_00001_.flac"
                            outer.audio[filename] = outer.audio_bytes
                            outputs = {
                                str(node_id): {
                                    "audio": [
                                        {
                                            "filename": filename,
                                            "subfolder": subfolder,
                                            "type": "output",
                                        }
                                    ]
                                }
                            }
                        elif node.get("class_type") == "SaveVideo":
                            prompt_id = f"pid-shot-{outer.prompt_counter}"
                            basename = prefix.rsplit("/", 1)[-1]
                            subfolder = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
                            filename = f"{basename}_00001_.mp4"
                            outer.videos[filename] = outer.video_bytes
                            if outer.drop_video_outputs:
                                outputs = {}
                            else:
                                outputs = {
                                    str(node_id): {
                                        "images": [
                                            {
                                                "filename": filename,
                                                "subfolder": subfolder,
                                                "type": "output",
                                            }
                                        ],
                                        "animated": [True],
                                    }
                                }
                        else:
                            prompt_id = f"pid-still-{outer.prompt_counter}"
                            filename = f"{prefix}_00001_.png"
                            image_bytes = (
                                outer.still_bytes if outer.still_bytes is not None else tiny_png(32, 18)
                            )
                            outer.images[filename] = image_bytes
                            if outer.drop_still_outputs:
                                outputs = {}
                            else:
                                outputs = {
                                    str(node_id): {
                                        "images": [
                                            {"filename": filename, "subfolder": "", "type": "output"}
                                        ]
                                    }
                                }
                        outer.history_by_id[prompt_id] = {
                            "status": {"status_str": "success", "completed": True},
                            "outputs": outputs,
                        }
                        self._send_json(
                            200,
                            {"prompt_id": prompt_id, "number": outer.prompt_counter, "node_errors": {}},
                        )
                    else:
                        self._send_json(200, outer.prompt_response)
                elif parsed.path == "/upload/image":
                    outer.last_upload = {
                        "body": body,
                        "content_type": self.headers.get("Content-Type", ""),
                    }
                    match = re.search(rb'filename="([^"]+)"', body)
                    filename = match.group(1).decode("utf-8") if match else "unknown"
                    self._send_json(200, {"name": filename, "subfolder": "", "type": "input"})
                elif parsed.path == "/interrupt":
                    self._send_json(200, {})
                else:
                    self._send_json(404, {"error": f"unknown path {parsed.path}"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)


@pytest.fixture()
def fake_comfy():
    server = FakeComfyServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()
