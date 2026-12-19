"""Final-MP4 ASR dialogue timing verification (e16s02)."""

from __future__ import annotations

import json
import types
from pathlib import Path

import pytest

from minimax_movies.assemble.cut import assemble_movie
from minimax_movies.audio.asr import (
    load_asr_config,
    transcribe_final_audio,
    verify_dialogue_transcript,
    verify_final_dialogue,
)
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import AudioError
from tests.assemble.conftest import FakeFfmpeg, make_movie, passthrough_probe


ASR_CONFIG = {
    "asr": {
        "enabled": True,
        "command": ["python", "tools/vosk_transcribe.py", "--model", "model"],
        "timeout_seconds": 30,
    }
}

TRANSCRIPT = {
    "text": "one more seed",
    "duration_seconds": 31.5,
    "words": [
        {"word": "one", "start": 24.60, "end": 24.80, "conf": 1.0},
        {"word": "more", "start": 24.80, "end": 25.05, "conf": 1.0},
        {"word": "seed", "start": 25.05, "end": 25.35, "conf": 1.0},
    ],
}


def test_default_config_has_asr_command():
    cfg = load_workers_config()
    asr = load_asr_config(cfg)
    assert asr is not None
    assert asr["command"][0:2] == ["python", "tools/vosk_transcribe.py"]
    assert load_asr_config({"asr": {"enabled": False}}) is None
    with pytest.raises(AudioError) as exc:
        load_asr_config({"asr": {"enabled": True, "command": []}})
    assert "command" in str(exc.value)


def test_transcribe_final_audio_runs_ffmpeg_and_external_command(tmp_path):
    final = tmp_path / "final.mp4"
    final.write_bytes(b"fake-mp4")
    calls = []

    def decode(argv, timeout):
        calls.append(("decode", list(argv), timeout))
        Path(argv[-1]).write_bytes(b"RIFF" + b"\x00" * 100)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def asr(argv, timeout):
        calls.append(("asr", list(argv), timeout))
        assert Path(argv[-1]).is_file()
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(TRANSCRIPT), stderr="")

    transcript = transcribe_final_audio(
        final, ASR_CONFIG, decode_runner=decode, asr_runner=asr
    )
    assert transcript["text"] == "one more seed"
    assert len(transcript["words"]) == 3
    assert calls[0][0] == "decode"
    assert "-ar" in calls[0][1] and "16000" in calls[0][1]
    assert calls[1][0] == "asr"
    assert calls[1][1][:2] == ["python", "tools/vosk_transcribe.py"]
    assert calls[1][1][-1].endswith("final-16k.wav")


def test_transcribe_final_audio_passes_expected_line_grammar_env(tmp_path, monkeypatch):
    final = tmp_path / "final.mp4"
    final.write_bytes(b"fake-mp4")
    captured = {}

    def decode(argv, timeout):
        Path(argv[-1]).write_bytes(b"RIFF" + b"\x00" * 100)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def fake_run(argv, **kwargs):
        captured["argv"] = list(argv)
        captured["env"] = dict(kwargs.get("env") or {})
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(TRANSCRIPT), stderr="")

    monkeypatch.setattr("minimax_movies.audio.asr.subprocess.run", fake_run)
    transcript = transcribe_final_audio(
        final,
        ASR_CONFIG,
        decode_runner=decode,
        grammar=["One more seed."],
    )
    assert captured["env"]["MINIMAX_ASR_GRAMMAR"] == json.dumps(["one more seed"])
    assert transcript["grammar"] == ["one more seed"]


def test_verify_dialogue_transcript_pass_and_failures():
    checks = [
        {
            "shot": "s04",
            "offset_seconds": 24.5,
            "duration_seconds": 1.07,
            "end_seconds": 25.57,
            "shot_duration_seconds": 7.0,
            "contained": True,
        }
    ]
    expectations = {"s04": "One more seed."}
    result = verify_dialogue_transcript(TRANSCRIPT, checks, expectations)
    assert result["status"] == "passed"
    assert result["checks"][0]["matched"] is True
    assert result["checks"][0]["timing_ok"] is True
    assert result["checks"][0]["contained"] is True

    late = {
        "text": "one more seed",
        "words": [
            {"word": "one", "start": 31.2, "end": 31.4, "conf": 1.0},
            {"word": "more", "start": 31.4, "end": 31.6, "conf": 1.0},
            {"word": "seed", "start": 31.6, "end": 31.8, "conf": 1.0},
        ],
    }
    with pytest.raises(AudioError) as exc:
        verify_dialogue_transcript(late, checks, expectations)
    assert "outside expected window" in str(exc.value)

    missing = {"text": "one more", "words": TRANSCRIPT["words"][:2]}
    with pytest.raises(AudioError) as exc:
        verify_dialogue_transcript(missing, checks, expectations)
    assert "not found" in str(exc.value)


