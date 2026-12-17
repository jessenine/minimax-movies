"""Typed errors, bounded retry and timeout behaviour of the worker client (e03s01 t03)."""

from __future__ import annotations

import json

import pytest

from minimax_movies.comfy.client import ComfyClient, HttpResponse, TransportError
from minimax_movies.errors import WorkerError


def _client(responses, **kwargs):
    """Build a client whose transport pops from a list of responses (Exception instances raise)."""
    state = {"calls": []}

    def transport(method, url, headers, body, timeout):
        state["calls"].append((method, url))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client = ComfyClient("http://fake.local:8188", transport=transport, **kwargs)
    return client, state


def test_non_2xx_raises_worker_error_without_retry():
    client, state = _client([HttpResponse(500, b'{"error": "boom"}', {})], retry=3)
    with pytest.raises(WorkerError) as exc:
        client.system_stats()
    assert exc.value.status == 500
    assert "system_stats" in str(exc.value)
    assert len(state["calls"]) == 1  # HTTP errors are not transport errors: no retry


def test_node_errors_expose_node_and_field():
    payload = {
        "prompt_id": "",
        "node_errors": {
            "4": {
                "errors": [
                    {
                        "type": "value_bigger_than_max",
                        "message": "Value 99 bigger than max value 10",
                        "details": "fps",
                        "extra_info": {"input_name": "fps", "node_id": "4"},
                    }
                ],
                "class_type": "MiniMaxH3ImageToVideo",
            }
        },
    }
    client, state = _client([HttpResponse(200, json.dumps(payload).encode(), {})])
    with pytest.raises(WorkerError) as exc:
        client.submit({"1": {"class_type": "X", "inputs": {}}})
    err = exc.value
    assert err.node == "4"
    assert err.field == "fps"
    assert "4" in str(err) and "fps" in str(err)
    assert len(state["calls"]) == 1


def test_submit_missing_prompt_id_raises():
    client, _ = _client([HttpResponse(200, b'{"number": 1, "node_errors": {}}', {})])
    with pytest.raises(WorkerError) as exc:
        client.submit({"1": {"class_type": "X", "inputs": {}}})
    assert "prompt_id" in str(exc.value)


def test_invalid_json_raises_worker_error():
    client, _ = _client([HttpResponse(200, b"not json", {})])
    with pytest.raises(WorkerError) as exc:
        client.queue()
    assert "invalid JSON" in str(exc.value)


def test_transport_error_retries_then_succeeds():
    responses = [
        TransportError("connection reset"),
        HttpResponse(200, b'{"system": {"comfyui_version": "0.49.0"}, "devices": []}', {}),
    ]
    client, state = _client(responses, retry=2)
    stats = client.system_stats()
    assert stats["system"]["comfyui_version"] == "0.49.0"
    assert len(state["calls"]) == 2


def test_transport_error_exhausts_retry_budget():
    client, state = _client(
        [TransportError("down"), TransportError("still down")], retry=1
    )
    with pytest.raises(WorkerError) as exc:
        client.system_stats()
    assert not isinstance(exc.value, TransportError)
    assert "transport error" in str(exc.value).lower()
    assert len(state["calls"]) == 2  # 1 initial + 1 retry


def test_wait_times_out_with_prompt_id_and_backoff():
    state = {"now": 0.0, "sleeps": []}

    def clock():
        return state["now"]

    def fake_sleep(seconds):
        state["sleeps"].append(seconds)
        state["now"] += seconds

    responses = [HttpResponse(200, b"{}", {}) for _ in range(20)]
    client, calls = _client(responses, retry=0)
    with pytest.raises(WorkerError) as exc:
        client.wait("pid-timeout-9", timeout=0.1, poll_interval=0.02, sleep=fake_sleep, clock=clock)
    message = str(exc.value)
    assert "pid-timeout-9" in message
    assert "timeout" in message.lower()
    assert exc.value.prompt_id == "pid-timeout-9"
    assert len(state["sleeps"]) >= 2
    assert state["sleeps"][0] == 0.02
    assert state["sleeps"][1] > state["sleeps"][0]  # polling backs off
    assert sum(state["sleeps"]) <= 0.1000001 + 1e-9  # bounded by timeout
    assert len(calls["calls"]) == len(state["sleeps"]) + 1


def test_wait_raises_on_error_status():
    payload = {
        "pid-bad": {
            "status": {
                "status_str": "error",
                "completed": False,
                "messages": [["execution_error", {"exception_message": "CUDA out of memory"}]],
            },
            "outputs": {},
        }
    }
    responses = [HttpResponse(200, json.dumps(payload).encode(), {})]
    client, _ = _client(responses, retry=0)
    with pytest.raises(WorkerError) as exc:
        client.wait("pid-bad", timeout=5, poll_interval=0.01)
    assert "pid-bad" in str(exc.value)
    assert "CUDA out of memory" in str(exc.value)


def test_interrupt_non_2xx_raises_worker_error():
    client, _ = _client([HttpResponse(403, b"forbidden", {})])
    with pytest.raises(WorkerError) as exc:
        client.interrupt()
    assert exc.value.status == 403
