"""Live H3 step sweep: 4-step baseline vs turbo LoRA vs 20-step default (e09s01 t03)."""

from __future__ import annotations

import copy
import json
import shutil
import time
from dataclasses import replace
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.shoot.clip_probe import probe_clip
from minimax_movies.shoot.runner import run_shots
from minimax_movies.storyboard.stills import run_storyboard

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"
EVIDENCE = REPO / ".cache" / "h3_step_sweep.json"
EXISTING_STILL = REPO / "movies" / "tiny-robot-mars" / "storyboard" / "s03.png"

pytestmark = pytest.mark.live


def _workspace(tmp_path: Path, name: str, cfg, client) -> tuple[Path, dict, dict]:
    movie = tmp_path / name
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    shot = copy.deepcopy(plan["shots"][2])  # s03: Pip carries the drop through the dust storm
    shot["duration_seconds"] = 4
    shot["width"] = 1280
    shot["height"] = 704
    plan["shots"] = [shot]
    plan["total_duration_seconds"] = 4
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    (movie / "storyboard").mkdir()
    if EXISTING_STILL.is_file():
        shutil.copy2(EXISTING_STILL, movie / "storyboard" / "s03.png")
    else:
        run_storyboard(movie, client, cfg, force=True)
    capability = probe_capabilities(client, cfg)
    (movie / "capabilities.json").write_text(json.dumps(capability, indent=2), encoding="utf-8")
    return movie, shot, capability


def test_live_h3_step_sweep_baseline_turbo_twenty(tmp_path):
    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    settings = [
        (
            "baseline_4step",
            {"h3_steps": 4, "h3_sampler": "euler", "h3_turbo_mode": False},
        ),
        (
            "turbo_8step",
            {"h3_steps": 20, "h3_sampler": "res_multistep", "h3_turbo_mode": True, "h3_turbo_steps": 8},
        ),
        (
            "default_20step",
            {"h3_steps": 20, "h3_sampler": "res_multistep", "h3_turbo_mode": False},
        ),
    ]
    results: list[dict] = []
    for name, overrides in settings:
        movie, shot, _cap = _workspace(tmp_path, name, cfg, client)
        defaults = dict(cfg.render_defaults)
        defaults.update(overrides)
        run_cfg = replace(cfg, render_defaults=defaults)
        started = time.monotonic()
        run_shots(movie, client, run_cfg, force=True, only="s03", qa=True)
        elapsed = time.monotonic() - started
        clip = movie / "shots" / "s03" / "clip.mp4"
        meta = json.loads((movie / "shots" / "s03" / "shot.json").read_text(encoding="utf-8"))
        stats = probe_clip(clip, shot)
        attempts = (meta.get("qa") or {}).get("attempts") or []
        verdict = attempts[0].get("verdict") if attempts else None
        reason = attempts[0].get("reason") if attempts else None
        results.append(
            {
                "setting": name,
                "steps": overrides.get("h3_steps"),
                "sampler": overrides.get("h3_sampler"),
                "turbo_mode": overrides.get("h3_turbo_mode"),
                "seconds": round(elapsed, 1),
                "width": stats["width"],
                "height": stats["height"],
                "duration": stats["duration"],
                "has_audio": stats["has_audio"],
                "qa_verdict": verdict,
                "qa_reason": reason,
                "clip_bytes": clip.stat().st_size,
            }
        )
        assert meta["status"] in ("done", "qa_failed", "qa_unavailable")
        assert stats["width"] == shot["width"] and stats["height"] == shot["height"]
        assert stats["duration"] == pytest.approx(shot["duration_seconds"], abs=1.0 / shot["fps"])
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
