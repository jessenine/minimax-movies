"""Determinism and brief digest of the plan compiler (e02s01 t02)."""

import copy
from pathlib import Path

import pytest

from minimax_movies.brief import brief_digest, load_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


@pytest.fixture()
def brief():
    return copy.deepcopy(load_brief(EXAMPLE))


def test_compile_twice_is_byte_identical(brief, bank):
    a = plan_yaml(compile_plan(brief, bank))
    b = plan_yaml(compile_plan(copy.deepcopy(brief), bank))
    assert a == b
    assert a.encode("utf-8") == b.encode("utf-8")


def test_plan_records_brief_digest(brief, bank):
    plan = compile_plan(brief, bank)
    assert plan["brief_digest"] == brief_digest(brief)


def test_changing_brief_changes_digest_and_plan(brief, bank):
    base = compile_plan(brief, bank)
    changed = copy.deepcopy(brief)
    changed["render"]["seed"] = 500
    other = compile_plan(changed, bank)
    assert other["brief_digest"] != base["brief_digest"]
    assert [s["seed"] for s in other["shots"]] == [500, 501, 502, 503]
    assert plan_yaml(other) != plan_yaml(base)


def test_plan_ordering_is_stable_and_readable(brief, bank):
    text = plan_yaml(compile_plan(brief, bank))
    assert text.startswith("schema_version: 1\n")
    for key in ["brief_digest:", "total_duration_seconds: 30", "shots:", "engine:"]:
        assert key in text
    # shot ids appear in order
    positions = [text.index(f"id: s0{i}") for i in range(1, 5)]
    assert positions == sorted(positions)


def test_digest_is_key_order_independent():
    a = {"schema_version": 1, "movie": {"title": "X", "slug": "x"}}
    b = {"movie": {"slug": "x", "title": "X"}, "schema_version": 1}
    assert brief_digest(a) == brief_digest(b)
