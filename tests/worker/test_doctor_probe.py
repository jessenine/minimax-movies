"""doctor --live --write capabilities snapshot and overflow warning (e03s02 t03)."""

from __future__ import annotations

import json

import pytest

from minimax_movies.cli import main

REQUIRED = [
    "MiniMaxH3ImageToVideo",
    "MiniMaxH3ReferenceToVideo",
    "MiniMaxH3ContextWindows",
    "MiniMaxH3ImageConditioning",
    "MiniMaxH3AddGuide",
    "MiniMaxH3SigmaShift",
    "EmptyMiniMaxH3LatentAV",
    "MiniMaxMusic3TextEncode",
    "EmptyMiniMaxMusic3LatentAudio",
]


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_doctor_live_write_records_snapshot(fake_comfy, tmp_path, capsys):
    target = tmp_path / "capabilities.json"
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url,
        "--write",
        str(target),
    )
    assert code == 0, out + err
    assert target.is_file()
    snap = json.loads(target.read_text(encoding="utf-8"))
    assert snap["comfyui_version"] == "0.49.0"
    assert "NVIDIA GeForce RTX 3060" in snap["gpu"]
    assert snap["vram_total"] == 12884901888
    assert all(snap["nodes_present"][node] is True for node in REQUIRED)
    assert snap["model_choices"]["MiniMaxH3ImageToVideo"]["model"]
    assert snap["overflow"]["reachable"] is True
    assert "wrote" in out.lower()
    assert str(target) in out


def test_doctor_live_without_write_creates_no_file(fake_comfy, tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url,
    )
    assert code == 0, out + err
    assert not (tmp_path / "capabilities.json").exists()


def test_doctor_live_refuses_repo_root_write(fake_comfy, capsys):
    repo_root = __import__("pathlib").Path(__file__).resolve().parents[2]
    bogus = repo_root / "capabilities.json"
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url,
        "--write",
        str(bogus),
    )
    assert code == 1
    assert "repo root" in (out + err).lower()
    assert not bogus.exists()


def test_doctor_live_overflow_unreachable_is_warning(fake_comfy, tmp_path, capsys):
    target = tmp_path / "caps.json"
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url + "/down",
        "--write",
        str(target),
    )
    assert code == 0, out + err
    combined = (out + err).lower()
    assert "warning" in combined
    assert "jix-omen" in combined
    assert "unreachable" in combined
    snap = json.loads(target.read_text(encoding="utf-8"))
    assert snap["overflow"]["reachable"] is False


def test_doctor_live_missing_node_fails_without_writing(fake_comfy, tmp_path, capsys):
    del fake_comfy.object_info["MiniMaxH3ImageToVideo"]
    target = tmp_path / "caps.json"
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url,
        "--write",
        str(target),
    )
    assert code == 1
    assert "MiniMaxH3ImageToVideo" in (out + err)
    assert not target.exists()
