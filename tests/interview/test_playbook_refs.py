"""Guard tests: the interview playbook stays in step with the question bank (e01s02)."""

from pathlib import Path

from minimax_movies.interview.question_bank import load_question_bank

REPO = Path(__file__).resolve().parents[2]
PLAYBOOK = REPO / "docs" / "INTERVIEW_PLAYBOOK.md"


def _text():
    return PLAYBOOK.read_text(encoding="utf-8")


def test_playbook_exists_and_has_phases():
    text = _text()
    for phrase in [
        "### 0. Seed",
        "### 1. Story",
        "### 2. Format and runtime",
        "### 3. Look and world",
        "### 4. Characters",
        "### 5. Words",
        "### 6. Sound and music",
        "### 7. Deliverable and render",
        "### 8. Echo and lock",
    ]:
        assert phrase in text, f"playbook missing phase: {phrase}"


def test_playbook_names_every_required_slot():
    bank = load_question_bank()
    text = _text()
    missing = [slot.id for slot in bank.slots if slot.required and slot.id not in text]
    assert missing == [], f"required slots not named in playbook: {missing}"


def test_playbook_has_slot_to_stage_map_for_every_section():
    bank = load_question_bank()
    text = _text()
    assert "Slot → stage map" in text or "Slot to stage map" in text
    # the map section names every bank section prefix and a consumer stage
    section_map = text.split("Slot → stage map")[-1]
    for section in bank.sections:
        assert f"`{section.id}." in section_map or f"`{section.id}[]" in section_map, (
            f"slot-to-stage map omits section {section.id}"
        )
    assert "`plan`" in section_map and "`assemble`" in section_map and "`audio`" in section_map


def test_playbook_states_the_batching_and_default_rules():
    text = _text()
    assert "3 questions" in text or "three questions" in text or "at most 3" in text
    assert "default" in text.lower()
    assert "confirm" in text.lower()
    assert "never" in text.lower()


def test_playbook_documents_source_material_slots():
    text = _text()
    for key in [
        "look.reference_files",
        "characters[].reference_files",
        "characters[].voice_sample",
        "words.narration.voice_sample",
        "sound.music.reference_audio",
    ]:
        assert key in text, f"playbook omits source slot {key}"
