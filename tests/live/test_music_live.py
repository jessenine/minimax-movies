"""Live MiniMax Music 3 smoke on cruisah (e06s02 t04)."""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from minimax_movies.audio.music import build_music_graph, run_music
from minimax_movies.brief import load_brief, write_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CapabilityError

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

pytestmark = pytest.mark.live


def test_live_music_short_bed_on_cruisah(tmp_path):
    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    capability = probe_capabilities(client, cfg)
    brief = load_brief(EXAMPLE)
    brief["sound"]["music"]["enabled"] = True
    brief["sound"]["music"]["instrumental"] = True
    brief["sound"]["music"]["lyrics"] = None
    brief["sound"]["music"]["duration_seconds"] = 8
    try:
        build_music_graph(brief, capability)
    except CapabilityError as exc:
        pytest.skip(f"MiniMax Music 3 not runnable on cruisah yet: {exc}")

    movie = tmp_path / "movie"
    movie.mkdir()
    write_brief(movie / "brief.yaml", brief)
    manifest = run_music(movie, client, cfg, force=True)
    wav = movie / "audio" / "music.wav"
    assert wav.is_file() and wav.stat().st_size > 0
    data = wav.read_bytes()[:12]
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert manifest["status"] == "done"
    assert manifest["duration_seconds"] == pytest.approx(8.0)
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        out = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                str(wav),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert out.returncode == 0
        import json

        duration = float(json.loads(out.stdout)["format"]["duration"])
        assert 0.5 <= duration <= 10.0
