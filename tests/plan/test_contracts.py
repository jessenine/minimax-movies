"""Shot scene contracts in brief and plan (e14s01)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import check_brief, load_brief
from minimax_movies.contracts import contract_requirements, validate_shot_contract
from minimax_movies.errors import ContractError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import PlanError, compile_plan

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _brief() -> dict:
    return copy.deepcopy(load_brief(EXAMPLE))


def _contract() -> dict:
    return {
        "characters": [
            {"name": "Pip", "count": 1, "appearance": "chipped cream-white shell, one amber eye"}
        ],
        "start_state": {"tank": "empty", "trowel_water_drops": 0},
        "required_events": ["Pip approaches condenser", "One drop falls into trowel"],
        "end_state": {"trowel_water_drops": 1},
        "forbidden": ["additional robots", "potted plants", "human legs"],
    }


def test_compile_plan_attaches_validated_contract_to_matching_shot():
    brief = _brief()
    brief["story"]["shot_contracts"] = {"s02": _contract()}
    plan = compile_plan(brief, load_question_bank())
    assert "contract" in plan["shots"][1]
    contract = plan["shots"][1]["contract"]
    assert contract["characters"][0]["count"] == 1
    assert contract["forbidden"] == ["additional robots", "potted plants", "human legs"]
    assert "contract" not in plan["shots"][0]
    reqs = contract_requirements(contract)
    assert any("Exactly 1 Pip visible" in req for req in reqs)
    assert any("Start state: tank = empty" in req for req in reqs)
    assert any("Required event: One drop falls into trowel" in req for req in reqs)
    assert any("Forbidden: additional robots must not appear" in req for req in reqs)


def test_plan_rejects_contract_for_unknown_shot_and_invalid_contract():
    brief = _brief()
    brief["story"]["shot_contracts"] = {"s99": _contract()}
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, load_question_bank())
    assert "s99" in str(exc.value)

    bad = _contract()
    bad["forbidden"] = ["ok", ""]
    brief = _brief()
    brief["story"]["shot_contracts"] = {"s01": bad}
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, load_question_bank())
    assert "forbidden[1]" in str(exc.value)


def test_contract_validator_rejects_unknown_keys_bad_counts_and_empty_contract():
    with pytest.raises(ContractError) as exc:
        validate_shot_contract({"characters": [], "mystery": []}, "s01")
    assert "unknown key" in str(exc.value).lower()

    with pytest.raises(ContractError) as exc:
        validate_shot_contract({"characters": [{"name": "Pip", "count": -1}]}, "s01")
    assert "count" in str(exc.value)

    with pytest.raises(ContractError) as exc:
        validate_shot_contract({"characters": []}, "s01")
    assert "at least one" in str(exc.value)


def test_brief_check_accepts_contracts_and_reports_bad_keys():
    brief = _brief()
    brief["story"]["shot_contracts"] = {"s02": _contract()}
    assert check_brief(brief, load_question_bank()) == []

    brief["story"]["shot_contracts"] = {"bad": _contract()}
    gaps = check_brief(brief, load_question_bank())
    assert any("s01" in gap or "s\\d" in gap or "shot_contracts key" in gap for gap in gaps)

    brief = _brief()
    brief["story"]["shot_contracts"] = {"s02": {"characters": [], "start_state": {"x": []}}}
    gaps = check_brief(brief, load_question_bank())
    assert any("scalar" in gap for gap in gaps)
