"""Evidence-based contract QA: blind observation then contract comparison (e14s01)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minimax_movies.contracts import contract_requirements
from minimax_movies.errors import QaUnavailable
from minimax_movies.qa import semantic
from tests.conftest import tiny_png


def _shot() -> dict:
    return {
        "id": "s02",
        "prompt": "a robot collects one drop at the condenser",
        "action": "Pip approaches the cracked condenser and catches one drop",
        "contract": {
            "characters": [{"name": "Pip", "count": 1, "appearance": "cream shell, one amber eye"}],
            "start_state": {"tank": "empty"},
            "required_events": ["Pip catches one drop in its trowel"],
            "end_state": {"trowel_water_drops": 1},
            "forbidden": ["additional robots", "potted plants"],
        },
    }


def _backends() -> list[dict]:
    return [
        {
            "name": "local-fake",
            "kind": "openai-compatible",
            "url": "http://fake/v1",
            "model": "fake-vision",
            "max_images_per_request": 4,
            "timeout_seconds": 10,
        }
    ]


OBSERVATION = {
    "characters": [{"description": "one cream-shell robot with one amber eye", "count": 1}],
    "objects": ["trowel", "single water drop"],
    "actions": ["0-2s Pip stands beside cracked pipe", "2-4s one drop lands in trowel"],
    "start_state": "tank empty, trowel dry",
    "end_state": "trowel holds one drop",
    "anomalies": [],
}


def _checks(requirements: list[str], result: str = "pass") -> list[dict]:
    return [
        {"requirement": req, "result": result, "evidence": "0-4s: visible in frames"}
        for req in requirements
    ]


def _openai(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


class Transport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, payload, timeout):
        self.calls.append((url, payload, timeout))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_contract_qa_runs_blind_observation_then_contract_compare(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(tiny_png())
    shot = _shot()
    reqs = contract_requirements(shot["contract"])
    transport = Transport(
        [_openai(json.dumps(OBSERVATION)), _openai(json.dumps({"shot_id": "s02", "checks": _checks(reqs), "reason": "all visible"}))]
    )
    verdict = semantic.judge_shot_contract(shot, sheet, backends=_backends(), transport=transport)
    assert verdict["verdict"] == "pass"
    assert verdict["backend"] == "local-fake"
    assert verdict["observation_backend"] == "local-fake"
    assert verdict["prompt_version"] == "qa-contract-v1"
    assert len(verdict["checks"]) == len(reqs)
    assert all(check["critical"] is True for check in verdict["checks"])
    assert len(transport.calls) == 2
    obs_text = transport.calls[0][1]["messages"][0]["content"][0]["text"]
    assert "Blind clip observation" in obs_text
    assert shot["prompt"] not in obs_text
    assert shot["action"] not in obs_text
    assert "additional robots" not in obs_text
    check_text = transport.calls[1][1]["messages"][0]["content"][0]["text"]
    assert "Semantic shot contract comparison" in check_text
    assert "additional robots" in check_text
    assert "Pip catches one drop" in check_text


@pytest.mark.parametrize("result", ["fail", "uncertain"])
def test_contract_qa_fails_on_failed_or_uncertain_check(tmp_path, result):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(tiny_png())
    shot = _shot()
    reqs = contract_requirements(shot["contract"])
    checks = _checks(reqs)
    checks[1]["result"] = result
    transport = Transport(
        [_openai(json.dumps(OBSERVATION)), _openai(json.dumps({"shot_id": "s02", "checks": checks, "reason": "problem"}))]
    )
    verdict = semantic.judge_shot_contract(shot, sheet, backends=_backends(), transport=transport)
    assert verdict["verdict"] == "fail"
    assert result in verdict["reason"]
    assert "problem" in verdict["reason"]


def test_contract_qa_falls_back_when_backend_returns_malformed_contract_json(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(tiny_png())
    shot = _shot()
    reqs = contract_requirements(shot["contract"])
    backends = _backends() + [{**_backends()[0], "name": "second-fake", "url": "http://fake2/v1"}]
    transport = Transport(
        [
            _openai(json.dumps(OBSERVATION)),
            _openai("not json"),
            _openai(json.dumps({"shot_id": "s02", "checks": _checks(reqs)})),
        ]
    )
    verdict = semantic.judge_shot_contract(shot, sheet, backends=backends, transport=transport)
    assert verdict["verdict"] == "pass"
    assert verdict["backend"] == "second-fake"
    assert verdict["attempted_backends"] == ["local-fake", "second-fake"]
    assert any(err["backend"] == "local-fake" for err in verdict["errors"])
    assert len(verdict["errors"]) == 1


def test_contract_qa_raises_qa_unavailable_when_all_backends_down(tmp_path):
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(tiny_png())
    def down(url, payload, timeout):
        raise RuntimeError("connection refused")
    with pytest.raises(QaUnavailable) as exc:
        semantic.judge_shot_contract(_shot(), sheet, backends=_backends(), transport=down)
    assert exc.value.backends == ["local-fake"]


def test_parsers_reject_missing_requirements_and_bad_observation():
    reqs = contract_requirements(_shot()["contract"])
    with pytest.raises(ValueError) as exc:
        semantic.parse_contract_result(
            json.dumps({"checks": [{"requirement": reqs[0], "result": "pass", "evidence": "0-1s"}]}),
            "s02",
            reqs,
        )
    assert "missing checks" in str(exc.value)
    with pytest.raises(ValueError):
        semantic.parse_observation(json.dumps({"characters": []}))
    with pytest.raises(ValueError):
        semantic.parse_observation("not json")
