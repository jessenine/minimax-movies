"""Brief-to-shot compiler: shot model, prompts, references, audio mapping (e02s01 t01)."""

import copy
import re
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import PlanError, compile_plan

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

REQUIRED_SHOT_FIELDS = [
    "id",
    "order",
    "scene",
    "duration_seconds",
    "prompt",
    "motion",
    "camera",
    "references",
    "audio",
    "music_cue",
    "engine",
    "width",
    "height",
    "fps",
    "seed",
]


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


@pytest.fixture()
def brief():
    return copy.deepcopy(load_brief(EXAMPLE))


def test_plan_top_level_and_shot_shape(brief, bank):
    plan = compile_plan(brief, bank)
    assert plan["schema_version"] == 1
    assert plan["title"] == "The Last Garden"
    assert plan["engine"] == "minimax-h3-image-to-video"
    assert plan["total_duration_seconds"] == 30
    assert plan["format"]["aspect_ratio"] == "16:9"
    assert plan["format"]["resolution"] == "1280x704"
    assert plan["format"]["delivery_resolution"] == "1280x720"
    assert plan["format"]["requested_resolution"] == "1280x720"
    assert plan["format"]["fps"] == 24
    assert len(plan["brief_digest"]) == 64
    shots = plan["shots"]
    assert len(shots) == 4
    assert [s["id"] for s in shots] == ["s01", "s02", "s03", "s04"]
    assert [s["order"] for s in shots] == [1, 2, 3, 4]
    for shot in shots:
        for field in REQUIRED_SHOT_FIELDS:
            assert field in shot, f"{shot['id']} missing {field}"
        assert shot["engine"] == brief["render"]["engine"]
        assert shot["width"] == 1280 and shot["height"] == 704
        assert shot["width"] % 32 == 0 and shot["height"] == 22 * 32
        assert shot["fps"] == 24
        assert shot["music_cue"] == "main-theme"
        assert isinstance(shot["audio"], dict)
        assert "dialogue" in shot["audio"] and "sfx" in shot["audio"]


def test_plan_snaps_dimensions_down_to_the_minimax_h3_32px_grid(brief, bank):
    brief["format"]["resolution"] = "720x1280"
    brief["format"]["aspect_ratio"] = "9:16"
    plan = compile_plan(brief, bank)
    assert plan["format"]["requested_resolution"] == "720x1280"
    assert plan["format"]["resolution"] == "704x1280"
    assert plan["format"]["delivery_resolution"] == "720x1280"
    for shot in plan["shots"]:
        assert shot["width"] % 32 == 0 and shot["height"] % 32 == 0
        assert shot["width"] <= 720 and shot["height"] <= 1280


def test_plan_keeps_grid_aligned_resolution_unchanged(brief, bank):
    brief["format"]["resolution"] = "1024x576"
    plan = compile_plan(brief, bank)
    assert plan["format"]["resolution"] == "1024x576"
    assert plan["format"]["delivery_resolution"] == "1024x576"
    assert plan["format"]["requested_resolution"] == "1024x576"
    for shot in plan["shots"]:
        assert shot["width"] == 1024 and shot["height"] == 576


def test_durations_sum_within_one_second_and_respect_caps(brief, bank):
    plan = compile_plan(brief, bank)
    shots = plan["shots"]
    total = sum(s["duration_seconds"] for s in shots)
    assert abs(total - brief["format"]["target_runtime_seconds"]) <= 1
    assert total == plan["total_duration_seconds"]
    assert all(s["duration_seconds"] <= brief["render"]["max_shot_seconds"] for s in shots)
    assert len(shots) <= brief["deliverable"]["max_shots"]
    assert all(s["duration_seconds"] >= 1 for s in shots)


def test_prompt_has_look_action_and_character_anchors(brief, bank):
    plan = compile_plan(brief, bank)
    for shot in plan["shots"]:
        prompt = shot["prompt"]
        assert brief["look"]["style"] in prompt
        assert brief["look"]["setting"] in prompt
        assert shot["action"] in prompt
        for anchor in brief["characters"][0]["appearance_anchors"]:
            assert anchor in prompt
        assert brief["look"]["camera_language"] in shot["motion"]


def test_references_are_known_characters(brief, bank):
    plan = compile_plan(brief, bank)
    assert all(shot["references"] == ["Pip"] for shot in plan["shots"])


def test_seeds_are_derived_from_base_seed(brief, bank):
    plan = compile_plan(brief, bank)
    assert [s["seed"] for s in plan["shots"]] == [1234, 1235, 1236, 1237]


def test_beats_map_to_scenes_in_order(brief, bank):
    plan = compile_plan(brief, bank)
    scenes = [s["scene"] for s in plan["shots"]]
    assert scenes == sorted(scenes)
    assert scenes[0] == 1 and scenes[-1] == 3


def test_dialogue_lands_on_the_matching_shot(brief, bank):
    plan = compile_plan(brief, bank)
    with_dialogue = [s for s in plan["shots"] if s["audio"]["dialogue"]]
    assert len(with_dialogue) == 1
    shot = with_dialogue[0]
    assert shot["audio"]["dialogue"] == [{"speaker": "Pip", "line": "One more seed."}]
    assert "sprout" in shot["action"].lower()


def test_sfx_attached_exactly_once(brief, bank):
    plan = compile_plan(brief, bank)
    found = [sfx for shot in plan["shots"] for sfx in shot["audio"]["sfx"]]
    assert sorted(found) == sorted(brief["sound"]["sfx"])
    assert len(found) == len(set(found))


def test_unknown_character_reference_raises_naming_shot(brief, bank):
    brief["story"]["beats"]["ending"] = (
        brief["story"]["beats"]["ending"].strip() + " Then @Ghost appears in the doorway."
    )
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, bank, check=False)
    message = str(exc.value)
    assert "Ghost" in message
    assert re.search(r"shot s\d+", message)


def test_empty_prompt_raises_naming_shot(brief, bank):
    brief["look"]["style"] = ""
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, bank, check=False)
    message = str(exc.value)
    assert "empty prompt" in message.lower()
    assert re.search(r"shot s\d+", message)


def test_unknown_dialogue_speaker_raises_naming_shot(brief, bank):
    brief["words"]["dialogue"] = [{"speaker": "Nobody", "line": "Hello.", "shot_hint": "wakes"}]
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, bank, check=False)
    assert "Nobody" in str(exc.value)
    assert re.search(r"shot s\d+", str(exc.value))


def test_max_shots_conflict_with_runtime_raises(brief, bank):
    brief["deliverable"]["max_shots"] = 2
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, bank)
    message = str(exc.value)
    assert "cannot fit" in message
    assert "30" in message


def test_duration_distribution_variants(brief, bank):
    brief["format"]["target_runtime_seconds"] = 18
    brief["deliverable"]["max_shots"] = 4
    plan = compile_plan(brief, bank)
    assert [s["duration_seconds"] for s in plan["shots"]] == [6, 6, 6]

    brief["format"]["target_runtime_seconds"] = 25
    brief["deliverable"]["max_shots"] = 4
    plan = compile_plan(brief, bank)
    assert [s["duration_seconds"] for s in plan["shots"]] == [7, 6, 6, 6]
    assert sum(s["duration_seconds"] for s in plan["shots"]) == 25


def test_compiler_refuses_gapped_brief_by_default(brief, bank):
    brief["confirmation"]["confirmed_by_user"] = False
    with pytest.raises(PlanError) as exc:
        compile_plan(brief, bank)
    assert "confirmation.confirmed_by_user" in str(exc.value)
