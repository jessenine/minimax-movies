"""Live storyboard smoke on cruisah: one PNG still with planned dimensions (e04s01 t04)."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.storyboard.stills import run_storyboard

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

pytestmark = pytest.mark.live


def test_live_storyboard_one_still_on_cruisah(tmp_path):
    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = load_brief(EXAMPLE)
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    plan["shots"] = plan["shots"][:1]
    plan["total_duration_seconds"] = plan["shots"][0]["duration_seconds"]
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")

    manifest = run_storyboard(movie, client, cfg, force=True)
    still = movie / "storyboard" / "s01.png"
    assert still.is_file()
    data = still.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    shot = plan["shots"][0]
    assert (width, height) == (shot["width"], shot["height"])
    entry = manifest["shots"][0]
    assert entry["shot"] == "s01"
    assert entry["status"] == "complete"
    assert entry["seed"] == shot["seed"]
    assert (movie / "storyboard" / "contact-sheet.png").is_file()
