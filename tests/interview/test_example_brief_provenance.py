"""Guard tests: the example brief is confirmed and its defaults are honest (e01s02)."""

from pathlib import Path

from minimax_movies.brief import check_brief, load_brief
from minimax_movies.interview.question_bank import load_question_bank

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def test_example_brief_is_confirmed():
    brief = load_brief(EXAMPLE)
    assert brief["schema_version"] == 1
    assert brief["confirmation"]["confirmed_by_user"] is True
    assert brief["confirmation"]["confirmed_at"]


def test_example_brief_defaults_exist_in_bank_and_are_optional():
    bank = load_question_bank()
    brief = load_brief(EXAMPLE)
    entries = brief["confirmation"]["answered_by_default"]
    assert isinstance(entries, list) and entries, "example brief should show defaulted slots"
    for key in entries:
        assert key in bank.by_id, f"answered_by_default key not in bank: {key}"
        slot = bank.by_id[key]
        assert slot.required is False, f"required slot listed as defaulted: {key}"


def test_example_brief_is_documented_as_an_interview_output():
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "example" in text.lower() or "example" in EXAMPLE.name
    # the brief carries real content for each section the interview asks about
    brief = load_brief(EXAMPLE)
    for section in ["movie", "format", "story", "look", "characters", "words", "sound", "deliverable", "render"]:
        assert section in brief


def test_example_brief_passes_the_gate():
    bank = load_question_bank()
    brief = load_brief(EXAMPLE)
    assert check_brief(brief, bank) == []
