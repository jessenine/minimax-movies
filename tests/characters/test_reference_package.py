"""Character reference package validation and lock gate (e18s01)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from minimax_movies.brief import check_brief, load_brief, write_brief
from minimax_movies.characters.reference import (
    PACKAGE_RELPATH,
    build_character_packages,
    canonical_view,
    classify_view,
    require_ready_packages,
)
from minimax_movies.cli import main
from minimax_movies.errors import CharacterLockError
from minimax_movies.interview.question_bank import load_question_bank
from tests.conftest import tiny_png

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _movie(tmp_path, *, with_refs: bool = True, digest_ok: bool = True, extra_entries=None):
    movie = tmp_path / "movie"
    movie.mkdir(parents=True)
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    sources = movie / "sources"
    sources.mkdir()
    entries = []
    if with_refs:
        image = tiny_png(32, 18)
        for index, name in enumerate(("pip-front.png", "pip-side.png")):
            rel = f"sources/src-0{index+1}-{name}"
            data = image if index == 0 else tiny_png(32, 18, (10, 20, 30))
            (movie / rel).write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            if not digest_ok and index == 1:
                sha = "0" * 64
            entries.append(
                {
                    "id": f"src-0{index+1}",
                    "role": "character_ref",
                    "character": "Pip",
                    "origin": rel,
                    "local": rel,
                    "kind": "image",
                    "status": "ingested",
                    "sha256": sha,
                    "size_bytes": len(data),
                }
            )
    if extra_entries:
        entries.extend(extra_entries)
    (sources / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "movie": "tiny-robot-mars", "sources": entries}),
        encoding="utf-8",
    )
    return movie, brief


def test_view_classification_handles_canonical_names_and_aliases():
    assert canonical_view("front") == "front"
    assert canonical_view("profile") == "side"
    assert canonical_view("three-quarter") == "three_quarter"
    assert canonical_view("3q") == "three_quarter"
    assert classify_view("sources/src-01-pip-front.png") == "front"
    assert classify_view("sources/src-02-pip-side.png") == "side"
    assert classify_view("sources/src-03-pip-back.png") == "back"
    assert classify_view("sources/src-04-pip.png") == "unclassified"


def test_brief_accepts_and_validates_character_lock_fields():
    brief = copy.deepcopy(load_brief(EXAMPLE))
    bank = load_question_bank()
    assert check_brief(brief, bank) == []
    brief["characters"][0]["proportions"] = "   "
    brief["characters"][0]["forbidden_anatomy"] = []
    brief["characters"][0]["required_views"] = []
    gaps = check_brief(brief, bank)
    assert any("proportions" in gap for gap in gaps)
    assert any("forbidden_anatomy" in gap for gap in gaps)
    assert any("required_views" in gap for gap in gaps)


def test_ready_package_records_views_proportions_and_forbidden_anatomy(tmp_path):
    movie, brief = _movie(tmp_path)
    package = build_character_packages(movie)
    assert package["ready"] is True
    assert package["gaps"] == []
    pip = package["characters"]["Pip"]
    assert pip["ready"] is True
    assert pip["proportions"] == brief["characters"][0]["proportions"]
    assert pip["forbidden_anatomy"] == brief["characters"][0]["forbidden_anatomy"]
    assert pip["required_views"] == ["front", "side"]
    assert pip["views_present"] == ["front", "side"]
    assert [img["view"] for img in pip["reference_images"]] == ["front", "side"]
    assert all(len(img["sha256"]) == 64 for img in pip["reference_images"])
    saved = json.loads((movie / PACKAGE_RELPATH).read_text(encoding="utf-8"))
    assert saved["ready"] is True and saved["characters"]["Pip"]["views_present"] == ["front", "side"]


def test_missing_view_digest_mismatch_or_unclassified_fails_closed(tmp_path):
    movie, _brief = _movie(tmp_path, with_refs=False)
    package = build_character_packages(movie)
    assert package["ready"] is False
    assert any("missing reference views" in gap for gap in package["gaps"])
    with pytest.raises(CharacterLockError) as exc:
        require_ready_packages(movie)
    assert "character reference lock not ready" in str(exc.value)
    assert exc.value.file == PACKAGE_RELPATH.as_posix()
    assert exc.value.gaps

    bad_digest_movie, _ = _movie(tmp_path / "bad_digest", digest_ok=False)
    package2 = build_character_packages(bad_digest_movie)
    assert package2["ready"] is False
    assert any("digest mismatch" in gap for gap in package2["gaps"])

    unclassified = tmp_path / "unclassified"
    unclassified.mkdir()
    bad_movie, brief = _movie(unclassified)
    manifest_path = bad_movie / "sources" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["sources"][1]["local"] = "sources/src-02-pip-side.png"
    manifest["sources"][1]["origin"] = "sources/src-02-pip-side.png"
    # rename file to a no-view name and point manifest at it
    old = bad_movie / "sources" / "src-02-pip-side.png"
    new = bad_movie / "sources" / "src-02-pip.png"
    old.rename(new)
    manifest["sources"][1]["local"] = "sources/src-02-pip.png"
    manifest["sources"][1]["origin"] = "sources/src-02-pip.png"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    package3 = build_character_packages(bad_movie)
    assert package3["ready"] is False
    assert any("no view token" in gap for gap in package3["gaps"])


def test_contract_forbidden_items_are_included_when_explicit_list_absent(tmp_path):
    movie, brief = _movie(tmp_path)
    del brief["characters"][0]["forbidden_anatomy"]
    brief["story"]["shot_contracts"] = {
        "s01": {
            "characters": [{"name": "Pip", "count": 1}],
            "forbidden": ["additional robot copies", "airborne potted plant"],
        }
    }
    write_brief(movie / "brief.yaml", brief)
    package = build_character_packages(movie)
    pip = package["characters"]["Pip"]
    assert "additional robot copies" in pip["forbidden_anatomy"]
    assert "airborne potted plant" in pip["forbidden_anatomy"]


def test_references_cli_reports_gaps_and_ok(tmp_path, capsys):
    movie, _brief = _movie(tmp_path, with_refs=False)
    code = main(["references", str(movie)])
    out, err = capsys.readouterr()
    assert code == 1
    assert "missing reference views" in out

    ready_movie, _ = _movie(tmp_path / "ready")
    code = main(["references", str(ready_movie)])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert "references check: ok (Pip)" in out
    assert (ready_movie / PACKAGE_RELPATH).is_file()
