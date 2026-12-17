"""Unit tests for the interview question bank loader (e01s01 t01)."""

import copy
from pathlib import Path

import pytest
import yaml

from minimax_movies.interview.question_bank import (
    QuestionBankError,
    load_question_bank,
)

REPO = Path(__file__).resolve().parents[2]
BANK = REPO / "specs" / "product" / "INTERVIEW_QUESTION_BANK.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


def _bank_data():
    return yaml.safe_load(BANK.read_text(encoding="utf-8"))


def _write(tmp_path, data):
    p = tmp_path / "bank.yaml"
    p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return p


def test_real_bank_sections_order_and_slots(bank):
    assert bank.version == 1
    assert [s.id for s in bank.sections] == [
        "story",
        "format",
        "look",
        "characters",
        "words",
        "sound",
        "deliverable",
        "render",
    ]
    assert len(bank.slots) == 45
    assert bank.ask_rules["batch_size"] == 3
    aspect = bank.by_id["format.aspect_ratio"]
    assert aspect.choices == ["16:9", "9:16", "1:1", "2.39:1"]
    assert aspect.required is True
    assert bank.by_id["sound.music.enabled"].required is True
    assert bank.by_id["sound.music.lyrics"].ask_when == "sound.music.enabled and not sound.music.instrumental"
    assert bank.by_id["characters[].appearance_anchors"].per_item_of == "characters"


def test_rejects_duplicate_slot_ids(tmp_path):
    data = _bank_data()
    dup = copy.deepcopy(data["sections"][0]["slots"][0])
    data["sections"][0]["slots"].append(dup)
    with pytest.raises(QuestionBankError, match="duplicate"):
        load_question_bank(_write(tmp_path, data))


@pytest.mark.parametrize("field", ["key", "why", "required", "type"])
def test_rejects_slot_missing_required_field(tmp_path, field):
    data = _bank_data()
    del data["sections"][1]["slots"][0][field]
    with pytest.raises(QuestionBankError, match=field):
        load_question_bank(_write(tmp_path, data))


def test_rejects_unknown_slot_type(tmp_path):
    data = _bank_data()
    data["sections"][1]["slots"][0]["type"] = "quantum"
    with pytest.raises(QuestionBankError, match="type"):
        load_question_bank(_write(tmp_path, data))


def test_rejects_unknown_ask_when_reference(tmp_path):
    data = _bank_data()
    data["sections"][5]["slots"][1]["ask_when"] = "sound.music.enabled and not sound.bogus.flag"
    with pytest.raises(QuestionBankError, match="ask_when"):
        load_question_bank(_write(tmp_path, data))


def test_rejects_non_bool_required(tmp_path):
    data = _bank_data()
    data["sections"][1]["slots"][0]["required"] = "yes"
    with pytest.raises(QuestionBankError, match="required"):
        load_question_bank(_write(tmp_path, data))


def test_missing_file_raises(tmp_path):
    with pytest.raises(QuestionBankError):
        load_question_bank(tmp_path / "nope.yaml")


def test_ask_when_uses_bank_defaults_on_empty_brief(bank):
    brief = {"schema_version": 1}
    # music defaults to enabled=True -> genre & mood active
    assert bank.is_active(bank.by_id["sound.music.genre"], brief) is True
    # instrumental defaults to True -> lyrics inactive
    assert bank.is_active(bank.by_id["sound.music.lyrics"], brief) is False
    # slots without ask_when are always active
    assert bank.is_active(bank.by_id["movie.title"], brief) is True


def test_ask_when_boolean_negation_and_disabled(bank):
    brief = {"schema_version": 1, "sound": {"music": {"enabled": True, "instrumental": False}}}
    assert bank.is_active(bank.by_id["sound.music.lyrics"], brief) is True

    brief["sound"]["music"]["enabled"] = False
    assert bank.is_active(bank.by_id["sound.music.genre"], brief) is False
    assert bank.is_active(bank.by_id["sound.music.lyrics"], brief) is False
    assert bank.is_active(bank.by_id["sound.music.instrumental"], brief) is False
    assert bank.is_active(bank.by_id["movie.title"], brief) is True


def test_default_for_literal(bank):
    d = bank.default_for(bank.by_id["format.aspect_ratio"], {"schema_version": 1})
    assert d.value == "16:9"
    assert d.derived is False
    assert d.rule is None


def test_default_for_computed_max_shots(bank):
    brief = {"schema_version": 1, "format": {"target_runtime_seconds": 30}, "render": {}}
    d = bank.default_for(bank.by_id["deliverable.max_shots"], brief)
    assert d.derived is True
    assert d.value == 4  # ceil(30 / default max_shot_seconds 8)


def test_default_for_points_at_other_slot(bank):
    brief = {"schema_version": 1, "format": {"target_runtime_seconds": 45}}
    d = bank.default_for(bank.by_id["sound.music.duration_seconds"], brief)
    assert d.value == 45
    assert d.derived is True


def test_default_for_creative_derivation_is_marked(bank):
    d = bank.default_for(bank.by_id["movie.title"], {"schema_version": 1, "movie": {"logline": "x"}})
    assert d.derived is True
    assert d.rule == "title-from-logline"
    assert d.value is None