def test_assemble_runs_asr_and_records_result(tmp_path):
    movie, plan, _brief = make_movie(
        tmp_path, title_cards=True, dialogue=True, music_enabled=False, dialogue_tracks=True
    )

    def decode(argv, timeout):
        Path(argv[-1]).write_bytes(b"RIFF" + b"\x00" * 100)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def asr(argv, timeout):
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(TRANSCRIPT), stderr="")

    manifest = assemble_movie(
        movie,
        run_ffmpeg=FakeFfmpeg(),
        probe_fn=passthrough_probe,
        config=ASR_CONFIG,
        asr_decode_runner=decode,
        asr_runner=asr,
    )
    assert manifest["asr"]["status"] == "passed"
    assert manifest["asr"]["grammar"] == ["one more seed"]
    assert manifest["asr"]["checks"][0]["detected_text"] == "one more seed"
    assert manifest["asr"]["checks"][0]["shot"] == "s04"


def test_assemble_asr_failure_removes_final_mp4(tmp_path):
    movie, _plan, _brief = make_movie(
        tmp_path, title_cards=True, dialogue=True, music_enabled=False, dialogue_tracks=True
    )

    def decode(argv, timeout):
        Path(argv[-1]).write_bytes(b"RIFF" + b"\x00" * 100)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    bad = {
        "text": "one more",
        "duration_seconds": 31.5,
        "words": [
            {"word": "one", "start": 24.6, "end": 24.8},
            {"word": "more", "start": 24.8, "end": 25.0},
        ],
    }

    def asr(argv, timeout):
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(bad), stderr="")

    with pytest.raises(AudioError) as exc:
        assemble_movie(
            movie,
            run_ffmpeg=FakeFfmpeg(),
            probe_fn=passthrough_probe,
            config=ASR_CONFIG,
            asr_decode_runner=decode,
            asr_runner=asr,
        )
    assert "ASR dialogue verification failed" in str(exc.value)
    assert not (movie / "final" / "tiny-robot-mars.mp4").exists()


def test_verify_dialogue_transcript_accepts_lexicon_silent_e_alias():
    checks = [
        {
            "shot": "s01",
            "offset_seconds": 0.0,
            "duration_seconds": 4.4,
            "end_seconds": 4.4,
            "shot_duration_seconds": 8.0,
            "contained": True,
        }
    ]
    expectations = {
        "s01": "I'm Lady Elaine Fairchilde.   Welcome to my spinning museum!"
    }
    transcript = {
        "text": "i'm lady elaine fairchild welcome to my spinning museum",
        "duration_seconds": 8.0,
        "words": [
            {"word": "i'm", "start": 0.06, "end": 0.39, "conf": 1.0},
            {"word": "lady", "start": 0.39, "end": 0.75, "conf": 1.0},
            {"word": "elaine", "start": 0.78, "end": 1.26, "conf": 1.0},
            {"word": "fairchild", "start": 1.26, "end": 2.22, "conf": 1.0},
            {"word": "welcome", "start": 2.34, "end": 2.79, "conf": 1.0},
            {"word": "to", "start": 2.79, "end": 2.91, "conf": 1.0},
            {"word": "my", "start": 2.91, "end": 3.09, "conf": 1.0},
            {"word": "spinning", "start": 3.09, "end": 3.57, "conf": 1.0},
            {"word": "museum", "start": 3.57, "end": 4.29, "conf": 1.0},
        ],
    }
    result = verify_dialogue_transcript(transcript, checks, expectations)
    assert result["status"] == "passed"
    assert result["checks"][0]["matched"] is True
    assert result["checks"][0]["detected_text"].startswith("i'm lady elaine fairchild")
