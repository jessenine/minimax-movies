"""Deterministic camera/finishing preset and QA gate enforcement in assembly."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.assemble.cut import assemble_movie, normalize_clip_args
from minimax_movies.errors import AssembleError
from tests.assemble.conftest import FakeFfmpeg, make_movie, passthrough_probe


FINISHING = {
    "preset": "vintage-1970s-tv",
    "detail_resolution": "640x480",
    "saturation": 0.87,
    "contrast": 0.94,
    "black_level": 0.02,
    "horizontal_chroma_offset": 1,
    "chroma_softness": 0.35,
    "luminance_noise": 0.015,
    "vignette": 0.25,
    "camera_push": {"enabled": True, "start_scale": 1.0, "end_scale": 1.18, "duration_seconds": 6.5},
    "freeze": {"at_seconds": 6.5, "hold_seconds": 1.5},
}


def test_normalize_clip_applies_finishing_filter_chain(tmp_path):
    args = normalize_clip_args(
        tmp_path / "clip.mp4",
        tmp_path / "out.mp4",
        1280,
        720,
        24,
        finishing=FINISHING,
        duration_seconds=8.0,
    )
    vf = args[args.index("-vf") + 1]
    assert "scale=640:480:flags=bicubic" in vf
    assert "eq=saturation=0.870" in vf
    assert "rgbashift=rh=1:bh=-1" in vf
    assert "crop=w='iw/" in vf
    assert "trim=start=0:end=6.500" in vf
    assert "tpad=stop_mode=clone:stop_duration=1.500" in vf
    plain = normalize_clip_args(tmp_path / "clip.mp4", tmp_path / "out.mp4", 1280, 720, 24)
    plain_vf = plain[plain.index("-vf") + 1]
    assert plain_vf.endswith("fps=24")
    assert "trim=" not in plain_vf


def test_assemble_uses_finishing_and_enforces_qa_gates(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, dialogue=True, dialogue_tracks=True)
    plan["finishing"] = FINISHING
    plan["qa_gates"] = ["reference", "motion", "emotion", "voice"]
    (movie / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    # reports must exist and pass before assembly
    (movie / "audio").mkdir(exist_ok=True)
    (movie / "audio" / "voice_qa.json").write_text(json.dumps({"status": "passed"}), encoding="utf-8")
    for shot in plan["shots"]:
        shot_dir = movie / "shots" / shot["id"]
        for gate in ("reference", "motion", "emotion"):
            (shot_dir / f"{gate}_qa.json").write_text(
                json.dumps({"status": "passed"}), encoding="utf-8"
            )
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    assert manifest["finishing"]["preset"] == "vintage-1970s-tv"
    assert len(manifest["qa_gates"]) == 13
    assert all(entry["status"] == "passed" for entry in manifest["qa_gates"])
    normalize = [entry["args"] for entry in manifest["ffmpeg_args"] if entry["step"] == "normalize"]
    vf = normalize[0][normalize[0].index("-vf") + 1]
    assert "trim=start=0:end=6.500" in vf
    assert "eq=saturation=0.870" in vf


def test_assemble_rejects_missing_or_failed_qa_gate(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, dialogue=True, dialogue_tracks=True)
    plan["qa_gates"] = ["motion"]
    (movie / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    ff = FakeFfmpeg()
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    assert "motion_qa.json" in str(exc.value)
    for shot in plan["shots"]:
        (movie / "shots" / shot["id"] / "motion_qa.json").write_text(
            json.dumps({"status": "failed"}), encoding="utf-8"
        )
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    assert "QA gate motion failed" in str(exc.value)
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()
