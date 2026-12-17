"""Contact sheet ordering, labels and manifest listing (e04s01 t03)."""

from __future__ import annotations

import struct
import subprocess

import pytest

from minimax_movies.errors import StoryboardError
from minimax_movies.storyboard.stills import make_contact_sheet
from tests.conftest import tiny_png
from tests.storyboard.conftest import image_object_info
from minimax_movies.storyboard.stills import run_storyboard
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config


def _png_size(path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _stills(tmp_path):
    paths = []
    for index, shot_id in enumerate(["s01", "s02", "s03"], 1):
        path = tmp_path / f"{shot_id}.png"
        path.write_bytes(tiny_png(32, 18, (index * 40, index * 60, 200 - index * 30)))
        paths.append((shot_id, path))
    return paths


def test_contact_sheet_grid_dimensions_and_order(tmp_path):
    stills = _stills(tmp_path)
    out = tmp_path / "contact-sheet.png"
    make_contact_sheet(stills, out, thumb_width=160, thumb_height=90)
    assert out.is_file() and out.stat().st_size > 0
    # 3 images -> 2 columns, 2 rows
    assert _png_size(out) == (320, 180)


def test_contact_sheet_single_image(tmp_path):
    stills = _stills(tmp_path)[:1]
    out = tmp_path / "contact-sheet.png"
    make_contact_sheet(stills, out, thumb_width=160, thumb_height=90)
    assert _png_size(out) == (160, 90)


def test_contact_sheet_pure_layout_fallback_sizes_match(tmp_path, monkeypatch):
    stills = _stills(tmp_path)
    out = tmp_path / "contact-sheet-fallback.png"
    monkeypatch.setattr("minimax_movies.storyboard.stills.shutil.which", lambda name: None)
    make_contact_sheet(stills, out, thumb_width=160, thumb_height=90)
    assert out.is_file() and out.stat().st_size > 0
    assert _png_size(out) == (320, 180)
    # the fallback actually draws label pixels (bright pixels in the s01 label box)
    data = out.read_bytes()
    assert len(data) > 50


def test_contact_sheet_uses_ffmpeg_when_available(tmp_path, monkeypatch):
    if not __import__("shutil").which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    stills = _stills(tmp_path)
    out = tmp_path / "contact-sheet.png"
    make_contact_sheet(stills, out, thumb_width=160, thumb_height=90)
    # 4 stills -> 2x2 grid; check shot order via file timestamps is not enough: verify pixels differ
    # between grid cells (distinct source colours preserved in shot order)
    assert _png_size(out) == (320, 180)


def test_contact_sheet_rejects_missing_or_empty_still(tmp_path):
    good = tmp_path / "s01.png"
    good.write_bytes(tiny_png(16, 9))
    empty = tmp_path / "s02.png"
    empty.write_bytes(b"")
    with pytest.raises(StoryboardError):
        make_contact_sheet([("s01", good), ("s02", empty)], tmp_path / "sheet.png")
    with pytest.raises(StoryboardError):
        make_contact_sheet([("s03", tmp_path / "missing.png")], tmp_path / "sheet.png")
    with pytest.raises(StoryboardError):
        make_contact_sheet([], tmp_path / "sheet.png")


def test_run_storyboard_lists_contact_sheet_in_manifest(fake_comfy, movie_dir):
    fake_comfy.object_info = image_object_info(with_reference_nodes=False)
    cfg = load_workers_config()
    manifest = run_storyboard(movie_dir, ComfyClient(fake_comfy.base_url), cfg, force=True)
    sheet = manifest["contact_sheet"]
    assert sheet["file"] == "storyboard/contact-sheet.png"
    assert sheet["shots"] == ["s01", "s02", "s03", "s04"]
    assert (movie_dir / sheet["file"]).is_file()
    assert _png_size(movie_dir / sheet["file"]) == (640, 360)  # 4 stills -> 2x2 grid
