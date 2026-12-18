"""Audio mux, required-audio failures and subtitles (e06s01 t03)."""

from __future__ import annotations

from pathlib import Path
import wave

import pytest

from minimax_movies.assemble.cut import assemble_movie
from minimax_movies.errors import AssembleError
from tests.assemble.conftest import (
    FakeFfmpeg,
    dialogue_shot_id,
    make_movie,
    passthrough_probe,
)


def test_missing_music_fails_naming_file_unless_no_music(tmp_path):
    movie, _plan, _brief = make_movie(tmp_path, music_enabled=True, dialogue=False)
    ff = FakeFfmpeg()
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    message = str(exc.value)
    assert "audio/music.wav" in message
    assert "--no-music" in message

    ff2 = FakeFfmpeg()
    manifest = assemble_movie(
        movie, run_ffmpeg=ff2, probe_fn=passthrough_probe, no_music=True
    )
    assert manifest["no_music"] is True
    assert manifest["audio_required"] is False
    assert manifest["audio_sources"] == []
    assert manifest["native_audio"] == {
        "included": False,
        "source": "final/work/video_only.mp4",
        "muted_by_default": True,
    }
    assert (movie / "final" / "tiny-robot-mars.mp4").is_file()


def test_music_mux_args_trim_and_fade_and_manifest_audio_sources(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path, music_enabled=True, dialogue=False, music_file=True
    )
    ff = FakeFfmpeg()
    probe_calls = []

    def probe(path, expected, audio_required):
        probe_calls.append(audio_required)
        return passthrough_probe(path, expected, audio_required)

    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=probe)
    assert manifest["audio_required"] is True
    assert manifest["audio_sources"] == [{"kind": "music", "file": "audio/music.wav"}]
    assert probe_calls == [True]
    mux = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "audio_mux"][0]
    assert str(movie / "audio" / "music.wav") in mux
    filter_complex = mux[mux.index("-filter_complex") + 1]
    assert "[0:a]" not in filter_complex
    assert "[1:a]" in filter_complex
    assert "atrim=0:30.000" in filter_complex
    assert "afade=t=out" in filter_complex
    assert "amix=" not in filter_complex
    assert manifest["native_audio"] == {
        "included": False,
        "source": "final/work/video_only.mp4",
        "muted_by_default": True,
    }
    assert "-map" in mux and "0:v:0" in mux
    assert "-c:a" in mux and "aac" in mux
    assert "-t" in mux and mux[mux.index("-t") + 1] == "30.000"
    assert manifest["output"]["file"] == "final/tiny-robot-mars.mp4"


def test_dialogue_tracks_mixed_at_shot_offsets_with_music(tmp_path):
    movie, plan, _brief = make_movie(
        tmp_path,
        title_cards=True,
        music_enabled=True,
        dialogue=True,
        music_file=True,
        dialogue_tracks=True,
    )
    dialogue_shot = dialogue_shot_id(plan)
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    sources = manifest["audio_sources"]
    assert sources[0] == {"kind": "music", "file": "audio/music.wav"}
    dialogue_source = sources[1]
    assert dialogue_source["kind"] == "dialogue"
    assert dialogue_source["shot"] == dialogue_shot
    assert dialogue_source["file"] == f"shots/{dialogue_shot}/dialogue.wav"
    # title card 1.5 s + s01 8 + s02 8 + s03 7 = 24.5 s
    assert dialogue_source["offset_seconds"] == pytest.approx(24.5)
    mux = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "audio_mux"][0]
    filter_complex = mux[mux.index("-filter_complex") + 1]
    assert "[0:a]" not in filter_complex
    assert "adelay=24500|24500" in filter_complex
    assert "amix=inputs=2" in filter_complex
    assert str(movie / "shots" / dialogue_shot / "dialogue.wav") in mux
    assert manifest["native_audio"] == {
        "included": False,
        "source": "final/work/video_only.mp4",
        "muted_by_default": True,
    }
    assert manifest["audio_required"] is True
    assert manifest["expected_duration_seconds"] == pytest.approx(31.5)


def test_dialogue_stem_only_mix_and_native_audio_opt_in(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path, dialogue=True, music_enabled=False, dialogue_tracks=True
    )
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    mux = [e["args"] for e in manifest["ffmpeg_args"] if e["step"] == "audio_mux"][0]
    filter_complex = mux[mux.index("-filter_complex") + 1]
    assert "[0:a]" not in filter_complex
    assert "adelay=23000|23000" in filter_complex
    assert "amix=" not in filter_complex
    assert manifest["native_audio"]["included"] is False

    ff2 = FakeFfmpeg()
    manifest2 = assemble_movie(
        movie, run_ffmpeg=ff2, probe_fn=passthrough_probe, native_audio=True
    )
    mux2 = [e["args"] for e in manifest2["ffmpeg_args"] if e["step"] == "audio_mux"][0]
    filter_complex2 = mux2[mux2.index("-filter_complex") + 1]
    assert "[0:a]" in filter_complex2
    assert "amix=inputs=2" in filter_complex2
    assert manifest2["native_audio"] == {
        "included": True,
        "source": "final/work/video_only.mp4",
        "muted_by_default": False,
    }


