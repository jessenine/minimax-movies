"""Vision judge backend fallthrough chain (e07s01 t03)."""

from __future__ import annotations

import pytest

from minimax_movies import vision as base_vision
from minimax_movies.errors import QaUnavailable
from minimax_movies.qa.vision import build_judge_prompt, judge, judge_shot


def _shot():
    return {
        "id": "s01",
        "prompt": "painterly 2.5D animation. Setting: abandoned Mars dome.",
        "action": "A tiny robot wakes beside a sprout.",
        "duration_seconds": 8,
        "seed": 1234,
    }


def _openai_reply(content: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def _ollama_reply(content: str) -> dict:
    return {"message": {"role": "assistant", "content": content}}


def _sheet(tmp_path, count=1):
    sheets = []
    for index in range(count):
        path = tmp_path / f"sheet{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        sheets.append(path)
    return sheets


def test_chain_stops_at_first_parseable_verdict_and_records_backend(tmp_path):
    sheet = _sheet(tmp_path)[0]
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        return _openai_reply('{"verdict": "pass", "reason": "matches the plan"}')

    result = judge([sheet], "check", transport=transport)
    assert result["verdict"] == "pass"
    assert result["backend"] == "local-deepseek-1214"
    assert result["attempted_backends"] == ["local-deepseek-1214"]
    assert result["errors"] == []
    assert len(calls) == 1


def test_chain_walks_in_order_past_error_and_unparseable_reply(tmp_path):
    sheet = _sheet(tmp_path)[0]
    scripts = [
        RuntimeError("deepseek lane unreachable"),
        _openai_reply("sure, the clip looks good"),
        _ollama_reply('{"verdict": "fail", "reason": "sprout is missing"}'),
    ]
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        item = scripts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    result = judge([sheet], "check", transport=transport)
    assert result["verdict"] == "fail"
    assert result["reason"] == "sprout is missing"
    assert result["backend"] == "jix-omen-ollama"
    assert result["attempted_backends"] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert [e["backend"] for e in result["errors"]] == [
        "local-deepseek-1214",
        "local-qwen4",
    ]
    assert "unreachable" in result["errors"][0]["error"]
    assert len(calls) == 3
    assert "11434" in calls[2]


def test_chain_all_failing_raises_qa_unavailable_with_attempted_backends(tmp_path):
    sheet = _sheet(tmp_path)[0]

    def transport(url, payload, timeout):
        if "11434" in url:
            return _ollama_reply("no json here")
        raise RuntimeError("lane down")

    with pytest.raises(QaUnavailable) as exc:
        judge([sheet], "check", transport=transport)
    err = exc.value
    assert err.backends == ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"]
    assert [e["backend"] for e in err.errors] == err.backends
    assert "local-deepseek-1214" in str(err)
    assert "jix-omen-ollama" in str(err)


def test_every_chain_attempt_sends_at_most_four_images_and_generous_max_tokens(tmp_path):
    sheets = _sheet(tmp_path, 6)
    payloads = []

    def transport(url, payload, timeout):
        payloads.append((url, payload))
        return _openai_reply("not a verdict")

    with pytest.raises(QaUnavailable):
        judge(sheets, build_judge_prompt(_shot()), transport=transport)
    assert len(payloads) == 3
    for url, payload in payloads:
        if "11434" in url:
            assert len(payload["messages"][0]["images"]) <= 4
        else:
            parts = payload["messages"][0]["content"]
            images = [p for p in parts if p["type"] == "image_url"]
            assert len(images) <= 4
            assert payload["max_tokens"] >= 1500


def test_judge_shot_records_backend_and_attempted_chain(tmp_path):
    sheet = _sheet(tmp_path)[0]
    scripts = [
        RuntimeError("first down"),
        _openai_reply('{"verdict": "pass", "reason": "matches"}'),
    ]

    def transport(url, payload, timeout):
        item = scripts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    record = judge_shot(_shot(), sheet, transport=transport)
    assert record["backend"] == "local-qwen4"
    assert record["verdict"] == "pass"
    assert record["attempted_backends"] == ["local-deepseek-1214", "local-qwen4"]
    assert [e["backend"] for e in record["errors"]] == ["local-deepseek-1214"]
    assert record["prompt_version"]


def test_explicit_backend_chain_is_validated_before_any_request(tmp_path):
    sheet = _sheet(tmp_path)[0]
    bad = [{"name": "bad", "kind": "openai-compatible", "url": "http://x.invalid/v1", "model": "m"}]
    bad[0]["max_images_per_request"] = 9
    bad[0]["timeout_seconds"] = 10
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        return _openai_reply('{"verdict": "pass", "reason": "ok"}')

    with pytest.raises(ValueError):
        judge([sheet], "check", backends=bad, transport=transport)
    assert calls == []


def test_configured_chain_order_is_the_judge_order():
    backends = base_vision.load_vision_backends()
    assert [b["name"] for b in backends] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
