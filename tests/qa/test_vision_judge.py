"""Vision judge chain and strict verdict parsing (e05s02 t02)."""

from __future__ import annotations

import json

import pytest

from minimax_movies.errors import QaUnavailable
from minimax_movies.qa import vision as qa_vision
from minimax_movies.qa.vision import (
    JUDGE_PROMPT_VERSION,
    build_judge_prompt,
    judge,
    judge_shot,
    parse_verdict,
)
from minimax_movies import vision as base_vision


def _shot():
    return {
        "id": "s01",
        "prompt": "painterly 2.5D animation. Setting: abandond Mars dome. Action: Pip wakes up.",
        "action": "A tiny garden robot named Pip wakes alone inside an abandoned Mars greenhouse dome.",
        "duration_seconds": 8,
        "seed": 1234,
    }


def _deepseek_reply(content: str, reasoning: str = "") -> dict:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": content,
                    "reasoning_content": reasoning,
                    "reasoning": reasoning,
                }
            }
        ]
    }


def _ollama_reply(content: str) -> dict:
    return {"message": {"role": "assistant", "content": content}}


def test_backends_configured_in_required_order():
    backends = base_vision.load_vision_backends()
    assert [b["name"] for b in backends] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    deepseek, qwen4, ollama = backends
    assert deepseek["url"] == "http://192.168.1.200:8000/v1"
    assert deepseek["model"] == "DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2"
    assert deepseek["reasoning_lane"] is True
    assert qwen4["url"] == "http://192.168.1.251:8888/v1"
    assert qwen4["model"] == "Qwen4-35B-A3B"
    assert qwen4["reasoning_lane"] is True
    assert ollama["url"] == "http://192.168.1.215:11434"
    assert ollama["model"] == "qwen2.5vl:7b"
    assert backends[0]["max_images_per_request"] <= 4
    assert qwen4["max_images_per_request"] <= 4


def test_build_judge_prompt_contains_intent_and_strict_schema():
    shot = _shot()
    prompt = build_judge_prompt(shot)
    assert shot["prompt"] in prompt
    assert shot["action"] in prompt
    assert JUDGE_PROMPT_VERSION in prompt
    assert '"verdict"' in prompt
    assert '"pass"' in prompt and '"fail"' in prompt
    assert '"reason"' in prompt
    assert "JSON" in prompt


def test_parse_verdict_accepts_strict_pass_and_fail():
    assert parse_verdict('{"verdict": "pass", "reason": "matches"}') == {
        "verdict": "pass",
        "reason": "matches",
    }
    assert parse_verdict('{"verdict":"fail","reason":"wrong character"}') == {
        "verdict": "fail",
        "reason": "wrong character",
    }


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        'I think {"verdict": "pass", "reason": "ok"}',
        '```json\n{"verdict": "pass", "reason": "ok"}\n```',
        '["pass"]',
        '{"verdict": "maybe", "reason": "ok"}',
        '{"verdict": "PASS", "reason": "ok"}',
        '{"verdict": "pass"}',
        '{"verdict": "pass", "reason": ""}',
        '{"verdict": "pass", "reason": 5}',
    ],
)
def test_parse_verdict_rejects_invalid_replies(content):
    with pytest.raises(ValueError):
        parse_verdict(content)


