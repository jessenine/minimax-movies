"""Exact-aspect delivery framing policy and final resolution gate (e17s01)."""

from __future__ import annotations

import json

import pytest
import yaml

from minimax_movies.assemble.cut import assemble_movie, probe_final
from minimax_movies.errors import AssembleError
from tests.assemble.conftest import FakeFfmpeg, make_movie, passthrough_probe


def test_assemble_delivers_exact_16_9_frame_with_letterboxed_clips(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, title_cards=True, credits=True)
    assert plan["format"]["resolution"] == "1280x704"
    assert plan["format"]["delivery_resolution"] == "1280x720"
    manifest = assemble_movie(
        movie, run_ffmpeg=FakeFfmpeg(), probe_fn=passthrough_probe
    )
    normalize = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "normalize"]
    for args in normalize:
        vf = args[args.index("-vf") + 1]
        assert "scale=1280:720:force_original_aspect_ratio=decrease" in vf
        assert "pad=1280:720:" in vf
    card_steps = [
        e["args"]
        for e in manifest["ffmpeg_args"]
        if e["step"] in ("title_card", "credits_card")
    ]
    assert len(card_steps) == 2
    for args in card_steps:
        source = args[args.index("-f") + 1]
        # cards are generated at the delivery frame size
        lavfi_index = args.index("color=c=0x101014:s=1280x720") if "color=c=0x101014:s=1280x720" in args else -1
        assert lavfi_index >= 0 or any("1280x720" in str(part) for part in args), source
    assert manifest["framing"] == {
        "aspect_ratio": "16:9",
        "render_resolution": "1280x704",
        "delivery_resolution": "1280x720",
        "exact_aspect": True,
        "padded_from_render": True,
    }


def test_legacy_plan_without_delivery_resolution_still_delivers_16_9(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path)
    plan_path = movie / "plan.yaml"
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan["format"].pop("delivery_resolution", None)
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    manifest = assemble_movie(
        movie, run_ffmpeg=FakeFfmpeg(), probe_fn=passthrough_probe
    )
    normalize = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "normalize"]
    vf = normalize[0][normalize[0].index("-vf") + 1]
    assert "scale=1280:720" in vf and "pad=1280:720" in vf
    assert manifest["framing"]["delivery_resolution"] == "1280x720"
    assert manifest["framing"]["exact_aspect"] is True


def test_off_aspect_probe_result_fails_closed_and_removes_final(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path)

    def wrong_probe(path, expected_duration, audio_required):
        stats = passthrough_probe(path, expected_duration, audio_required)
        stats["width"] = 1280
        stats["height"] = 704
        return stats

    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=FakeFfmpeg(), probe_fn=wrong_probe)
    message = str(exc.value)
    assert "expected 1280x720" in message and "got 1280x704" in message
    assert exc.value.expected == "1280x720"
    assert exc.value.actual == "1280x704"
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()
    assert not (movie / "final" / "manifest.json").exists()


def test_explicit_delivery_resolution_mismatching_aspect_fails_closed(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path)
    plan_path = movie / "plan.yaml"
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan["format"]["delivery_resolution"] = "1280x704"
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False), encoding="utf-8")
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=FakeFfmpeg(), probe_fn=passthrough_probe)
    assert "does not match format.aspect_ratio 16:9" in str(exc.value)
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()


def test_probe_final_rejects_wrong_expected_frame_size():
    payload = json.dumps(
        {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 704},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "30.0"},
        }
    )

    def run(cmd):
        return 0, payload, ""

    with pytest.raises(AssembleError) as exc:
        probe_final(
            "cut.mp4",
            30.0,
            True,
            run=run,
            expected_width=1280,
            expected_height=720,
        )
    assert exc.value.expected == "1280x720"
    assert exc.value.actual == "1280x704"
