"""ComfyUI HTTP client round trips against a fake server (e03s01 t02)."""

from __future__ import annotations

from pathlib import Path

from minimax_movies.comfy.client import ComfyClient, HttpResponse


def test_system_stats_and_object_info(fake_comfy):
    client = ComfyClient(fake_comfy.base_url)
    stats = client.system_stats()
    assert stats["system"]["comfyui_version"] == "0.49.0"
    assert stats["devices"][0]["name"].startswith("cuda:0 NVIDIA GeForce RTX 3060")

    everything = client.object_info()
    assert "MiniMaxH3ImageToVideo" in everything
    assert "MiniMaxMusic3TextEncode" in everything

    filtered = client.object_info("MiniMaxH3ImageToVideo")
    assert set(filtered.keys()) == {"MiniMaxH3ImageToVideo"}
    assert filtered["MiniMaxH3ImageToVideo"]["input"]["required"]["model"] == [
        ["minimax_h3.safetensors"]
    ]


def test_upload_image_multipart(fake_comfy, tmp_path):
    image = tmp_path / "still.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\nfake-image-data")
    client = ComfyClient(fake_comfy.base_url)
    result = client.upload_image(image)
    assert result["name"] == "still.png"
    assert result["type"] == "input"
    assert fake_comfy.last_upload is not None
    assert b"\x89PNG\r\n\x1a\nfake-image-data" in fake_comfy.last_upload["body"]
    assert b'name="image"' in fake_comfy.last_upload["body"]
    assert b'name="overwrite"' in fake_comfy.last_upload["body"]
    assert "multipart/form-data" in fake_comfy.last_upload["content_type"]
    call = [c for c in fake_comfy.calls if c["path"] == "/upload/image"][-1]
    assert call["method"] == "POST"


def test_submit_queue_history_wait_and_download(fake_comfy):
    client = ComfyClient(fake_comfy.base_url)
    graph = {"1": {"class_type": "SomeNode", "inputs": {"seed": 1234}}}
    prompt_id = client.submit(graph, client_id="client-abc")
    assert prompt_id == "pid-123"
    assert fake_comfy.last_prompt is not None
    assert fake_comfy.last_prompt["prompt"] == graph
    assert fake_comfy.last_prompt["client_id"] == "client-abc"

    queue = client.queue()
    assert queue == {"queue_running": [], "queue_pending": []}

    history = client.history(prompt_id)
    assert prompt_id in history
    assert history[prompt_id]["outputs"]["9"]["gifs"][0]["filename"] == "out.mp4"

    entry = client.wait(prompt_id, timeout=5, poll_interval=0.01)
    assert entry["status"]["status_str"] == "success"

    data = client.download("out.mp4")
    assert data == b"fake-mp4-bytes"

    client.interrupt()
    interrupt_calls = [c for c in fake_comfy.calls if c["path"] == "/interrupt"]
    assert interrupt_calls and interrupt_calls[-1]["method"] == "POST"


def test_injected_transport_used_for_all_requests():
    seen = []

    def transport(method, url, headers, body, timeout):
        seen.append((method, url, headers, body, timeout))
        return HttpResponse(200, b'{"system": {"comfyui_version": "9.9.9"}, "devices": []}', {})

    client = ComfyClient("http://fake.local:8188/", timeout=7.5, transport=transport)
    stats = client.system_stats()
    assert stats["system"]["comfyui_version"] == "9.9.9"
    method, url, _headers, _body, timeout = seen[0]
    assert method == "GET"
    assert url == "http://fake.local:8188/system_stats"
    assert timeout == 7.5


def test_client_from_config_uses_render_defaults():
    cfg_path = Path(__file__).resolve().parents[2] / "config" / "workers.yaml"
    from minimax_movies.comfy.workers import load_workers_config

    cfg = load_workers_config(cfg_path)
    client = ComfyClient.from_config(cfg)
    assert client.base_url == "http://cruisah.localdomain:8188"
    assert client.poll_interval == 2
    assert client.job_timeout == 5400
    assert client.retry == 1
