"""Unresolved and dropped sources vs the brief gate (e01s03 t03)."""

import copy
from pathlib import Path

import pytest

from minimax_movies.brief import check_brief, load_brief, set_path, write_brief
from minimax_movies.errors import SourceError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.sources.intake import drop_source, ingest

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


def _movie(tmp_path, reference_files):
    movie_dir = tmp_path / "movie"
    movie_dir.mkdir()
    b = copy.deepcopy(load_brief(EXAMPLE))
    set_path(b, "look.reference_files", reference_files)
    write_brief(movie_dir / "brief.yaml", b)
    return movie_dir


def test_missing_local_file_is_unresolved_and_blocks_brief(tmp_path, bank):
    movie = _movie(tmp_path, ["C:/definitely/not/here/mood.png"])
    entries = ingest(movie)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["status"] == "unresolved"
    assert "not found" in entry["reason"].lower()
    assert entry["local"] is None
    gaps = check_brief(load_brief(movie / "brief.yaml"), bank)
    assert any("C:/definitely/not/here/mood.png" in g for g in gaps)


def test_dropped_source_no_longer_blocks(tmp_path, bank):
    movie = _movie(tmp_path, ["C:/definitely/not/here/mood.png"])
    entries = ingest(movie)
    dropped = drop_source(movie, entries[0]["id"])
    assert dropped["status"] == "dropped"
    assert check_brief(load_brief(movie / "brief.yaml"), bank) == []
    manifest = (movie / "sources" / "manifest.json").read_text(encoding="utf-8")
    assert '"dropped"' in manifest


def test_rerun_after_drop_keeps_the_source_dropped(tmp_path):
    movie = _movie(tmp_path, ["C:/definitely/not/here/mood.png"])
    entry = ingest(movie)[0]
    drop_source(movie, entry["id"])
    again = ingest(movie)
    assert again[0]["id"] == entry["id"]
    assert again[0]["status"] == "dropped"


def test_unsupported_type_is_unresolved(tmp_path):
    movie_dir = tmp_path / "movie"
    refs = tmp_path / "refs"
    refs.mkdir()
    blob = refs / "mystery.xyz"
    blob.write_bytes(b"not an image or audio or video")
    movie_dir.mkdir()
    b = copy.deepcopy(load_brief(EXAMPLE))
    set_path(b, "look.reference_files", [str(blob)])
    write_brief(movie_dir / "brief.yaml", b)
    entry = ingest(movie_dir)[0]
    assert entry["status"] == "unresolved"
    assert "unsupported" in entry["reason"].lower()


def test_failed_download_is_unresolved(tmp_path):
    movie = _movie(tmp_path, ["https://example.invalid/mood.png"])

    def broken_fetch(url, timeout=30):
        raise OSError("connection refused")

    entry = ingest(movie, fetch=broken_fetch)[0]
    assert entry["status"] == "unresolved"
    assert "download failed" in entry["reason"].lower()
    assert "connection refused" in entry["reason"]


def test_drop_unknown_source_raises(tmp_path):
    movie = _movie(tmp_path, [])
    ingest(movie)
    with pytest.raises(SourceError):
        drop_source(movie, "src-999")


def test_unsupported_link_scheme_is_unresolved(tmp_path):
    movie = _movie(tmp_path, ["ftp://example.com/mood.png"])
    entry = ingest(movie)[0]
    assert entry["status"] == "unresolved"
    assert "scheme" in entry["reason"].lower()
