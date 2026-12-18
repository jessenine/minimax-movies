"""Long-form (>30 s) planning: 60 s / 8 shots deterministically (e12s01)."""

from __future__ import annotations

from pathlib import Path

from minimax_movies.brief import check_brief, load_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml

REPO = Path(__file__).resolve().parents[2]
LONG_BRIEF = REPO / "specs" / "benchmarks" / "h3-mini" / "briefs" / "long-winter-train.yaml"


def test_60_second_brief_passes_gate_and_plans_eight_shots():
    brief = load_brief(LONG_BRIEF)
    bank = load_question_bank()
    assert check_brief(brief, bank) == []
    plan = compile_plan(brief, bank)
    assert plan["total_duration_seconds"] == 60
    assert plan["format"]["target_runtime_seconds"] == 60
    assert len(plan["shots"]) == 8
    assert [s["id"] for s in plan["shots"]] == [f"s{i:02d}" for i in range(1, 9)]
    assert [s["duration_seconds"] for s in plan["shots"]] == [8, 8, 8, 8, 7, 7, 7, 7]
    assert all(s["duration_seconds"] <= brief["render"]["max_shot_seconds"] for s in plan["shots"])
    assert plan_yaml(plan) == plan_yaml(compile_plan(brief, bank))


def test_long_form_brief_uses_60_second_music_bed():
    brief = load_brief(LONG_BRIEF)
    assert brief["format"]["target_runtime_seconds"] == 60
    assert brief["sound"]["music"]["duration_seconds"] == 60
