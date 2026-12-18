"""Title and credits cards plus manifest records (e06s01 t02)."""

from __future__ import annotations

from pathlib import Path

import pytest

from minimax_movies.assemble.cut import assemble_movie
from minimax_movies.assemble.title_card import (
    CREDITS_CARD_DURATION,
    TITLE_CARD_DURATION,
    build_credits_card,
    build_title_card,
    credits_card_args,
    title_card_args,
)
from minimax_movies.errors import AssembleError
from tests.assemble.conftest import FakeFfmpeg, make_movie, passthrough_probe


def test_title_card_args_use_only_title_and_duration(tmp_path):
    out = tmp_path / "title_card.mp4"
    args = title_card_args(
        "The Last Garden",
        "muted ochre, slate grey, deep teal",
        "painterly 2.5D animation",
        1280,
        720,
        24,
        out,
    )
    assert isinstance(args, list) and args[0] == "ffmpeg"
    assert args[-1] == str(out)
    assert TITLE_CARD_DURATION == 1.5
    filter_arg = args[args.index("-vf") + 1]
    assert "The Last Garden" in filter_arg
    assert "muted ochre, slate grey, deep teal" not in filter_arg
    assert "painterly 2.5D animation" not in filter_arg
    assert filter_arg.count("drawtext=") == 1
    lavfi_source = args[args.index("-i") + 1]
    assert "1280x720" in lavfi_source and "d=1.5" in lavfi_source and "r=24" in lavfi_source
    assert "-t" in args and args[args.index("-t") + 1] == "1.5"
    assert any("anullsrc" in a and "r=48000" in a for a in args)
    assert "-c:a" in args and args[args.index("-c:a") + 1] == "aac"
    assert "-shortest" in args


def test_title_card_args_escape_quotes_and_colons(tmp_path):
    args = title_card_args("Pip's: Return", "ochre", "ink", 1280, 720, 24, tmp_path / "t.mp4")
    filter_arg = args[args.index("-vf") + 1]
    assert "Pip\\'s\\: Return" in filter_arg


def test_credits_card_args_and_build(tmp_path):
    ff = FakeFfmpeg()
    out = tmp_path / "credits_card.mp4"
    card = build_credits_card(
        "The Last Garden",
        "muted ochre",
        "painterly 2.5D animation",
        1280,
        720,
        24,
        out,
        run=ff,
    )
    assert card == out and out.is_file()
    assert CREDITS_CARD_DURATION == 1.5
    args = ff.calls[0]
    filter_arg = args[args.index("-vf") + 1]
    assert "The Last Garden" in filter_arg or "CREDITS" in filter_arg.upper()
    assert "muted ochre" not in filter_arg
    assert "painterly 2.5D animation" not in filter_arg
    assert "-t" in args and args[args.index("-t") + 1] == "1.5"
    direct = credits_card_args("The Last Garden", "muted ochre", "style", 1280, 720, 24, out)
    assert isinstance(direct, list) and direct[-1] == str(out)


def test_assembly_with_cards_prepends_title_and_appends_credits(tmp_path):
    movie, plan, brief = make_movie(tmp_path, title_cards=True, credits=True)
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    assert [c["kind"] for c in manifest["cards"]] == ["title", "credits"]
    assert [c["duration_seconds"] for c in manifest["cards"]] == [1.5, 1.5]
    assert manifest["card_duration_seconds"] == pytest.approx(3.0)
    assert manifest["expected_duration_seconds"] == pytest.approx(33.0)
    steps = [e["step"] for e in manifest["ffmpeg_args"]]
    assert "title_card" in steps and "credits_card" in steps
    title_args = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "title_card"][0]
    title_filter = title_args[title_args.index("-vf") + 1]
    assert "The Last Garden" in title_filter
    assert brief["look"]["palette"] not in title_filter
    assert brief["look"]["style"] not in title_filter

    concat_args = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "concat"][0]
    list_path = Path(concat_args[concat_args.index("-i") + 1])
    lines = [l for l in list_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    names = [Path(l.split("file ", 1)[1].strip().strip("'")).name for l in lines]
    assert names == [
        "title_card.mp4",
        "norm_s01.mp4",
        "norm_s02.mp4",
        "norm_s03.mp4",
        "norm_s04.mp4",
        "credits_card.mp4",
    ]
    for card in manifest["cards"]:
        assert (movie / card["file"]).is_file()


def test_title_card_build_failure_raises_assemble_error(tmp_path):
    def failing(cmd):
        return 1, "", "drawtext: font error"

    with pytest.raises(AssembleError) as exc:
        build_title_card(
            "The Last Garden", "ochre", "style", 1280, 720, 24, tmp_path / "t.mp4", run=failing
        )
    message = str(exc.value)
    assert "title" in message.lower()
    assert "font error" in message
