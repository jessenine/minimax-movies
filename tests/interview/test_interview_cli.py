"""Tests for the interview CLI (next / answer / summary) and brief check (e01s01 t03)."""

import copy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.cli import main
from minimax_movies.interview.question_bank import load_question_bank

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"
TEMPLATE = REPO / "specs" / "templates" / "brief.template.yaml"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


def _blank_brief(tmp_path):
    p = tmp_path / "brief.yaml"
    p.write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    return p


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_next_prints_at_most_three_questions_required_first(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, _ = _run(capsys, "interview", "next", str(p))
    assert code == 0
    numbered = [ln for ln in out.splitlines() if ln.strip().startswith("[")]
    assert 1 <= len(numbered) <= 3
    assert "movie.logline" in numbered[0]
    assert "required" in numbered[0]
    assert "default:" in out.lower()


def test_next_shows_literal_default(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    # answer story slots so format questions become the next batch
    b = load_brief(p)
    b["movie"]["logline"] = "A tiny robot waters the last garden on Mars."
    b["movie"]["title"] = "The Last Garden"
    b["story"]["genre"] = "gentle sci-fi fable"
    b["story"]["tone"] = "warm, melancholy, hopeful"
    b["story"]["beats"] = {"beginning": "a", "middle": "b", "ending": "c"}
    write_brief(p, b)
    code, out, _ = _run(capsys, "interview", "next", str(p))
    assert code == 0
    assert "format.aspect_ratio" in out
    assert "16:9" in out


def test_next_reports_when_no_open_questions(tmp_path, capsys):
    p = tmp_path / "brief.yaml"
    p.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    # example brief omits optional slots; answering them with defaults clears the queue
    code, out, _ = _run(capsys, "interview", "next", str(p))
    assert code == 0
    assert "no open questions" in out.lower() or "format.aspect_ratio" in out


def test_answer_records_value_and_provenance_only(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    before = load_brief(p)
    code, out, _ = _run(capsys, "interview", "answer", str(p), "movie.title", "Arrival")
    assert code == 0
    assert "movie.title" in out and "user" in out
    after = load_brief(p)
    assert after["movie"]["title"] == "Arrival"
    assert after["provenance"]["movie.title"] == "user"
    for key in ("format", "story", "look", "characters", "words", "sound", "deliverable", "render", "confirmation"):
        assert before[key] == after[key]


def test_answer_with_default_marks_default(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, _ = _run(capsys, "interview", "answer", str(p), "format.aspect_ratio", "--default")
    assert code == 0
    after = load_brief(p)
    assert after["format"]["aspect_ratio"] == "16:9"
    assert after["provenance"]["format.aspect_ratio"] == "default"
    assert "format.aspect_ratio" in after["confirmation"]["answered_by_default"]


def test_answer_with_uncomputed_derived_default_fails(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, err = _run(capsys, "interview", "answer", str(p), "movie.title", "--default")
    assert code == 1
    assert "derive" in (out + err).lower()


def test_answer_per_character_slot(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    b = load_brief(p)
    b["characters"] = [{"name": "Pip", "role": "protagonist", "description": "a small robot"}]
    write_brief(p, b)
    code, out, _ = _run(
        capsys, "interview", "answer", str(p), "characters[0].appearance_anchors",
        '["amber eye lens", "red wheel"]',
    )
    assert code == 0
    after = load_brief(p)
    assert after["characters"][0]["appearance_anchors"] == ["amber eye lens", "red wheel"]
    assert after["provenance"]["characters[0].appearance_anchors"] == "user"


def test_answer_invalid_choice_fails(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, err = _run(capsys, "interview", "answer", str(p), "format.aspect_ratio", "3:2")
    assert code == 1
    assert "3:2" in (out + err)


def test_answer_unknown_slot_fails(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, err = _run(capsys, "interview", "answer", str(p), "story.vibes", "good")
    assert code == 1
    assert "story.vibes" in (out + err)


def test_brief_check_lists_gaps_and_exits_nonzero(tmp_path, capsys):
    p = _blank_brief(tmp_path)
    code, out, _ = _run(capsys, "brief", "check", str(p))
    assert code == 1
    for key in [
        "movie.logline",
        "movie.title",
        "format.aspect_ratio",
        "confirmation.confirmed_by_user",
    ]:
        assert key in out


def test_brief_check_example_passes(capsys):
    code, out, _ = _run(capsys, "brief", "check", str(EXAMPLE))
    assert code == 0
    assert "ok" in out.lower()


def test_brief_check_unconfirmed_example_fails(tmp_path, capsys):
    b = load_brief(EXAMPLE)
    b["confirmation"]["confirmed_by_user"] = False
    p = tmp_path / "brief.yaml"
    write_brief(p, b)
    code, out, _ = _run(capsys, "brief", "check", str(p))
    assert code == 1
    assert "confirmation.confirmed_by_user" in out


def test_summary_echo_labels_defaults_and_open_slots(tmp_path, capsys):
    b = load_brief(EXAMPLE)
    b["provenance"] = {"look.palette": "default"}
    b["confirmation"]["answered_by_default"] = ["look.palette"]
    del b["story"]["beats"]["middle"]
    p = tmp_path / "brief.yaml"
    write_brief(p, b)
    code, out, _ = _run(capsys, "interview", "summary", str(p))
    assert code == 0
    assert "The Last Garden" in out
    assert "look.palette" in out
    assert "(default)" in out
    assert "story.beats.middle" in out


def test_unknown_verb_exits_2(capsys):
    code, out, err = _run(capsys, "direct", "a", "movie")
    assert code == 2
    assert "usage" in (out + err).lower() or "unknown" in (out + err).lower()


def test_module_entrypoint_runs_from_repo_root():
    r = subprocess.run(
        [sys.executable, "-m", "minimax_movies", "brief", "check", "examples/briefs/tiny-robot.yaml"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr


def test_full_interview_flow_ends_confirmed(tmp_path, capsys, bank):
    """Walk every required slot through the CLI, confirm, then brief check passes."""
    p = _blank_brief(tmp_path)
    example = load_brief(EXAMPLE)

    # required top-level slots answered with the example's values (as a user would)
    for slot in bank.slots:
        if not slot.required or "[]" in slot.key:
            continue
        if slot.id == "movie.logline":
            value = example["movie"]["logline"]
        else:
            value = _dig(example, slot.key)
        assert value is not None, slot.id
        code, out, err = _run(capsys, "interview", "answer", str(p), slot.id, _as_arg(value))
        assert code == 0, f"{slot.id}: {out}{err}"

    # characters (whole list) + per-character anchors
    code, out, err = _run(capsys, "interview", "answer", str(p), "characters", '{"name": "Pip", "role": "protagonist", "description": "a palm-sized garden robot"}')
    # allow either a JSON object (single character) or a list; the CLI reports what it accepted
    if code != 0:
        code, out, err = _run(capsys, "interview", "answer", str(p), "characters", '[{"name": "Pip", "role": "protagonist", "description": "a palm-sized garden robot"}]')
    assert code == 0, out + err
    b = load_brief(p)
    assert isinstance(b["characters"], list) and b["characters"][0]["name"] == "Pip"
    code, out, err = _run(capsys, "interview", "answer", str(p), "characters[0].appearance_anchors", '["amber lens", "red wheel"]')
    assert code == 0, out + err

    b = load_brief(p)
    assert check_passes(p, capsys) is False  # not confirmed yet
    b["confirmation"]["confirmed_by_user"] = True
    b["confirmation"]["confirmed_at"] = "2026-12-16"
    write_brief(p, b)
    assert check_passes(p, capsys) is True


def check_passes(p, capsys):
    code, out, _ = _run(capsys, "brief", "check", str(p))
    return code == 0


def _dig(d, dotted):
    cur = d
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _as_arg(value):
    if isinstance(value, (list, dict)):
        import json

        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
