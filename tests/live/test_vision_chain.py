"""Live vision chain smoke: real contact sheet through the configured backend chain (e07s01 t04)."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from minimax_movies.qa.vision import judge_shot, sample_contact_sheet
from minimax_movies.vision import load_vision_backends

pytestmark = pytest.mark.live


def test_live_vision_chain_returns_verdict_and_records_backend(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
    clip = tmp_path / "synthetic.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=160x90:rate=24",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    contact = tmp_path / "qa-contact-sheet.png"
    sample_contact_sheet(
        clip, contact, duration_seconds=2.0, frame_count=5, thumb_width=160, thumb_height=90
    )
    shot = {
        "id": "live-chain-s01",
        "prompt": (
            "painterly 2.5D animation, warm dust haze. Setting: an abandoned Mars greenhouse "
            "dome. Lighting: low golden-hour sun. Action: a tiny garden robot tips a drop of "
            "water onto a single green sprout."
        ),
        "action": "A tiny garden robot wakes beside a single green sprout and waters it.",
        "duration_seconds": 2.0,
        "seed": 4321,
    }
    backends = load_vision_backends()
    names = [b["name"] for b in backends]
    record = judge_shot(shot, contact)
    assert record["verdict"] in ("pass", "fail")
    assert isinstance(record["reason"], str) and record["reason"].strip()
    assert record["backend"] in names
    assert record["backend"] in ("local-deepseek-1214", "local-qwen4") or record["errors"]
    if record["backend"] != names[0]:
        assert any(e["backend"] == names[0] for e in record["errors"])
    index = names.index(record["backend"])
    assert record["attempted_backends"] == names[: index + 1]
    assert record["prompt_version"]
