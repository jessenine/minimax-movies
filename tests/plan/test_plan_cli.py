"""Plan CLI and plan.md storyboard script (e02s01 t03)."""

import copy
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.cli import main
from minimax_movies.plan.compiler import compile_plan, render_plan_md

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


@pytest.fixture()
def movie(tmp_path):
    movie_dir = tmp_path / "movie"
    movie_dir.mkdir()
    write_brief(movie_dir / "brief.yaml", copy.deepcopy(load_brief(EXAMPLE)))
    return movie_dir


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_plan_cli_writes_plan_yaml_and_plan_md(movie, capsys):
    code, out, err = _run(capsys, "plan", str(movie))
    assert code == 0, out + err
    plan_file = movie / "plan.yaml"
    md_file = movie / "plan.md"
    assert plan_file.is_file() and md_file.is_file()
    plan = yaml.safe_load(plan_file.read_text(encoding="utf-8"))
    assert plan["schema_version"] == 1
    assert len(plan["shots"]) == 4
    text = md_file.read_text(encoding="utf-8")
    assert "The Last Garden" in text
    assert text.count("## Shot s") == 4
    assert "engine: minimax-h3-image-to-video" in text


def test_plan_md_has_header_and_one_block_per_shot():
    bank = None
    from minimax_movies.interview.question_bank import load_question_bank

    bank = load_question_bank()
    brief = load_brief(EXAMPLE)
    plan = compile_plan(brief, bank)
    md = render_plan_md(plan)
    assert md.startswith("# The Last Garden")
    for needle in ["Runtime: 30 s", "16:9", "1280x720", "24 fps", "minimax-h3-image-to-video"]:
        assert needle in md
    for shot in plan["shots"]:
        block = md.split(f"## Shot {shot['id']}")[1]
        for needle in ["Action:", "Prompt:", "Motion:", "Camera:", "References:", "Music cue:"]:
            assert needle in block.split("## Shot ")[0]


def test_plan_cli_refuses_unconfirmed_brief(movie, capsys):
    b = load_brief(movie / "brief.yaml")
    b["confirmation"]["confirmed_by_user"] = False
    write_brief(movie / "brief.yaml", b)
    code, out, err = _run(capsys, "plan", str(movie))
    assert code == 1
    assert "confirmation.confirmed_by_user" in (out + err)
    assert not (movie / "plan.yaml").exists()


def test_plan_cli_refuses_invalid_brief(movie, capsys):
    b = load_brief(movie / "brief.yaml")
    b["format"]["aspect_ratio"] = "3:2"
    write_brief(movie / "brief.yaml", b)
    code, out, err = _run(capsys, "plan", str(movie))
    assert code == 1
    assert "format.aspect_ratio" in (out + err)


def test_changed_brief_requires_force(movie, capsys):
    assert _run(capsys, "plan", str(movie))[0] == 0
    b = load_brief(movie / "brief.yaml")
    b["movie"]["title"] = "The Last Garden (Director's Cut)"
    write_brief(movie / "brief.yaml", b)
    code, out, err = _run(capsys, "plan", str(movie))
    assert code == 1
    assert "--force" in (out + err)
    assert "The Last Garden (Director's Cut)" not in (movie / "plan.md").read_text(encoding="utf-8")

    code, out, err = _run(capsys, "plan", str(movie), "--force")
    assert code == 0, out + err
    assert "The Last Garden (Director's Cut)" in (movie / "plan.md").read_text(encoding="utf-8")


def test_plan_standalone_brief_with_out_dir(tmp_path, capsys):
    out_dir = tmp_path / "out"
    code, out, err = _run(capsys, "plan", str(EXAMPLE), "--out-dir", str(out_dir))
    assert code == 0, out + err
    assert (out_dir / "plan.yaml").is_file()
    assert (out_dir / "plan.md").is_file()


def test_plan_standalone_brief_needs_out_dir(capsys):
    code, out, err = _run(capsys, "plan", str(EXAMPLE))
    assert code == 1
    assert "--out-dir" in (out + err)
