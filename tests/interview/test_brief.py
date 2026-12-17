"""Unit tests for the brief schema, dotted access, gap report and digest (e01s01 t02)."""

import copy
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import (
    SCHEMA_VERSION,
    BriefError,
    brief_digest,
    check_brief,
    get_path,
    load_brief,
    new_brief,
    parse_slot_value,
    set_path,
    write_brief,
)
from minimax_movies.interview.question_bank import load_question_bank

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"
TEMPLATE = REPO / "specs" / "templates" / "brief.template.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


@pytest.fixture()
def example():
    return load_brief(EXAMPLE)


def test_schema_version_constant():
    assert SCHEMA_VERSION == 1


def test_new_brief_is_valid_yaml_skeleton(bank):
    b = new_brief(bank)
    assert b["schema_version"] == 1
    assert b["confirmation"]["confirmed_by_user"] is False
    assert b["characters"] == []


def test_load_and_write_roundtrip(tmp_path, example):
    p = tmp_path / "brief.yaml"
    write_brief(p, example)
    again = load_brief(p)
    assert again == example


def test_set_and_get_nested_dotted_paths(bank):
    b = new_brief(bank)
    set_path(b, "format.aspect_ratio", "16:9")
    assert get_path(b, "format.aspect_ratio") == "16:9"
    set_path(b, "story.beats.beginning", "A robot wakes up.")
    assert get_path(b, "story.beats.beginning") == "A robot wakes up."
    set_path(b, "characters[0].appearance_anchors", ["amber eye lens", "red wheel"])
    assert b["characters"][0]["appearance_anchors"] == ["amber eye lens", "red wheel"]
    assert get_path(b, "characters[0].appearance_anchors") == ["amber eye lens", "red wheel"]


def test_get_path_missing_returns_none(bank):
    b = new_brief(bank)
    assert get_path(b, "movie.title") is None
    assert get_path(b, "characters[2].name") is None


def test_set_path_rejects_unknown_key(bank):
    b = new_brief(bank)
    with pytest.raises(BriefError) as exc:
        set_path(b, "story.vibes", "good")
    assert "story.vibes" in str(exc.value)


def test_set_path_rejects_out_of_range_index(bank):
    b = new_brief(bank)
    with pytest.raises(BriefError):
        set_path(b, "characters[1].appearance_anchors", ["x"])


def test_example_brief_passes_gate(bank, example):
    assert check_brief(example, bank) == []


def test_blank_template_lists_every_missing_required_slot(bank):
    b = load_brief(TEMPLATE)
    gaps = check_brief(b, bank)
    text = "\n".join(gaps)
    for key in [
        "movie.logline",
        "movie.title",
        "story.genre",
        "story.tone",
        "story.beats.beginning",
        "story.beats.middle",
        "story.beats.ending",
        "format.aspect_ratio",
        "format.resolution",
        "format.target_runtime_seconds",
        "look.style",
        "look.setting",
        "characters",
        "sound.music.enabled",
        "deliverable.kind",
        "deliverable.quality_mode",
        "render.engine",
        "confirmation.confirmed_by_user",
    ]:
        assert key in text, f"gap report does not name {key}"


def test_unconfirmed_brief_fails(bank, example):
    b = copy.deepcopy(example)
    b["confirmation"]["confirmed_by_user"] = False
    gaps = check_brief(b, bank)
    assert any("confirmation.confirmed_by_user" in g for g in gaps)


def test_confirmed_without_date_fails(bank, example):
    b = copy.deepcopy(example)
    b["confirmation"]["confirmed_at"] = None
    gaps = check_brief(b, bank)
    assert any("confirmation.confirmed_at" in g for g in gaps)


def test_wrong_schema_version_fails(bank, example):
    b = copy.deepcopy(example)
    b["schema_version"] = 2
    gaps = check_brief(b, bank)
    assert any("schema_version" in g for g in gaps)


def test_unknown_key_is_rejected(bank, example):
    b = copy.deepcopy(example)
    b["look"]["bogus_field"] = "x"
    gaps = check_brief(b, bank)
    assert any("unknown key: look.bogus_field" in g for g in gaps)


