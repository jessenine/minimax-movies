"""Voice performance/pronunciation QA and reference comparison (e22)."""

from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path

import pytest

from minimax_movies.audio.voice_qa import (
    analyze_audio_file,
    evaluate_pronunciation,
    evaluate_voice,
    run_voice_qa,
)
from minimax_movies.errors import AudioError


def _write_wav(path: Path, seconds: float, freq: float = 180.0, amp: float = 0.3, rate: int = 24000) -> Path:
    frames = int(seconds * rate)
    data = bytearray()
    for i in range(frames):
        t = i / rate
        value = amp * math.sin(2 * math.pi * freq * t) * (1.0 - 0.5 * (i / frames))
        data.extend(struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(data))
    return path


def _transcript(words: list[tuple[str, float, float]]) -> dict:
    return {
        "text": " ".join(w for w, _s, _e in words),
        "duration_seconds": 8.0,
        "words": [
            {"word": w, "start": s, "end": e, "conf": 0.9} for w, s, e in words
        ],
    }


def test_analyze_audio_reports_rate_pitch_contour_and_energy(tmp_path):
    path = _write_wav(tmp_path / "dialogue.wav", 1.5, freq=200.0)
    metrics = analyze_audio_file(path)
    assert metrics["duration_seconds"] == pytest.approx(1.5, abs=0.01)
    assert metrics["pitch_mean_hz"] is not None
    assert 180 <= metrics["pitch_mean_hz"] <= 220
    assert metrics["pitch_min_hz"] <= metrics["pitch_mean_hz"] <= metrics["pitch_max_hz"]
    assert len(metrics["pitch_contour_hz"]) > 3
    assert metrics["rms"] > 0
    assert metrics["peak"] <= 1.0
    assert metrics["pitch_change_semitones"] is not None
    assert metrics["dynamic_change_db"] < 0  # amplitude decays in the fixture


def test_evaluate_voice_compares_reference_and_flags_alias_pronunciation(tmp_path):
    dialogue = _write_wav(tmp_path / "dialogue.wav", 2.0, freq=200.0)
    reference = _write_wav(tmp_path / "reference.wav", 3.0, freq=190.0)
    expected = "I'm Lady Elaine Fairchilde. Welcome to my spinning museum!"
    transcript = _transcript(
        [
            ("i'm", 0.05, 0.2),
            ("lady", 0.2, 0.4),
            ("elaine", 0.4, 0.7),
            ("fairchild", 0.7, 1.1),
            ("welcome", 1.1, 1.4),
            ("to", 1.4, 1.5),
            ("my", 1.5, 1.6),
            ("spinning", 1.6, 1.9),
            ("museum", 1.9, 2.2),
        ]
    )
    report = evaluate_voice(
        dialogue,
        expected,
        reference_audio_path=reference,
        transcript=transcript,
    )
    assert report["status"] == "passed"
    assert report["provider"] == "voice-qa-v1"
    assert report["pronunciation"]["status"] == "alias_review_required"
    assert report["pronunciation"]["review_required"] is True
    assert report["pronunciation"]["alias_matches"][0]["expected"] == "fairchilde"
    assert report["pronunciation"]["alias_matches"][0]["heard"] == "fairchild"
    assert report["performance"]["speaking_rate_wpm"] > 0
    assert report["reference_comparison"]["pitch_similarity"] is not None
    assert report["reference_comparison"]["pitch_mean_delta_semitones"] is not None
    assert len(report["performance"]["pitch_contour_hz"]) > 0
    assert report["performance"]["progression"]["dynamic_changed"] is True


def test_pronunciation_mismatch_fails_and_missing_reference_fails_closed(tmp_path):
    dialogue = _write_wav(tmp_path / "dialogue.wav", 1.0)
    transcript = _transcript([("i'm", 0.0, 0.1), ("lady", 0.1, 0.3)])
    report = evaluate_voice(dialogue, "I'm Lady Elaine Fairchilde.", transcript=transcript)
    assert report["status"] == "failed"
    assert report["pronunciation"]["status"] == "mismatch"
    assert any("not found" in failure for failure in report["failures"])
    assert evaluate_pronunciation("Hello world.", None)["status"] == "not_checked"
    with pytest.raises(AudioError):
        evaluate_voice(
            dialogue,
            "Hello world.",
            reference_audio_path=tmp_path / "missing.wav",
        )


def test_run_voice_qa_writes_audio_report_without_asr(tmp_path):
    movie = tmp_path / "movie"
    (movie / "shots" / "s01").mkdir(parents=True)
    (movie / "plan.yaml").write_text(
        "shots:\n  - id: s01\n    audio:\n      dialogue:\n        - line: Hello museum!\n",
        encoding="utf-8",
    )
    (movie / "brief.yaml").write_text("movie:\n  slug: test-movie\n", encoding="utf-8")
    _write_wav(movie / "shots" / "s01" / "dialogue.wav", 1.0)
    report = run_voice_qa(movie, None)
    assert report["status"] == "passed"
    assert report["movie"] == "test-movie"
    assert report["pronunciation"]["status"] == "not_checked"
    saved = json.loads((movie / "audio" / "voice_qa.json").read_text())
    assert saved["provider"] == "voice-qa-v1"
