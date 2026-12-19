"""Reference-versus-output, motion-contract and emotional-progression QA."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minimax_movies.errors import QaError
from minimax_movies.qa import emotion, motion, reference
from minimax_movies.qa.motion import motion_requirements
from tests.conftest import tiny_png

CATEGORIES = reference.CATEGORIES


def _backends():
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


def _reply(content: str):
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


def _fake_extract(clip, seconds, out, *, ffmpeg_bin="ffmpeg", run=None):
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_bytes(tiny_png())
    return Path(out)


def _movie(tmp_path: Path) -> Path:
    movie = tmp_path / "movie"
    (movie / "shots" / "s01").mkdir(parents=True)
    (movie / "sources").mkdir(parents=True)
    (movie / "shots" / "s01" / "clip.mp4").write_bytes(b"clip")
    (movie / "sources" / "ref.png").write_bytes(tiny_png())
    (movie / "sources" / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "movie": "movie",
                "sources": [
                    {
                        "id": "src-001",
                        "role": "character_ref",
                        "character": "Lady Elaine Fairchilde",
                        "local": "sources/ref.png",
                        "kind": "image",
                        "status": "ingested",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return movie


def _shot() -> dict:
    return {
        "id": "s01",
        "duration_seconds": 8.0,
        "references": ["Lady Elaine Fairchilde"],
        "action": "puppet greets viewer and stops moving",
        "prompt": "vintage hand puppet",
    }


def _motion_contract() -> dict:
    return {
        "character_type": "rigid_head_hand_puppet",
        "motion_constraints": {
            "mouth_articulation": False,
            "independent_eye_movement": False,
            "facial_expression_changes": False,
            "blinking": False,
            "whole_body_pivot": True,
            "head_rotation": True,
            "soft_fabric_deformation": True,
        },
        "ending": {"motion_stop_seconds": 6.5, "hold_seconds": 1.5},
        "regions": [
            {"name": "painted_face", "allowed_motion": ["rigid_rotation"], "deformation": "forbidden"},
            {"name": "sign_text", "preserve_text": True},
        ],
    }


def _reference_reply(verdict="pass", score=9, discrepancies=None):
    return _reply(
        json.dumps(
            {
                "verdict": verdict,
                "scores": {cat: score for cat in CATEGORIES},
                "discrepancies": discrepancies or [],
                "reason": "reference comparison complete",
            }
        )
    )


def test_reference_qa_runs_with_reference_and_generated_contact_sheets(tmp_path):
    movie = _movie(tmp_path)
    transport = Transport(
        [
            _reference_reply(
                discrepancies=[
                    {
                        "category": "facial_geometry",
                        "timestamp": "2.8-4.5s",
                        "evidence": "nose is shorter than the reference profile",
                    }
                ]
            )
        ]
    )
    report = reference.run_reference_qa(
        movie,
        _shot(),
        movie / "shots" / "s01" / "clip.mp4",
        backends=_backends(),
        transport=transport,
        min_score=6.0,
        extract_fn=_fake_extract,
    )
    assert report["status"] == "passed"
    assert report["provider"] == "reference-qa-v1"
    assert report["discrepancies"][0]["timestamp"] == "2.8-4.5s"
    assert set(report["scores"]) == set(CATEGORIES)
    assert len(transport.calls) == 1
    payload = transport.calls[0][1]
    content = payload["messages"][0]["content"]
    images = [part for part in content if part.get("type") == "image_url"]
    assert len(images) == 2  # reference sheet + generated sheet
    prompt = next(part["text"] for part in content if part.get("type") == "text")
    assert "Reference-versus-output visual QA" in prompt
    assert "timestamp" in prompt.lower()
    saved = json.loads((movie / "shots" / "s01" / "reference_qa.json").read_text())
    assert saved["status"] == "passed"


def test_reference_qa_fails_low_score_and_requires_evidence():
    with pytest.raises(ValueError) as exc:
        reference.parse_reference_result(
            json.dumps(
                {
                    "verdict": "pass",
                    "scores": {cat: 8 for cat in CATEGORIES},
                    "discrepancies": [{"category": "facial_geometry", "evidence": "short nose"}],
                    "reason": "x",
                }
            ),
            "s01",
        )
    assert "timestamp" in str(exc.value)
    parsed = reference.parse_reference_result(
        json.dumps(
            {
                "verdict": "pass",
                "scores": {cat: (2 if cat == "facial_geometry" else 8) for cat in CATEGORIES},
                "discrepancies": [],
                "reason": "likeness weak",
            }
        ),
        "s01",
    )
    evaluated = reference.evaluate_reference_result(parsed, min_score=6.0)
    assert evaluated["status"] == "failed"
    assert any("facial_geometry" in f for f in evaluated["failures"])


def _motion_reqs(shot: dict) -> list[str]:
    return motion_requirements(shot["motion_contract"])


def _motion_reply(shot: dict, result="pass"):
    reqs = _motion_reqs(shot)
    return _reply(
        json.dumps(
            {
                "verdict": result,
                "checks": [
                    {
                        "requirement": req,
                        "result": result,
                        "timestamp": "6.5-7.8s",
                        "evidence": "frame shows the drawn constraint status",
                    }
                    for req in reqs
                ],
                "reason": "motion check",
            }
        )
    )


def test_motion_qa_passes_and_fails_closed_on_contract_violation(tmp_path):
    movie = _movie(tmp_path)
    shot = {**_shot(), "motion_contract": _motion_contract()}
    transport = Transport([_motion_reply(shot, "pass")])
    report = motion.run_motion_qa(
        movie,
        shot,
        movie / "shots" / "s01" / "clip.mp4",
        backends=_backends(),
        transport=transport,
        extract_fn=_fake_extract,
    )
    assert report["status"] == "passed"
    assert report["provider"] == "motion-qa-v1"
    assert len(report["checks"]) == len(motion_requirements(shot["motion_contract"]))
    saved = json.loads((movie / "shots" / "s01" / "motion_qa.json").read_text())
    assert saved["status"] == "passed"

    failing = Transport([_motion_reply(shot, "fail")])
    with pytest.raises(QaError) as exc:
        motion.run_motion_qa(
            movie,
            shot,
            movie / "shots" / "s01" / "clip.mp4",
            backends=_backends(),
            transport=failing,
            extract_fn=_fake_extract,
        )
    assert "motion QA failed" in str(exc.value)
    saved = json.loads((movie / "shots" / "s01" / "motion_qa.json").read_text())
    assert saved["status"] == "failed"


def test_motion_qa_rejects_missing_check_and_missing_contract():
    shot = {**_shot(), "motion_contract": _motion_contract()}
    reqs = motion_requirements(shot["motion_contract"])
    content = json.dumps(
        {
            "verdict": "pass",
            "checks": [
                {"requirement": req, "result": "pass", "timestamp": "1s", "evidence": "ok"}
                for req in reqs[:-1]
            ],
            "reason": "x",
        }
    )
    with pytest.raises(ValueError) as exc:
        motion.parse_motion_result(content, "s01", reqs)
    assert "missing requirements" in str(exc.value)
    with pytest.raises(QaError):
        motion.run_motion_qa(Path("."), _shot(), Path("clip.mp4"), write_report=False)


def test_emotion_qa_blind_windows_and_target_comparison(tmp_path):
    movie = _movie(tmp_path)
    shot = _shot()
    plan = {
        "emotional_curve": [
            {"seconds": 0, "cheerfulness": 0.9, "unease": 0.05},
            {"seconds": 4, "cheerfulness": 0.5, "unease": 0.4},
            {"seconds": 8, "cheerfulness": 0.0, "unease": 1.0},
        ]
    }
    windows = emotion.emotion_windows(plan["emotional_curve"], 8.0)
    observed = {
        "windows": [
            {"seconds": 0, "end_seconds": 4, "description": "cheerful", "cheerfulness": 0.7, "unease": 0.225},
            {"seconds": 4, "end_seconds": 8, "description": "uneasy", "cheerfulness": 0.25, "unease": 0.7},
        ],
        "reason": "tone shifts from cheerful to uneasy",
    }
    transport = Transport([_reply(json.dumps(observed))])
    report = emotion.run_emotion_qa(
        movie,
        shot,
        movie / "shots" / "s01" / "clip.mp4",
        plan,
        backends=_backends(),
        transport=transport,
        tolerance=0.1,
        extract_fn=_fake_extract,
    )
    assert report["status"] == "passed"
    assert report["provider"] == "emotion-qa-v1"
    content = transport.calls[0][1]["messages"][0]["content"]
    prompt = next(part["text"] for part in content if "text" in part)
    assert "WITHOUT assuming an intended story or target curve" in prompt
    assert "0.9" not in prompt and "0.05" not in prompt
    assert len(report["comparisons"]) == 2

    bad = {
        "windows": [
            {"seconds": 0, "end_seconds": 4, "description": "creepy already", "cheerfulness": 0.1, "unease": 0.9},
            {"seconds": 4, "end_seconds": 8, "description": "flat", "cheerfulness": 0.1, "unease": 0.1},
        ],
        "reason": "already unsettling at start",
    }
    with pytest.raises(QaError) as exc:
        emotion.run_emotion_qa(
            movie,
            shot,
            movie / "shots" / "s01" / "clip.mp4",
            plan,
            backends=_backends(),
            transport=Transport([_reply(json.dumps(bad))]),
            tolerance=0.2,
            extract_fn=_fake_extract,
        )
    assert "emotion QA failed" in str(exc.value)
    saved = json.loads((movie / "shots" / "s01" / "emotion_qa.json").read_text())
    assert saved["status"] == "failed"
