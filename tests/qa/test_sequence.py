"""Storyboard sequence continuity QA across adjacent stills (e18s02)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief
from minimax_movies.errors import QaError, QaUnavailable, StoryboardError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.qa.sequence import (
    REPORT_RELPATH,
    build_pair_prompt,
    parse_pair_result,
    run_sequence_qa,
)
from tests.conftest import tiny_png

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _movie_with_stills(tmp_path):
    movie = tmp_path / "movie"
    movie.mkdir(parents=True)
    brief = copy.deepcopy(load_brief(EXAMPLE))
    brief["story"]["shot_contracts"] = {
        "s01": {
            "characters": [{"name": "Pip", "count": 1}],
            "end_state": {"sprout": "dry", "droplet": "none"},
        },
        "s02": {
            "characters": [{"name": "Pip", "count": 1}],
            "start_state": {"sprout": "dry", "droplet": "none"},
        },
    }
    (movie / "brief.yaml").write_text(
        yaml.safe_dump(brief, sort_keys=False), encoding="utf-8"
    )
    plan = compile_plan(brief, load_question_bank(), check=False)
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    story = movie / "storyboard"
    story.mkdir()
    for shot in plan["shots"]:
        (story / f"{shot['id']}.png").write_bytes(tiny_png(32, 18))
    return movie, brief, plan


def _requirements_from_prompt(prompt: str) -> tuple[dict, list[str]]:
    start = prompt.index("INPUT JSON:\n") + len("INPUT JSON:\n")
    end = prompt.index("\n\nReply with STRICT JSON")
    data = json.loads(prompt[start:end])
    return data, data["requirements"]


def _passing_judge(images, prompt):
    data, requirements = _requirements_from_prompt(prompt)
    checks = [
        {"requirement": req, "result": "pass", "evidence": "visible in both stills"}
        for req in requirements
    ]
    return (
        json.dumps(
            {
                "from": data["from"],
                "to": data["to"],
                "checks": checks,
                "reason": "consistent",
            }
        ),
        "fake-judge",
    )


def test_pair_prompt_includes_character_lock_and_state_continuity(tmp_path):
    _movie, brief, plan = _movie_with_stills(tmp_path)
    prompt, requirements = build_pair_prompt(plan["shots"][0], plan["shots"][1], brief)
    assert any("Character Pip appears visually consistent" in req for req in requirements)
    assert any("humanoid arms and legs" in req for req in requirements)
    assert any("State continuity for 'sprout'" in req for req in requirements)
    assert any("State continuity for 'droplet'" in req for req in requirements)
    assert "sequence-qa-v1" in prompt
    assert "reply with strict json only" in prompt.lower()


def test_sequence_qa_passes_adjacent_pairs_and_writes_report(tmp_path):
    movie, _brief, plan = _movie_with_stills(tmp_path)
    report = run_sequence_qa(movie, judge=_passing_judge)
    assert report["status"] == "passed"
    assert report["prompt_version"] == "sequence-qa-v1"
    assert len(report["pairs"]) == len(plan["shots"]) - 1
    assert [p["verdict"] for p in report["pairs"]] == ["pass"] * 3
    assert report["failures"] == []
    assert report["backends"] == ["fake-judge"]
    saved = json.loads((movie / REPORT_RELPATH).read_text(encoding="utf-8"))
    assert saved["status"] == "passed" and len(saved["pairs"]) == 3
    assert all(len(p["checks"]) >= 3 for p in saved["pairs"])


def test_sequence_qa_fail_or_uncertain_fails_closed_and_records_report(tmp_path):
    movie, _brief, _plan = _movie_with_stills(tmp_path)

    def failing_judge(images, prompt):
        data, requirements = _requirements_from_prompt(prompt)
        checks = [
            {
                "requirement": req,
                "result": "fail" if index == 0 else "pass",
                "evidence": "two copies of Pip visible" if index == 0 else "ok",
            }
            for index, req in enumerate(requirements)
        ]
        return json.dumps({"from": data["from"], "to": data["to"], "checks": checks}), "fake"

    with pytest.raises(QaError) as exc:
        run_sequence_qa(movie, judge=failing_judge)
    assert "storyboard sequence QA failed" in str(exc.value)
    saved = json.loads((movie / REPORT_RELPATH).read_text(encoding="utf-8"))
    assert saved["status"] == "failed"
    assert any("two copies of Pip visible" in failure for failure in saved["failures"])

    def uncertain_judge(images, prompt):
        data, requirements = _requirements_from_prompt(prompt)
        checks = [
            {"requirement": req, "result": "uncertain" if index == 1 else "pass", "evidence": "unclear"}
            for index, req in enumerate(requirements)
        ]
        return json.dumps({"from": data["from"], "to": data["to"], "checks": checks}), "fake"

    movie2, _brief2, _plan2 = _movie_with_stills(tmp_path / "uncertain")
    report = run_sequence_qa(movie2, judge=uncertain_judge, raise_on_fail=False)
    assert report["status"] == "failed"
    assert any("uncertain" in failure for failure in report["failures"])


def test_sequence_qa_missing_still_and_malformed_response_fail_closed(tmp_path):
    movie, _brief, _plan = _movie_with_stills(tmp_path)
    (movie / "storyboard" / "s03.png").unlink()
    with pytest.raises(StoryboardError) as exc:
        run_sequence_qa(movie, judge=_passing_judge)
    assert "s03" in str(exc.value)

    movie2, _brief2, _plan2 = _movie_with_stills(tmp_path / "bad")
    def bad_json_judge(images, prompt):
        return "not json", "fake"

    with pytest.raises(QaError) as exc2:
        run_sequence_qa(movie2, judge=bad_json_judge)
    assert "invalid sequence judge response" in str(exc2.value)
    saved = json.loads((movie2 / REPORT_RELPATH).read_text(encoding="utf-8"))
    assert saved["status"] == "failed"

    def unavailable_judge(images, prompt):
        raise QaUnavailable(["local-deepseek-1214"], "offline")

    with pytest.raises(QaError) as exc3:
        run_sequence_qa(movie2, judge=unavailable_judge)
    assert "unavailable" in str(exc3.value)


def test_parse_pair_result_requires_every_requirement_once():
    requirements = ["A", "B"]
    good = json.dumps(
        {
            "from": "s01",
            "to": "s02",
            "checks": [
                {"requirement": "A", "result": "pass", "evidence": "visible"},
                {"requirement": "B", "result": "pass", "evidence": "visible"},
            ],
        }
    )
    parsed = parse_pair_result(good, "s01", "s02", requirements)
    assert parsed["verdict"] == "pass"
    missing = json.dumps({"from": "s01", "to": "s02", "checks": []})
    with pytest.raises(ValueError) as exc:
        parse_pair_result(missing, "s01", "s02", requirements)
    assert "missing checks" in str(exc.value)
