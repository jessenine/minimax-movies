"""Local mac-studio say TTS dialogue stem synthesis (e16s01)."""

from __future__ import annotations

import types
import wave
from pathlib import Path

import pytest

from minimax_movies.audio.dialogue import run_dialogue
from minimax_movies.audio.tts import load_tts_config, synthesize_dialogue
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import AudioError
from tests.audio.conftest import make_movie, music_capability


def _wav_bytes(duration: float = 1.0, rate: int = 22050) -> bytes:
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(round(duration * rate)))
    return buf.getvalue()


class FakeRunner:
    def __init__(self, fail_on: str | None = None, duration: float = 1.0):
        self.calls: list[list[str]] = []
        self.fail_on = fail_on
        self.duration = duration

    def __call__(self, argv: list[str], timeout: float):
        self.calls.append(list(argv))
        if self.fail_on and self.fail_on in " ".join(argv):
            return types.SimpleNamespace(returncode=1, stdout="", stderr="say boom")
        if argv[0] == "scp":
            Path(argv[-1]).write_bytes(_wav_bytes(self.duration))
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")


def test_default_config_enables_macos_say_tts():
    cfg = load_workers_config()
    tts = load_tts_config(cfg)
    assert tts is not None
    assert tts["provider"] == "macos-say"
    assert tts["ssh_target"] == "mac-studio"
    assert tts["voice"] == "Samantha"
    assert tts["rate"] == 170


def test_tts_config_validation():
    with pytest.raises(AudioError) as exc:
        load_tts_config({"tts": {"enabled": True, "provider": "other", "ssh_target": "x", "voice": "v"}})
    assert "provider" in str(exc.value)
    with pytest.raises(AudioError) as exc:
        load_tts_config({"tts": {"enabled": True, "provider": "macos-say", "ssh_target": "x", "voice": ""}})
    assert "voice" in str(exc.value)
    assert load_tts_config({"tts": {"enabled": False}}) is None


def test_synthesize_dialogue_over_ssh_scp_and_cleanup(tmp_path):
    cfg = load_workers_config()
    runner = FakeRunner(duration=1.07)
    out = tmp_path / "shots" / "s04" / "dialogue.wav"
    info = synthesize_dialogue(
        "One more seed.",
        out,
        cfg,
        command_runner=runner,
        job_id_factory=lambda _text: "job1",
    )
    assert out.is_file()
    assert info["provider"] == "macos-say"
    assert info["voice"] == "Samantha"
    assert info["duration_seconds"] == pytest.approx(1.07, abs=0.01)
    assert info["text"] == "One more seed."
    assert len(runner.calls) == 3
    say_cmd = runner.calls[0][-1]
    assert runner.calls[0][0] == "ssh" and runner.calls[0][-2] == "mac-studio"
    assert "say -v Samantha --rate 170" in say_cmd
    assert "--file-format=WAVE" in say_cmd and "--data-format=LEI16@22050" in say_cmd
    assert "One more seed." in say_cmd
    assert runner.calls[1][0] == "scp"
    assert runner.calls[1][-2] == "mac-studio:/tmp/minimax-tts-job1.wav"
    assert runner.calls[2][0] == "ssh" and "rm -f" in runner.calls[2][-1]


def test_synthesize_dialogue_failure_cleans_up_and_raises(tmp_path):
    cfg = load_workers_config()
    out = tmp_path / "dialogue.wav"
    runner = FakeRunner(fail_on="say -v")
    with pytest.raises(AudioError) as exc:
        synthesize_dialogue("One more seed.", out, cfg, command_runner=runner, job_id_factory=lambda _t: "j")
    assert "say boom" in str(exc.value)
    assert not out.exists()
    assert any(c[0] == "ssh" and "rm -f" in c[-1] for c in runner.calls)


def test_synthesize_dialogue_rejects_corrupt_wav_and_cleans_part(tmp_path):
    cfg = load_workers_config()
    out = tmp_path / "dialogue.wav"

    def bad_runner(argv, timeout):
        if argv[0] == "scp":
            Path(argv[-1]).write_bytes(b"not a wav")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    with pytest.raises(AudioError) as exc:
        synthesize_dialogue("Hello.", out, cfg, command_runner=bad_runner, job_id_factory=lambda _t: "j")
    assert "not a valid WAV" in str(exc.value)
    assert not out.exists()
    assert not out.with_name(out.name + ".tts.part").exists()


def test_run_dialogue_uses_tts_stem_when_configured(tmp_path):
    movie, plan, brief = make_movie(
        tmp_path, dialogue=True, capabilities=music_capability(), clips={"s04": b"fake"}
    )
    config = {
        "tts": {
            "enabled": True,
            "provider": "macos-say",
            "ssh_target": "mac-studio",
            "voice": "Samantha",
            "rate": 170,
        }
    }
    calls = []

    def fake_tts(text, path):
        calls.append(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_wav_bytes(1.07))
        return {"provider": "macos-say", "voice": "Samantha", "duration_seconds": 1.07, "text": text}

    manifest = run_dialogue(
        movie,
        capability=music_capability(),
        config=config,
        tts_fn=fake_tts,
    )
    assert calls == ["One more seed."]
    entry = manifest["shots"][0]
    assert entry["shot"] == "s04"
    assert entry["status"] == "ready"
    assert entry["file"] == "shots/s04/dialogue.wav"
    assert entry["voice_mode"] == "tts"
    assert entry["voice_provider"] == "macos-say"
    assert entry["tts"]["duration_seconds"] == 1.07
    assert manifest["tts_provider"] == "macos-say"
    assert entry["ffmpeg_args"] is None