def test_dialogue_containment_and_timing_recorded_in_manifest(tmp_path):
    movie, plan, _brief = make_movie(
        tmp_path, title_cards=True, dialogue=True, music_enabled=False, dialogue_tracks=True
    )
    dialogue_shot = dialogue_shot_id(plan)
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    checks = manifest["dialogue_checks"]
    assert len(checks) == 1
    check = checks[0]
    assert check["shot"] == dialogue_shot
    assert check["file"] == f"shots/{dialogue_shot}/dialogue.wav"
    assert check["offset_seconds"] == pytest.approx(24.5)
    assert check["duration_seconds"] == pytest.approx(7.0)
    assert check["end_seconds"] == pytest.approx(31.5)
    assert check["contained"] is True
    source = [s for s in manifest["audio_sources"] if s["kind"] == "dialogue"][0]
    assert source["duration_seconds"] == pytest.approx(7.0)
    assert source["end_seconds"] == pytest.approx(31.5)
    assert source["contained"] is True


def test_dialogue_extending_past_shot_timeline_fails_closed(tmp_path):
    movie, plan, _brief = make_movie(
        tmp_path, dialogue=True, music_enabled=False, dialogue_tracks=True
    )
    dialogue_shot = dialogue_shot_id(plan)
    path = movie / "shots" / dialogue_shot / "dialogue.wav"
    rate = 16000
    frames = int(round((7.0 + 0.5) * rate))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * frames)
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=FakeFfmpeg(), probe_fn=passthrough_probe)
    message = str(exc.value)
    assert dialogue_shot in message
    assert "extends beyond timeline" in message
    assert exc.value.expected == pytest.approx(7.0)
    assert exc.value.actual == pytest.approx(7.5)
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()


def test_corrupt_dialogue_wav_fails_closed(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path, dialogue=True, music_enabled=False, dialogue_tracks=True
    )
    dialogue_shot = dialogue_shot_id(_plan)
    (movie / "shots" / dialogue_shot / "dialogue.wav").write_bytes(b"not-a-wav")
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=FakeFfmpeg(), probe_fn=passthrough_probe)
    assert "dialogue WAV is invalid" in str(exc.value)


def test_missing_dialogue_track_fails_naming_file(tmp_path):
    movie, plan, _brief = make_movie(tmp_path, dialogue=True, music_enabled=False)
    dialogue_shot = dialogue_shot_id(plan)
    ff = FakeFfmpeg()
    with pytest.raises(AssembleError) as exc:
        assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    message = str(exc.value)
    assert f"shots/{dialogue_shot}/dialogue.wav" in message


def test_subtitles_written_in_shot_order_when_enabled(tmp_path):
    movie, plan, _brief = make_movie(
        tmp_path,
        title_cards=True,
        subtitles=True,
        dialogue=True,
        music_enabled=False,
        dialogue_tracks=True,
    )
    dialogue_shot = dialogue_shot_id(plan)
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    srt = movie / "final" / "tiny-robot-mars.srt"
    assert srt.is_file()
    content = srt.read_text(encoding="utf-8")
    assert "One more seed." in content
    # title card 1.5 s + s01 8 + s02 8 + s03 7 = 24.5 s start, s04 runs 7 s
    assert "00:00:24,500 --> 00:00:31,500" in content
    assert content.strip().startswith("1\n")
    assert manifest["subtitles"] == {"file": "final/tiny-robot-mars.srt", "cues": 1}
    assert manifest["cards"] and manifest["card_duration_seconds"] == pytest.approx(1.5)


def test_subtitles_disabled_writes_no_srt(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path, subtitles=False, dialogue=True, music_enabled=False, dialogue_tracks=True
    )
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    assert manifest["subtitles"] is None
    assert not (movie / "final" / "tiny-robot-mars.srt").exists()


def test_narration_subtitle_when_no_dialogue(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path,
        subtitles=True,
        dialogue=False,
        music_enabled=False,
        narration="Long ago, the last garden went quiet.",
    )
    ff = FakeFfmpeg()
    manifest = assemble_movie(movie, run_ffmpeg=ff, probe_fn=passthrough_probe)
    srt = movie / "final" / "tiny-robot-mars.srt"
    assert srt.is_file()
    content = srt.read_text(encoding="utf-8")
    assert "Long ago, the last garden went quiet." in content
    assert manifest["subtitles"]["cues"] == 1
    assert manifest["audio_required"] is False
