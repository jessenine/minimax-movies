"""Benchmark rubric judge: graded VLM scoring with strict JSON and backend fallback."""

from __future__ import annotations

import json

import pytest

from minimax_movies.bench.rubric import (
    DIMENSIONS,
    MAX_SCORE_PER_DIMENSION,
    RUBRIC_VERSION,
    build_rubric_prompt,
    judge_rubric,
    parse_rubric,
)
from minimax_movies.errors import QaUnavailable

SHOT = {
    "id": "s03",
    "prompt": "painterly 2.5D animation. Action: Pip carries one drop to the last sprout.",
    "action": "Pip carries one drop to the last sprout.",
}

BACKENDS = [
    {
        "name": "fake-a",
        "kind": "openai-compatible",
        "url": "http://fake-a.local/v1",
        "model": "fake-a-model",
        "max_images_per_request": 4,
        "timeout_seconds": 30,
    },
    {
        "name": "fake-b",
        "kind": "openai-compatible",
        "url": "http://fake-b.local/v1",
        "model": "fake-b-model",
        "max_images_per_request": 4,
        "timeout_seconds": 30,
    },
]


def _scores(value=3):
    return {dim: value for dim in DIMENSIONS}


def _reply(scores=None, reason="solid match"):
    return json.dumps({"scores": scores or _scores(), "reason": reason})


def _response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_rubric_dimensions_and_version_are_declared():
    assert DIMENSIONS == (
        "style_adherence",
        "action_adherence",
        "character_consistency",
        "motion_quality",
        "visual_artifacts",
    )
    assert MAX_SCORE_PER_DIMENSION == 4
    assert RUBRIC_VERSION == "bench-rubric-v1"


def test_build_rubric_prompt_names_shot_intent_and_dimensions():
    prompt = build_rubric_prompt(SHOT)
    assert "s03" in prompt
    assert SHOT["prompt"] in prompt
    assert SHOT["action"] in prompt
    assert RUBRIC_VERSION in prompt
    for dim in DIMENSIONS:
        assert dim in prompt
    assert "0" in prompt and "4" in prompt
    assert '"scores"' in prompt and '"reason"' in prompt


def test_parse_rubric_valid_returns_scores_total_and_reason():
    parsed = parse_rubric(_reply(_scores(4), "excellent"))
    assert parsed["scores"] == _scores(4)
    assert parsed["total"] == 4 * len(DIMENSIONS)
    assert parsed["max_total"] == 4 * len(DIMENSIONS)
    assert parsed["reason"] == "excellent"


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[]",
        json.dumps({"scores": _scores(), "reason": ""}),
        json.dumps({"scores": {k: 3 for k in DIMENSIONS[:2]}, "reason": "missing dims"}),
        json.dumps({"scores": {**{k: 3 for k in DIMENSIONS}, "extra": 1}, "reason": "extra"}),
        json.dumps({"scores": {**{k: 3 for k in DIMENSIONS}, "motion_quality": 5}, "reason": "range"}),
        json.dumps({"scores": {**{k: 3 for k in DIMENSIONS}, "motion_quality": -1}, "reason": "range"}),
        json.dumps({"scores": {**{k: 3 for k in DIMENSIONS}, "motion_quality": True}, "reason": "bool"}),
        json.dumps({"scores": {**{k: 3 for k in DIMENSIONS}, "motion_quality": "3"}, "reason": "str"}),
        json.dumps({"scores": _scores(), "reason": "   "}),
        json.dumps({"scores": _scores(), "verdict": "pass", "reason": "x"}),
    ],
)
def test_parse_rubric_rejects_anything_not_strict(content):
    with pytest.raises(ValueError):
        parse_rubric(content)


def test_judge_rubric_sends_one_image_and_returns_backend_record(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG fake")
    seen = []

    def transport(url, payload, timeout):
        seen.append((url, payload, timeout))
        return _response(_reply(_scores(3), "matches intent"))

    result = judge_rubric(SHOT, sheet, backends=BACKENDS, transport=transport)
    assert result["backend"] == "fake-a"
    assert result["prompt_version"] == RUBRIC_VERSION
    assert result["scores"] == _scores(3)
    assert result["total"] == 15
    assert result["max_total"] == 20
    assert result["reason"] == "matches intent"
    assert result["attempted_backends"] == ["fake-a"]
    assert result["errors"] == []
    assert len(seen) == 1
    payload = seen[0][1]
    content = payload["messages"][0]["content"]
    images = [part for part in content if part.get("type") == "image_url"]
    assert len(images) == 1
    assert len(images) <= 4


def test_judge_rubric_falls_back_on_parse_error_and_records_it(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG fake")
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        if url.startswith("http://fake-a"):
            return _response("oops not json")
        return _response(_reply(_scores(2), "fallback works"))

    result = judge_rubric(SHOT, sheet, backends=BACKENDS, transport=transport)
    assert result["backend"] == "fake-b"
    assert result["attempted_backends"] == ["fake-a", "fake-b"]
    assert len(result["errors"]) == 1 and result["errors"][0]["backend"] == "fake-a"
    assert len(calls) == 2


def test_judge_rubric_raises_qa_unavailable_when_all_backends_fail(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(b"\x89PNG fake")

    def transport(url, payload, timeout):
        return _response("nope")

    with pytest.raises(QaUnavailable) as excinfo:
        judge_rubric(SHOT, sheet, backends=BACKENDS, transport=transport)
    assert excinfo.value.backends == ["fake-a", "fake-b"]
