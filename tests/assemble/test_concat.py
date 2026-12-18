"""Normalize and concatenate shots in plan order, refusing unfinished shots (e06s01 t01)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from minimax_movies.assemble.cut import assemble_movie
from minimax_movies.errors import AssembleError
from tests.assemble.conftest import FakeFfmpeg, make_movie, passthrough_probe


def _assemble(movie, ff, **kwargs):
    return assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe, **kwargs)


def test_refuses_unfinished_shots_naming_them(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, finished=("s01", "s02"))
    ff = FakeFfmpeg()
    with pytest.raises(AssembleError) as exc:
        _assemble(movie, ff)
    message = str(exc.value)
    assert "s03" in message and "s04" in message
    assert "allow-partial" in message.lower() or "unfinished" in message.lower()
    assert not (movie / "final" / "manifest.json").exists()
    assert ff.calls == []


def test_missing_clip_marks_shot_unfinished(tmp_path):
    movie, plan, _brief = make_movie(tmp_path)
    (movie / "shots" / "s02" / "clip.mp4").unlink()
    ff = FakeFfmpeg()
    with pytest.raises(AssembleError) as exc:
        _assemble(movie, ff)
    assert "s02" in str(exc.value)


def test_allow_partial_assembles_finished_shots_and_records_it(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, finished=("s01", "s02"))
    ff = FakeFfmpeg()
    manifest = _assemble(movie, ff, allow_partial=True)
    assert manifest["allow_partial"] is True
    assert manifest["unfinished_shots"] == ["s03", "s04"]
    assert [s["shot"] for s in manifest["shots"]] == ["s01", "s02"]
    assert manifest["expected_duration_seconds"] == pytest.approx(16.0)
    final = movie / "final" / "tiny-robot-mars.mp4"
    assert final.is_file()
    assert manifest["output"]["sha256"] == hashlib.sha256(final.read_bytes()).hexdigest()
    assert len([e for e in manifest["ffmpeg_args"] if e["step"] == "normalize"]) == 2


def test_normalizes_and_concatenates_in_plan_order(tmp_path):
    movie, plan, _brief = make_movie(tmp_path)
    ff = FakeFfmpeg()
    probe_calls = []

    def probe(path, expected, audio_required):
        probe_calls.append((Path(path), expected, audio_required))
        return passthrough_probe(path, expected, audio_required)

    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=probe)
    assert [s["shot"] for s in manifest["shots"]] == ["s01", "s02", "s03", "s04"]
    assert manifest["expected_duration_seconds"] == pytest.approx(30.0)
    assert manifest["cards"] == []
    assert manifest["card_duration_seconds"] == 0.0

    normalize_steps = [e for e in manifest["ffmpeg_args"] if e["step"] == "normalize"]
    assert len(normalize_steps) == 4
    for step, shot in zip(normalize_steps, plan["shots"]):
        args = step["args"]
        assert isinstance(args, list) and all(isinstance(a, str) for a in args)
        assert str(movie / "shots" / shot["id"] / "clip.mp4") in args
        vf = args[args.index("-vf") + 1]
        expected_scale = plan["format"]["delivery_resolution"].replace("x", ":")
        assert f"scale={expected_scale}" in vf and "fps=24" in vf
        assert "-an" not in args
        assert "-c:a" in args and args[args.index("-c:a") + 1] == "aac"
        assert "-ar" in args and args[args.index("-ar") + 1] == "48000"
        assert "-ac" in args and args[args.index("-ac") + 1] == "2"
        assert args[-1].endswith(f"norm_{shot['id']}.mp4")

    concat_steps = [e for e in manifest["ffmpeg_args"] if e["step"] == "concat"]
    assert len(concat_steps) == 1
    concat_args = concat_steps[0]["args"]
    assert "-f" in concat_args and concat_args[concat_args.index("-f") + 1] == "concat"
    assert "-safe" in concat_args and "0" in concat_args
    list_path = Path(concat_args[concat_args.index("-i") + 1])
    assert list_path.is_file()
    lines = [l for l in list_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert [Path(l.split("file ", 1)[1].strip().strip("'")).name for l in lines] == [
        "norm_s01.mp4",
        "norm_s02.mp4",
        "norm_s03.mp4",
        "norm_s04.mp4",
    ]
    assert concat_args[-1].endswith("video_only.mp4")

    assert len(probe_calls) == 1
    assert probe_calls[0][0] == movie / "final" / "tiny-robot-mars.mp4"
    assert probe_calls[0][1] == pytest.approx(30.0)
    assert probe_calls[0][2] is False

    final = movie / "final" / "tiny-robot-mars.mp4"
    assert manifest["output"]["file"] == "final/tiny-robot-mars.mp4"
    assert manifest["output"]["sha256"] == hashlib.sha256(final.read_bytes()).hexdigest()
    assert (movie / "final" / "manifest.json").is_file()


def test_ffmpeg_args_are_argument_lists_not_shell_strings(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path)
    ff = FakeFfmpeg()
    manifest = _assemble(movie, ff)
    assert manifest["ffmpeg_args"]
    for entry in manifest["ffmpeg_args"]:
        args = entry["args"]
        assert isinstance(args, list)
        assert all(isinstance(arg, str) for arg in args)
        assert args[0] == "ffmpeg"
        for arg in args:
            assert "\n" not in arg
            assert "&&" not in arg
    for call in ff.calls:
        assert isinstance(call, list) and call[0] == "ffmpeg"
