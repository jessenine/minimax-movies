"""Live MiniMax H3 one-shot render on cruisah, gated by the ffprobe clip probe (e05s01 t04)."""

from __future__ import annotations

import copy
import json
import struct
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.shoot.clip_probe import probe_clip
from minimax_movies.shoot.runner import run_shots
from minimax_movies.storyboard.stills import run_storyboard

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

pytestmark = pytest.mark.live


def test_live_h3_one_shot_on_cruisah(tmp_path):
    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    # one aligned shot: 90 frames = 17*5 + 5 at 24 fps -> 3.75 s, small canvas for a fast smoke
    shot = copy.deepcopy(plan["shots"][0])
    shot["duration_seconds"] = 3.75
    shot["width"] = 384
    shot["height"] = 224
    plan["shots"] = [shot]
    plan["total_duration_seconds"] = 3.75
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")

    # first make the storyboard still for the shot
    manifest = run_storyboard(movie, client, cfg, force=True)
    still = movie / "storyboard" / "s01.png"
    assert still.is_file()
    assert manifest["shots"][0]["status"] == "complete"
    header = still.read_bytes()[:24]
    assert header.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", header[16:24]) == (shot["width"], shot["height"])

    result = run_shots(movie, client, cfg, force=True, only="s01")
    assert len(result["shots"]) == 1
    meta = json.loads((movie / "shots" / "s01" / "shot.json").read_text(encoding="utf-8"))
    assert meta["status"] == "done"
    assert meta["attempts"] == 1
    assert meta["shot"] == "s01"
    clip = movie / "shots" / "s01" / "clip.mp4"
    assert clip.is_file() and clip.stat().st_size > 0
    stats = probe_clip(clip, shot)
    assert stats["width"] == shot["width"]
    assert stats["height"] == shot["height"]
    assert stats["fps"] == pytest.approx(shot["fps"], abs=0.01)
    assert stats["duration"] == pytest.approx(shot["duration_seconds"], abs=1.0 / shot["fps"])
    assert stats["has_audio"] in (True, False)
