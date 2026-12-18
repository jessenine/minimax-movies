"""Minimal static storyboard viewer generated from a movie workspace."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.cli import main
from minimax_movies.errors import ViewerError
from minimax_movies.viewer.generate import build_viewer


def _plan():
    return {
        "schema_version": 1,
        "title": "The <Last> Garden",
        "format": {"aspect_ratio": "16:9", "resolution": "1280x704", "fps": 24},
        "engine": "minimax-h3-image-to-video",
        "total_duration_seconds": 15,
        "shots": [
            {
                "id": "s01",
                "order": 1,
                "scene": 1,
                "duration_seconds": 8,
                "prompt": "painterly Mars dome with <script>alert(1)</script>",
                "action": "Pip wakes alone & looks around",
                "motion": "slow push-in",
                "camera": "locked-off",
                "references": [],
                "audio": {"dialogue": [], "sfx": []},
                "music_cue": "main-theme",
                "engine": "minimax-h3-image-to-video",
                "width": 1280,
                "height": 704,
                "fps": 24,
                "seed": 1234,
            },
            {
                "id": "s02",
                "order": 2,
                "scene": 1,
                "duration_seconds": 7,
                "prompt": "Pip carries a drop",
                "action": "Pip rolls to the condenser",
                "motion": "gentle drift",
                "camera": "locked-off",
                "references": [],
                "audio": {"dialogue": [], "sfx": []},
                "music_cue": "main-theme",
                "engine": "minimax-h3-image-to-video",
                "width": 1280,
                "height": 704,
                "fps": 24,
                "seed": 1235,
            },
        ],
    }


def _workspace(tmp_path):
    movie = tmp_path / "tiny-robot-mars"
    movie.mkdir()
    (movie / "plan.yaml").write_text(yaml.safe_dump(_plan(), sort_keys=False), encoding="utf-8")
    story = movie / "storyboard"
    story.mkdir()
    (story / "s01.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    shot_dir = movie / "shots" / "s01"
    shot_dir.mkdir(parents=True)
    (shot_dir / "clip.mp4").write_bytes(b"clip-bytes")
    (shot_dir / "qa-contact-sheet.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    (shot_dir / "shot.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "shot": "s01",
                "worker": "cruisah",
                "seed": 1234,
                "status": "done",
                "qa": {
                    "status": "passed",
                    "attempts": [{"take": 1, "backend": "local-deepseek-1214", "verdict": "pass", "reason": "good <b>shot</b>"}],
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    final = movie / "final"
    final.mkdir()
    (final / "tiny-robot-mars.mp4").write_bytes(b"mp4-bytes")
    (final / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "movie": "tiny-robot-mars",
                "output": {"file": "final/tiny-robot-mars.mp4"},
                "shots": [{"shot": "s01"}],
                "expected_duration_seconds": 15.0,
                "allow_partial": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return movie


def test_build_viewer_default_path_and_content(tmp_path):
    movie = _workspace(tmp_path)
    out = build_viewer(movie)
    assert out == movie / "viewer" / "index.html"
    assert out.is_file()
    html = out.read_text(encoding="utf-8")
    assert "The &lt;Last&gt; Garden" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "Pip wakes alone &amp; looks around" in html
    assert 'src="../storyboard/s01.png"' in html
    assert 'src="../final/tiny-robot-mars.mp4"' in html
    assert 'href="../shots/s01/clip.mp4"' in html
    assert 'href="../shots/s01/qa-contact-sheet.png"' in html
    assert "assembled" in html
    assert "local-deepseek-1214" in html
    assert "good &lt;b&gt;shot&lt;/b&gt;" in html
    assert "s02" in html
    assert "planned" in html
    assert "<!doctype html>" in html.lower()


def test_build_viewer_custom_out_uses_relative_links(tmp_path):
    movie = _workspace(tmp_path)
    out = build_viewer(movie, out_path=tmp_path / "report" / "view.html")
    assert out.is_file()
    html = out.read_text(encoding="utf-8")
    assert 'src="../tiny-robot-mars/storyboard/s01.png"' in html
    assert 'src="../tiny-robot-mars/final/tiny-robot-mars.mp4"' in html


def test_build_viewer_missing_plan_fails_closed(tmp_path):
    with pytest.raises(ViewerError):
        build_viewer(tmp_path / "nope")


def test_cli_viewer_writes_html(tmp_path, capsys):
    movie = _workspace(tmp_path)
    code = main(["viewer", str(movie)])
    assert code == 0
    printed = capsys.readouterr().out
    assert "viewer:" in printed
    assert (movie / "viewer" / "index.html").is_file()


def test_cli_viewer_missing_workspace_returns_1(tmp_path, capsys):
    code = main(["viewer", str(tmp_path / "missing")])
    assert code == 1
    assert "error:" in capsys.readouterr().err
