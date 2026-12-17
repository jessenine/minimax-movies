"""Source slots and the sources block in the brief schema (e01s03 t01)."""

import copy
from pathlib import Path

import pytest

from minimax_movies.brief import check_brief, load_brief, set_path
from minimax_movies.errors import SourceError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.sources.intake import collect_source_refs, validate_origin

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


@pytest.fixture()
def example():
    return load_brief(EXAMPLE)


def test_source_slots_accept_local_paths_and_http_urls(example, bank):
    b = copy.deepcopy(example)
    set_path(b, "look.reference_files", ["C:/refs/mood.png", "https://example.com/mood.png"])
    set_path(b, "characters[0].reference_files", [r"C:\refs\pip.png"])
    set_path(b, "characters[0].voice_sample", "C:/refs/pip.wav")
    set_path(b, "words.narration", {
        "enabled": True,
        "voice": "warm radio voice",
        "language": "en",
        "lines": [],
        "voice_sample": "https://example.com/narr.mp3",
    })
    set_path(b, "sound.music.reference_audio", "C:/refs/theme.mp3")
    refs = collect_source_refs(b)
    roles = [r.role for r in refs]
    assert roles == [
        "style_ref",
        "style_ref",
        "character_ref",
        "character_voice",
        "narration_voice",
        "music_ref",
    ]
    assert refs[2].character == "Pip"
    assert refs[1].origin == "https://example.com/mood.png"
    assert check_brief(b, bank) == []


def test_validate_origin_kinds():
    assert validate_origin("C:/refs/mood.png") == "local"
    assert validate_origin("refs/mood.png") == "local"
    assert validate_origin("http://192.168.1.10/mood.png") == "url"
    assert validate_origin("https://example.com/mood.png") == "url"


def test_validate_origin_rejects_unsupported_scheme_and_empty():
    with pytest.raises(SourceError):
        validate_origin("ftp://example.com/mood.png")
    with pytest.raises(SourceError):
        validate_origin("   ")


def test_collect_refs_skips_empty_and_null_slots(example):
    b = copy.deepcopy(example)
    b["characters"][0]["voice_sample"] = None
    b["characters"][0]["reference_files"] = []
    b["look"]["reference_files"] = []
    assert collect_source_refs(b) == []


def test_sources_entry_status_must_be_known(example, bank):
    b = copy.deepcopy(example)
    b["sources"] = [
        {
            "id": "src-001",
            "role": "style_ref",
            "origin": "C:/refs/mood.png",
            "local": "sources/src-001-mood.png",
            "kind": "image",
            "sha256": "abc",
            "size_bytes": 10,
            "status": "mystery",
        }
    ]
    gaps = check_brief(b, bank)
    assert any("src-001" in g and "mystery" in g for g in gaps)


def test_sources_entry_needs_id_origin_status(example, bank):
    b = copy.deepcopy(example)
    b["sources"] = [{"role": "style_ref", "status": "ingested"}]
    gaps = check_brief(b, bank)
    assert any("origin" in g for g in gaps)
    assert any("id" in g for g in gaps)


def test_unknown_field_in_sources_entry_is_rejected(example, bank):
    b = copy.deepcopy(example)
    b["sources"] = [
        {
            "id": "src-001",
            "origin": "C:/refs/mood.png",
            "status": "ingested",
            "weird_field": 1,
        }
    ]
    gaps = check_brief(b, bank)
    assert any("unknown key: sources[].weird_field" in g for g in gaps)


def test_ingested_and_dropped_sources_do_not_block(example, bank):
    b = copy.deepcopy(example)
    b["sources"] = [
        {"id": "src-001", "origin": "a.png", "status": "ingested"},
        {"id": "src-002", "origin": "b.png", "status": "dropped"},
    ]
    assert check_brief(b, bank) == []