def test_judge_success_reads_content_never_reasoning(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")
    calls = []

    def transport(url, payload, timeout):
        calls.append((url, payload, timeout))
        return _deepseek_reply(
            '{"verdict": "pass", "reason": "shot matches the plan"}',
            reasoning='{"verdict": "fail", "reason": "hallucinated reasoning"}',
        )

    result = judge([sheet], build_judge_prompt(_shot()), transport=transport)
    assert result["verdict"] == "pass"
    assert result["reason"] == "shot matches the plan"
    assert result["backend"] == "local-deepseek-1214"
    assert result["attempted_backends"] == ["local-deepseek-1214"]
    assert result["errors"] == []
    url, payload, timeout = calls[0]
    assert url == "http://192.168.1.200:8000/v1/chat/completions"
    assert payload["model"] == "DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2"
    assert payload["max_tokens"] >= 1500
    assert timeout == 180
    content = payload["messages"][0]["content"]
    assert content[0]["type"] == "text"
    image_parts = [part for part in content if part["type"] == "image_url"]
    assert len(image_parts) == 1


def test_judge_caps_images_at_four(tmp_path):
    sheets = []
    for index in range(6):
        path = tmp_path / f"sheet{index}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        sheets.append(path)
    calls = []

    def transport(url, payload, timeout):
        calls.append(payload)
        return _deepseek_reply('{"verdict": "pass", "reason": "ok"}')

    judge(sheets, build_judge_prompt(_shot()), transport=transport)
    content = calls[0]["messages"][0]["content"]
    assert len([part for part in content if part["type"] == "image_url"]) == 4


def test_judge_ollama_request_carries_images_as_base64(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")
    calls = []

    def transport(url, payload, timeout):
        calls.append((url, payload, timeout))
        return _ollama_reply('{"verdict": "fail", "reason": "blurry"}')

    backends = base_vision.load_vision_backends()
    result = judge([sheet], "check this", backends=[backends[2]], transport=transport)
    assert result["backend"] == "jix-omen-ollama"
    url, payload, timeout = calls[0]
    assert url == "http://192.168.1.215:11434/api/chat"
    assert payload["model"] == "qwen2.5vl:7b"
    assert payload["stream"] is False
    assert len(payload["messages"][0]["images"]) == 1
    assert timeout == 180


def test_judge_falls_through_on_error_and_unparseable_reply(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")
    scripts = [
        RuntimeError("deepseek lane down"),
        _deepseek_reply("not json at all"),
        _ollama_reply('{"verdict": "fail", "reason": "wrong action"}'),
    ]
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        item = scripts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    result = judge([sheet], build_judge_prompt(_shot()), transport=transport)
    assert result["verdict"] == "fail"
    assert result["reason"] == "wrong action"
    assert result["backend"] == "jix-omen-ollama"
    assert result["attempted_backends"] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert [e["backend"] for e in result["errors"]] == ["local-deepseek-1214", "local-qwen4"]
    assert "deepseek lane down" in result["errors"][0]["error"]
    assert len(calls) == 3


def test_judge_all_down_raises_qa_unavailable_with_attempted_backends(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")

    def transport(url, payload, timeout):
        raise RuntimeError("connection refused")

    with pytest.raises(QaUnavailable) as exc:
        judge([sheet], build_judge_prompt(_shot()), transport=transport)
    err = exc.value
    assert err.backends == ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"]
    assert len(err.errors) == 3
    assert [e["backend"] for e in err.errors] == err.backends
    message = str(err)
    assert "local-deepseek-1214" in message


def test_judge_all_unparseable_raises_qa_unavailable(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")

    def transport(url, payload, timeout):
        if "11434" in url:
            return _ollama_reply("looks fine to me")
        return _deepseek_reply("verdict=pass")

    with pytest.raises(QaUnavailable) as exc:
        judge([sheet], build_judge_prompt(_shot()), transport=transport)
    assert exc.value.backends == ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"]
    assert len(exc.value.errors) == 3


def test_judge_shot_returns_versioned_verdict_record(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG\r\n\x1a\n")
    payloads = []

    def transport(url, payload, timeout):
        payloads.append(payload)
        return _deepseek_reply('{"verdict": "pass", "reason": "ok"}')

    record = judge_shot(_shot(), sheet, transport=transport)
    assert record["verdict"] == "pass"
    assert record["reason"] == "ok"
    assert record["backend"] == "local-deepseek-1214"
    assert record["prompt_version"] == JUDGE_PROMPT_VERSION
    assert record["errors"] == []
    assert record["attempted_backends"] == ["local-deepseek-1214"]
    user_text = payloads[0]["messages"][0]["content"][0]["text"]
    assert _shot()["prompt"] in user_text
    assert _shot()["action"] in user_text
