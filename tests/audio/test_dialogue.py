"""Dialogue mapping, dialogue.wav exposure and provenance (e06s02 t03)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minimax_movies.audio.dialogue import (
    apply_dialogue_mapping,
    map_dialogue_to_shots,
    run_dialogue,
)
from tests.audio.conftest import make_movie, music_capability, write_sources


def _mini_plan():
    return {
        "format": {"resolution": "1280x720", "fps": 24},
        "shots": [
            {"id": "s01", "order": 1, "duration_seconds": 8, "action": "A small robot wakes in a dome", "prompt": "A small robot wakes in a dome", "audio": {"dialogue": []}},
            {"id": "s02", "order": 2, "duration_seconds": 8, "action": "The robot waters the last sprout", "prompt": "The robot waters the last sprout", "audio": {"dialogue": []}},
        ],
    }


def _mini_brief(dialogue_lines):
    return {
        "movie": {"slug": "mini", "title": "Mini", "logline": "logline"},
        "words": {"dialogue": dialogue_lines, "narration": None},
        "characters": [],
    }


def test_map_dialogue_with_shot_hint_keywords_matches_shot():
    plan = _mini_plan()
    brief = _mini_brief(
        [
            {"speaker": "Pip", "line": "One more seed.", "shot_hint": "waters the sprout"},
        ]
    )
    mapping = map_dialogue_to_shots(plan, brief)
    assert mapping["s01"] == []
    assert len(mapping["s02"]) == 1
    entry = mapping["s02"][0]
    assert entry["speaker"] == "Pip"
    assert entry["line"] == "One more seed."
    assert entry["mapped_by"] == "hint"
    assert entry["shot"] == "s02"


def test_map_dialogue_with_shot_id_hint_matches_by_id():
    plan = _mini_plan()
    brief = _mini_brief([{"speaker": "Pip", "line": "Hello.", "shot_hint": "s01"}])
    mapping = map_dialogue_to_shots(plan, brief)
    assert len(mapping["s01"]) == 1
    assert mapping["s01"][0]["mapped_by"] == "shot_id"


def test_dialogue_without_hint_uses_beat_order():
    plan = _mini_plan()
    brief = _mini_brief(
        [
            {"speaker": "Pip", "line": "First line.", "shot_hint": None},
            {"speaker": "Pip", "line": "Second line.", "shot_hint": None},
        ]
    )
    mapping = map_dialogue_to_shots(plan, brief)
    assert [e["line"] for e in mapping["s01"]] == ["First line."]
    assert [e["line"] for e in mapping["s02"]] == ["Second line."]
    assert mapping["s01"][0]["mapped_by"] == "beat_order"
    assert mapping["s02"][0]["mapped_by"] == "beat_order"


def test_apply_dialogue_mapping_records_expectations_in_plan_shots():
    plan = _mini_plan()
    brief = _mini_brief([{"speaker": "Pip", "line": "One more seed.", "shot_hint": "waters the sprout"}])
    updated = apply_dialogue_mapping(plan, brief)
    assert plan["shots"][1]["audio"]["dialogue"] == []  # original untouched
    expectations = updated["shots"][1]["audio"]["dialogue"]
    assert len(expectations) == 1
    assert expectations[0]["line"] == "One more seed."
    assert expectations[0]["speaker"] == "Pip"
    assert expectations[0]["mapped_by"] == "hint"


def _ffprobe_runner(has_audio: bool, calls: list | None = None):
    payload = json.dumps(
        {
            "streams": [
                {"codec_type": "video", "codec_name": "h264"},
            ]
            + ([{"codec_type": "audio", "codec_name": "aac"}] if has_audio else []),
            "format": {"duration": "8.0"},
        }
    )

    def run(cmd):
        if calls is not None:
            calls.append(list(cmd))
        return 0, payload, ""

    return run


class _FakeExtract:
    def __init__(self, fail: bool = False):
        self.calls: list[list[str]] = []
        self.fail = fail

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        if self.fail:
            return 1, "", "audio decode error"
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"RIFF-dialogue-pcm")
        return 0, "", ""


def _dialogue_movie(tmp_path, *, with_clip: bool = True):
    movie, plan, brief = make_movie(
        tmp_path,
        dialogue=True,
        capabilities=music_capability(),
        clips={"s04": b"fake-clip-s04"} if with_clip else None,
    )
    return movie, plan, brief


def test_shot_with_audio_stream_exposes_dialogue_wav(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path)
    ffprobe_calls = []
    extract = _FakeExtract()
    manifest = run_dialogue(
        movie,
        capability=music_capability(),
        ffprobe_run=_ffprobe_runner(True, ffprobe_calls),
        ffmpeg_run=extract,
    )
    shot_entry = manifest["shots"][0]
    assert shot_entry["shot"] == "s04"
    assert shot_entry["status"] == "ready"
    assert shot_entry["file"] == "shots/s04/dialogue.wav"
    assert shot_entry["expected"][0]["line"] == "One more seed."
    assert shot_entry["expected"][0]["mapped_by"] == "hint"
    wav = movie / "shots" / "s04" / "dialogue.wav"
    assert wav.is_file() and wav.read_bytes() == b"RIFF-dialogue-pcm"
    assert extract.calls and "-vn" in extract.calls[0] and "pcm_s16le" in extract.calls[0]
    shot_json = json.loads((movie / "shots" / "s04" / "shot.json").read_text(encoding="utf-8"))
    assert shot_json["dialogue"]["status"] == "ready"
    assert shot_json["dialogue"]["file"] == "shots/s04/dialogue.wav"
    assert shot_json["dialogue"]["expected"][0]["line"] == "One more seed."
    saved = json.loads((movie / "audio" / "dialogue.json").read_text(encoding="utf-8"))
    assert saved["shots"][0]["status"] == "ready"


def test_shot_without_audio_stream_records_dialogue_unavailable(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path)
    extract = _FakeExtract()
    manifest = run_dialogue(
        movie,
        capability=music_capability(),
        ffprobe_run=_ffprobe_runner(False),
        ffmpeg_run=extract,
    )
    entry = manifest["shots"][0]
    assert entry["shot"] == "s04"
    assert entry["status"] == "dialogue_unavailable"
    assert "audio stream" in entry["reason"].lower()
    assert not (movie / "shots" / "s04" / "dialogue.wav").exists()
    assert extract.calls == []
    shot_json = json.loads((movie / "shots" / "s04" / "shot.json").read_text(encoding="utf-8"))
    assert shot_json["dialogue"]["status"] == "dialogue_unavailable"
    assert shot_json["dialogue"]["reason"] == entry["reason"]
    assert shot_json["dialogue"]["expected"][0]["line"] == "One more seed."


def test_missing_clip_records_dialogue_unavailable(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path, with_clip=False)
    manifest = run_dialogue(
        movie,
        capability=music_capability(),
        ffprobe_run=_ffprobe_runner(True),
        ffmpeg_run=_FakeExtract(),
    )
    entry = manifest["shots"][0]
    assert entry["status"] == "dialogue_unavailable"
    assert "clip" in entry["reason"].lower()
    assert entry["expected"][0]["line"] == "One more seed."


def test_extraction_failure_records_dialogue_unavailable(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path)
    manifest = run_dialogue(
        movie,
        capability=music_capability(),
        ffprobe_run=_ffprobe_runner(True),
        ffmpeg_run=_FakeExtract(fail=True),
    )
    entry = manifest["shots"][0]
    assert entry["status"] == "dialogue_unavailable"
    assert "audio decode error" in entry["reason"]


def test_voice_sample_passed_as_reference_when_worker_exposes_voice_node(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path)
    write_sources(
        movie,
        [{"id": "src-007", "name": "pip_voice.wav", "role": "character_voice", "character": "Pip", "kind": "audio"}],
    )
    manifest = run_dialogue(
        movie,
        capability=music_capability(voice_node=True),
        ffprobe_run=_ffprobe_runner(True),
        ffmpeg_run=_FakeExtract(),
    )
    entry = manifest["shots"][0]
    assert entry["voice_sample"] == "sources/src-007-pip_voice.wav"
    assert entry["voice_mode"] == "reference"
    assert entry["voice_reference"] == "sources/src-007-pip_voice.wav"
    assert entry["casting_note"] is None


def test_voice_sample_recorded_as_casting_note_when_no_voice_node(tmp_path):
    movie, plan, brief = _dialogue_movie(tmp_path)
    write_sources(
        movie,
        [{"id": "src-007", "name": "pip_voice.wav", "role": "character_voice", "character": "Pip", "kind": "audio"}],
    )
    manifest = run_dialogue(
        movie,
        capability=music_capability(voice_node=False),
        ffprobe_run=_ffprobe_runner(True),
        ffmpeg_run=_FakeExtract(),
    )
    entry = manifest["shots"][0]
    assert entry["voice_sample"] == "sources/src-007-pip_voice.wav"
    assert entry["voice_mode"] == "casting_note"
    assert entry["voice_reference"] is None
    assert "sources/src-007-pip_voice.wav" in entry["casting_note"]
    assert "casting note" in entry["casting_note"].lower()


def test_narration_voice_sample_kept_as_casting_note(tmp_path):
    movie, plan, brief = make_movie(tmp_path, dialogue=False, capabilities=music_capability())
    brief["words"]["narration"] = {
        "enabled": True,
        "voice": "warm",
        "language": "en",
        "lines": ["Long ago the garden went quiet."],
        "voice_sample": "voice/narrator.wav",
    }
    from minimax_movies.brief import write_brief

    write_brief(movie / "brief.yaml", brief)
    write_sources(
        movie,
        [{"id": "src-009", "name": "narrator.wav", "role": "narration_voice", "kind": "audio", "origin": "voice/narrator.wav"}],
    )
    manifest = run_dialogue(
        movie,
        capability=music_capability(voice_node=False),
        ffprobe_run=_ffprobe_runner(True),
        ffmpeg_run=_FakeExtract(),
    )
    narration = manifest["narration_voice"]
    assert narration["voice_sample"] == "sources/src-009-narrator.wav"
    assert narration["voice_mode"] == "casting_note"
    assert narration["casting_note"]
    assert manifest["shots"] == []
