"""The example brief compiles to a plan within its runtime and caps (e02s01 t04)."""

from pathlib import Path

from minimax_movies.brief import load_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def test_example_brief_compiles_within_runtime_and_caps():
    brief = load_brief(EXAMPLE)
    bank = load_question_bank()
    plan = compile_plan(brief, bank)
    shots = plan["shots"]
    assert len(shots) <= brief["deliverable"]["max_shots"]
    assert all(s["duration_seconds"] <= brief["render"]["max_shot_seconds"] for s in shots)
    assert abs(sum(s["duration_seconds"] for s in shots) - brief["format"]["target_runtime_seconds"]) <= 1
    assert plan["total_duration_seconds"] == brief["format"]["target_runtime_seconds"]
    # every shot has a non-empty prompt and known character references only
    known = {c["name"] for c in brief["characters"]}
    for shot in shots:
        assert shot["prompt"].strip()
        assert set(shot["references"]) <= known
