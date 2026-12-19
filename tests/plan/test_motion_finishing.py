"""Motion contracts, emotional curve and finishing config in brief/plan."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import check_brief, load_brief
from minimax_movies.errors import ContractError, FinishingError
from minimax_movies.finishing import finishing_filter, validate_finishing_config
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.motion import motion_contract_clause, validate_motion_contract
from minimax_movies.plan.compiler import PlanError, compile_plan
from minimax_movies.storyboard.stills import build_still_prompt

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _brief() -> dict:
    return copy.deepcopy(load_brief(EXAMPLE))


def _motion() -> dict:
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
            {"name": "boomerang", "preserve_geometry": True},
        ],
    }


def test_motion_contract_validates_and_builds_prompt_clause():
    contract = validate_motion_contract(_motion(), "s01")
    clause = motion_contract_clause(contract)
    assert "rigid_head_hand_puppet" in clause
    assert "rigid painted closed-lip surface" in clause
    assert "eyes remain fixed and open" in clause
    assert "whole-body pivot is allowed" in clause
    assert "6.5" in clause and "1.5" in clause
    assert "sign_text: allowed none" in clause and "preserve text" in clause
    with pytest.raises(ContractError) as exc:
        validate_motion_contract({"motion_constraints": {"mouth": False}}, "s01")
    assert "unknown key" in str(exc.value)
    with pytest.raises(ContractError) as exc:
        validate_motion_contract({"ending": {"motion_stop_seconds": 0}}, "s01")
    assert "motion_stop_seconds" in str(exc.value)
    with pytest.raises(ContractError):
        validate_motion_contract({"regions": [{"name": "x", "deformation": "melt"}]}, "s01")


def test_brief_and_plan_attach_motion_contract_and_prompt_constraints():
    brief = _brief()
    brief["story"]["motion_contracts"] = {"s02": _motion()}
    brief["story"]["emotional_curve"] = [
        {"seconds": 0, "cheerfulness": 0.9, "unease": 0.05},
        {"seconds": 4, "cheerfulness": 0.5, "unease": 0.4},
        {"seconds": 8, "cheerfulness": 0.0, "unease": 1.0},
    ]
    brief["render"]["finishing"] = {
        "saturation": 0.87,
        "freeze": {"at_seconds": 6.5, "hold_seconds": 1.5},
    }
    brief["render"]["qa_gates"] = ["reference", "motion", "emotion", "voice"]
    assert check_brief(brief, load_question_bank()) == []
    plan = compile_plan(brief, load_question_bank())
    shot = plan["shots"][1]
    assert shot["motion_contract"]["character_type"] == "rigid_head_hand_puppet"
    assert "rigid painted closed-lip surface" in shot["prompt"]
    assert "rigid painted closed-lip surface" in shot["motion"]
    assert plan["emotional_curve"][1]["seconds"] == 4
    assert plan["finishing"]["freeze"]["at_seconds"] == 6.5
    assert plan["qa_gates"] == ["reference", "motion", "emotion", "voice"]
    positive, _negative = build_still_prompt(shot, brief)
    assert "rigid painted closed-lip surface" in positive


def test_brief_and_plan_reject_bad_motion_curve_and_finishing():
    brief = _brief()
    brief["story"]["motion_contracts"] = {"s02": {"ending": {"motion_stop_seconds": -1}}}
    assert any("motion_stop_seconds" in gap for gap in check_brief(brief, load_question_bank()))
    brief = _brief()
    brief["story"]["motion_contracts"] = {"s99": _motion()}
    with pytest.raises(PlanError):
        compile_plan(brief, load_question_bank())

    brief = _brief()
    brief["story"]["emotional_curve"] = [{"seconds": 0, "cheerfulness": 0.5, "unease": 0.5}]
    assert any("emotional_curve" in gap for gap in check_brief(brief, load_question_bank()))

    brief = _brief()
    brief["render"]["finishing"] = {"saturation": 5}
    assert any("saturation" in gap for gap in check_brief(brief, load_question_bank()))
    with pytest.raises(FinishingError):
        validate_finishing_config({"camera_push": {"start_scale": 2, "end_scale": 1}})


def test_finishing_filter_builds_deterministic_vintage_camera_and_freeze_chain():
    cfg = validate_finishing_config(
        {
            "preset": "vintage-1970s-tv",
            "detail_resolution": "640x480",
            "chroma_softness": 0.35,
            "saturation": 0.87,
            "contrast": 0.94,
            "black_level": 0.02,
            "horizontal_chroma_offset": 1,
            "luminance_noise": 0.015,
            "temporal_instability": 0.05,
            "vignette": 0.25,
            "camera_push": {"enabled": True, "start_scale": 1.0, "end_scale": 1.18, "duration_seconds": 6.5},
            "freeze": {"at_seconds": 6.5, "hold_seconds": 1.5},
        }
    )
    chain = finishing_filter(cfg, 1280, 720, 8.0)
    assert chain.startswith("scale=640:480:flags=bicubic,scale=1280:720")
    assert "eq=saturation=0.870:contrast=0.940:brightness=0.020" in chain
    assert "rgbashift=rh=1:bh=-1" in chain
    assert "gblur=sigma=0.350" in chain
    assert "noise=alls=" in chain and "allf=t+u" in chain
    assert "vignette=" in chain
    assert "crop=w='iw/(1.0000+(0.1800)*min(t/6.500,1))'" in chain
    assert "trim=start=0:end=6.500" in chain
    assert "tpad=stop_mode=clone:stop_duration=1.500" in chain
    assert finishing_filter({}, 1280, 720, 8.0) == ""