def test_unknown_top_level_key_is_rejected(bank, example):
    b = copy.deepcopy(example)
    b["soundtrack"] = {}
    gaps = check_brief(b, bank)
    assert any("unknown key: soundtrack" in g for g in gaps)


def test_invalid_choice_is_rejected(bank, example):
    b = copy.deepcopy(example)
    b["format"]["aspect_ratio"] = "3:2"
    gaps = check_brief(b, bank)
    assert any("format.aspect_ratio" in g and "3:2" in g for g in gaps)


def test_out_of_range_int_is_rejected(bank, example):
    b = copy.deepcopy(example)
    b["format"]["target_runtime_seconds"] = 2
    gaps = check_brief(b, bank)
    assert any("format.target_runtime_seconds" in g for g in gaps)


def test_wrong_value_type_is_rejected(bank, example):
    b = copy.deepcopy(example)
    b["format"]["fps"] = "fast"
    gaps = check_brief(b, bank)
    assert any("format.fps" in g for g in gaps)


def test_per_character_required_anchors(bank, example):
    b = copy.deepcopy(example)
    b["characters"][0]["appearance_anchors"] = []
    gaps = check_brief(b, bank)
    assert any("appearance_anchors" in g for g in gaps)


def test_unresolved_source_blocks_gate(bank, example):
    b = copy.deepcopy(example)
    b["sources"] = [
        {
            "id": "src-001",
            "role": "character_ref",
            "character": "Pip",
            "origin": "C:/nope/pip.png",
            "kind": "image",
            "status": "unresolved",
            "reason": "file not found",
        }
    ]
    gaps = check_brief(b, bank)
    assert any("src-001" in g for g in gaps)


def test_dropped_source_does_not_block(bank, example):
    b = copy.deepcopy(example)
    b["sources"] = [
        {
            "id": "src-001",
            "role": "character_ref",
            "character": "Pip",
            "origin": "C:/nope/pip.png",
            "kind": "image",
            "status": "dropped",
            "reason": "user dropped it",
        }
    ]
    assert check_brief(b, bank) == []


def test_digest_is_stable_and_changes_with_content(example):
    a = brief_digest(example)
    assert a == brief_digest(copy.deepcopy(example))
    assert len(a) == 64
    changed = copy.deepcopy(example)
    changed["movie"]["title"] = "Another Title"
    assert brief_digest(changed) != a


def test_digest_ignores_key_order():
    a = {"schema_version": 1, "movie": {"title": "A", "slug": "a"}}
    b = {"movie": {"slug": "a", "title": "A"}, "schema_version": 1}
    assert brief_digest(a) == brief_digest(b)


def test_parse_slot_value_coercions(bank):
    assert parse_slot_value(bank.by_id["sound.music.enabled"], "yes") is True
    assert parse_slot_value(bank.by_id["sound.music.enabled"], "false") is False
    assert parse_slot_value(bank.by_id["format.fps"], "24") == 24
    assert parse_slot_value(bank.by_id["look.references"], '["a", "b"]') == ["a", "b"]
    assert parse_slot_value(bank.by_id["look.references"], "a, b") == ["a", "b"]
    assert parse_slot_value(bank.by_id["deliverable.max_shots"], "4") == 4


def test_parse_slot_value_rejects_bad_values(bank):
    with pytest.raises(BriefError):
        parse_slot_value(bank.by_id["format.aspect_ratio"], "3:2")
    with pytest.raises(BriefError):
        parse_slot_value(bank.by_id["format.target_runtime_seconds"], "2")
    with pytest.raises(BriefError):
        parse_slot_value(bank.by_id["format.fps"], "fast")
    with pytest.raises(BriefError):
        parse_slot_value(bank.by_id["format.aspect_ratio"], "")
    with pytest.raises(BriefError):
        parse_slot_value(bank.by_id["look.references"], '{"not": "a list"}')


def test_set_path_does_not_corrupt_neighbours(bank, example):
    b = copy.deepcopy(example)
    untouched = {k: copy.deepcopy(v) for k, v in b.items() if k != "movie"}
    set_path(b, "movie.title", "New Title")
    for k, v in untouched.items():
        assert b[k] == v
