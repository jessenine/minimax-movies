"""Live rubric smoke: score a real shot contact sheet through the vision backend chain."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minimax_movies.bench.rubric import DIMENSIONS, judge_rubric
from minimax_movies.vision import load_vision_backends

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[2]
MOVIE = REPO / "movies" / "tiny-robot-mars"


def test_live_rubric_scores_real_contact_sheet():
    plan_path = MOVIE / "plan.yaml"
    sheet = MOVIE / "shots" / "s01" / "qa-contact-sheet.png"
    if not plan_path.is_file() or not sheet.is_file():
        pytest.skip("tiny-robot-mars workspace with rendered shots not present")
    import yaml

    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    shot = plan["shots"][0]
    result = judge_rubric(shot, sheet, backends=load_vision_backends())
    assert result["backend"]
    assert result["prompt_version"] == "bench-rubric-v1"
    assert set(result["scores"].keys()) == set(DIMENSIONS)
    assert all(isinstance(v, int) and 0 <= v <= 4 for v in result["scores"].values())
    assert result["total"] == sum(result["scores"].values())
    assert 0 <= result["total"] <= result["max_total"] == 20
    assert isinstance(result["reason"], str) and result["reason"].strip()
    json.dumps(result)
