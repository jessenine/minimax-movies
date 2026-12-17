"""Structured MiniMax H3 prompt grammar builder (e09s01 t01)."""

from __future__ import annotations

import copy

import yaml

from minimax_movies.shoot.h3_prompt import build_h3_prompt
from tests.shoot.conftest import capability_snapshot


def _shot(**overrides):
    shot = {
        "id": "s03",
        "order": 3,
        "scene": 2,
        "duration_seconds": 7,
        "action": "Pip carries the drop back while a dust storm rattles the glass.",
        "prompt": (
            "painterly 2.5D animation, soft brush texture, warm dust haze. "
            "Setting: an abandoned Mars greenhouse dome. Lighting: low golden-hour sun. "
            "Palette: rust reds and dusty ochre. Action: Pip carries the drop back. "
            "Character anchors: Pip: chipped cream-white shell, single round amber eye lens."
        ),
        "motion": "locked-off frames with slow push-ins and gentle handheld drift",
        "camera": "locked-off frames with slow push-ins and gentle handheld drift",
        "references": ["Pip"],
        "audio": {
            "dialogue": [{"speaker": "Pip", "line": "One more seed."}],
            "sfx": ["glass ticking"],
        },
        "engine": "minimax-h3-image-to-video",
        "width": 1280,
        "height": 704,
        "fps": 24,
        "seed": 1236,
    }
    shot.update(overrides)
    return shot


SOUND = {"ambience": "thin Martian wind", "sfx": ["wheel squeak"]}


def test_i2v_prompt_has_instruction_then_three_core_fields_in_order():
    prompt = build_h3_prompt(_shot(), engine="minimax-h3-image-to-video", sound=SOUND)
    lines = prompt.splitlines()
    assert lines[0] == (
        "For the target video, at 0.00 seconds into the target video, "
        "<Picture 1> (from [Shot 1]) is fully referenced."
    )
    assert lines[1] == ""
    assert prompt.index("integrated_multimodal_description:") < prompt.index(
        "overall_soundscape:"
    ) < prompt.index("non_diegetic_music:")


def test_integrated_field_carries_shot_prompt_camera_motion_and_anchors():
    shot = _shot()
    prompt = build_h3_prompt(shot, engine="minimax-h3-image-to-video", sound=SOUND)
    field = prompt.split("integrated_multimodal_description: ", 1)[1].split(
        "\n\noverall_soundscape:", 1
    )[0]
    assert field.startswith("[Shot 1] painterly 2.5D animation")
    assert "abandoned Mars greenhouse dome" in field
    assert "chipped cream-white shell" in field
    assert "locked-off frames with slow push-ins" in field
    assert "Pip carries the drop back" in field
    assert "no timestamp" not in field.lower()


def test_dialogue_is_tagged_as_diegetic_speech_with_speaker_id():
    prompt = build_h3_prompt(_shot(), engine="minimax-h3-image-to-video", sound=SOUND)
    field = prompt.split("overall_soundscape:", 1)[0]
    assert "Pip" in field
    assert "<d>[English] One more seed.</d>" in field
    assert "says" in field.lower()


def test_soundscape_combines_brief_ambience_and_shot_sfx():
    prompt = build_h3_prompt(_shot(), engine="minimax-h3-image-to-video", sound=SOUND)
    sound_field = prompt.split("overall_soundscape: ", 1)[1].split(
        "\n\nnon_diegetic_music:", 1
    )[0]
    assert "thin Martian wind" in sound_field
    assert "glass ticking" in sound_field


def test_soundscape_is_na_when_brief_has_no_sound_and_no_sfx():
    prompt = build_h3_prompt(
        _shot(audio={"dialogue": [], "sfx": []}),
        engine="minimax-h3-image-to-video",
        sound={},
    )
    assert "overall_soundscape: N/A" in prompt
    assert "non_diegetic_music: N/A" in prompt
    assert "<d>" not in prompt


def test_r2v_prompt_has_no_picture1_instruction_line():
    prompt = build_h3_prompt(
        _shot(engine="minimax-h3-reference-to-video"),
        engine="minimax-h3-reference-to-video",
        sound=SOUND,
    )
    assert prompt.startswith("integrated_multimodal_description:")
    assert "<Picture 1> (from [Shot 1]) is fully referenced" not in prompt
    assert "non_diegetic_music: N/A" in prompt


def test_prompt_is_deterministic():
    shot = _shot()
    a = build_h3_prompt(copy.deepcopy(shot), engine="minimax-h3-image-to-video", sound=SOUND)
    b = build_h3_prompt(copy.deepcopy(shot), engine="minimax-h3-image-to-video", sound=SOUND)
    assert a == b


def test_graph_uses_structured_prompt_not_raw_plan_prompt(movie_dir):
    from minimax_movies.comfy.workers import load_workers_config
    from minimax_movies.shoot.h3_graph import build_h3_graph

    shot = yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))["shots"][2]
    cfg = load_workers_config()
    graph = build_h3_graph(
        shot,
        "s03.png",
        capability_snapshot(),
        cfg.render_defaults,
        sound={"ambience": "thin Martian wind", "sfx": []},
    )
    by_class = {}
    for node in graph.values():
        by_class.setdefault(node["class_type"], []).append(node)
    prompt = by_class["MiniMaxH3ImageToVideo"][0]["inputs"]["prompt"]
    assert prompt != shot["prompt"]
    assert "integrated_multimodal_description: [Shot 1]" in prompt
    assert "overall_soundscape: thin Martian wind" in prompt
    assert "non_diegetic_music: N/A" in prompt
