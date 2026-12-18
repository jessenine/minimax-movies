"""Local TTS dialogue stem synthesis via macOS `say` on mac-studio (e16s01).

The dialogue stem is a clean 22.05 kHz mono PCM WAV, independent of generated clip audio.
Tests inject a command runner that records ssh/scp argv lists; no test touches the network.
"""

from __future__ import annotations

import posixpath
import shlex
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any, Callable

from minimax_movies.errors import AudioError

CommandRunner = Callable[[list[str], float], Any]


def _default_runner(argv: list[str], timeout: float) -> Any:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def load_tts_config(config: Any) -> dict[str, Any] | None:
    section = config.get("tts") if isinstance(config, dict) else getattr(config, "tts", None)
    if section is None:
        return None
    if not isinstance(section, dict):
        raise AudioError("tts config must be a mapping")
    if not bool(section.get("enabled", False)):
        return None
    provider = str(section.get("provider") or "").strip()
    if provider != "macos-say":
        raise AudioError(f"unsupported tts provider {provider!r}; expected 'macos-say'")
    target = str(section.get("ssh_target") or "").strip()
    if not target:
        raise AudioError("tts.ssh_target must be non-empty")
    voice = str(section.get("voice") or "").strip()
    if not voice:
        raise AudioError("tts.voice must be non-empty")
    options = section.get("ssh_options") or []
    if not isinstance(options, list):
        raise AudioError("tts.ssh_options must be a list")
    rate = section.get("rate", 170)
    if isinstance(rate, bool) or not isinstance(rate, int) or rate <= 0:
        raise AudioError("tts.rate must be a positive integer")
    timeout = section.get("timeout_seconds", 90)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or float(timeout) <= 0:
        raise AudioError("tts.timeout_seconds must be positive")
    return {
        "enabled": True,
        "provider": provider,
        "ssh_target": target,
        "ssh_options": [str(x) for x in options],
        "voice": voice,
        "rate": rate,
        "timeout_seconds": float(timeout),
    }


def _wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate()
            frames = wav.getnframes()
            if rate <= 0:
                raise ValueError("invalid sample rate")
            duration = frames / float(rate)
            if duration <= 0:
                raise ValueError("zero-duration audio")
            return duration
    except (wave.Error, OSError, EOFError, ValueError) as exc:
        raise AudioError(f"TTS output is not a valid WAV: {path.name} ({exc})") from exc


def synthesize_dialogue(
    text: str,
    output_path: str | Path,
    config: Any,
    *,
    command_runner: CommandRunner | None = None,
    job_id_factory: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Synthesize one dialogue line into a clean WAV stem on mac-studio."""
    tts = load_tts_config(config)
    if tts is None:
        raise AudioError("tts is disabled or not configured")
    line = str(text or "").strip()
    if not line:
        raise AudioError("dialogue text is empty")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    job_id = (job_id_factory or (lambda _text: uuid.uuid4().hex[:8]))(line)
    remote = posixpath.join("/tmp", f"minimax-tts-{job_id}.wav")
    tmp = out.with_name(out.name + ".tts.part")
    if tmp.exists():
        tmp.unlink()
    runner = command_runner or _default_runner

    def run(argv: list[str], timeout: float | None = None) -> Any:
        try:
            result = runner(argv, float(timeout or tts["timeout_seconds"]))
        except subprocess.TimeoutExpired as exc:
            raise AudioError(f"tts {argv[0]} timed out: {exc}") from exc
        except OSError as exc:
            raise AudioError(f"tts {argv[0]} failed to start: {exc}") from exc
        rc = int(getattr(result, "returncode", 1))
        if rc != 0:
            detail = (
                getattr(result, "stderr", "") or getattr(result, "stdout", "") or "no output"
            )
            if isinstance(detail, bytes):
                detail = detail.decode("utf-8", errors="replace")
            raise AudioError(f"tts {argv[0]} failed (rc={rc}): {str(detail).strip()}")
        return result

    def ssh_prefix() -> list[str]:
        argv = ["ssh"]
        for option in tts["ssh_options"]:
            argv.extend(["-o", option])
        return argv

    say_cmd = (
        f"say -v {shlex.quote(tts['voice'])} --rate {tts['rate']} "
        f"--file-format=WAVE --data-format=LEI16@22050 "
        f"-o {shlex.quote(remote)} {shlex.quote(line)}"
    )
    created = False
    primary_error: BaseException | None = None
    cleanup_error: BaseException | None = None
    try:
        created = True
        run(ssh_prefix() + [tts["ssh_target"], say_cmd])
        scp_argv = ["scp"]
        for option in tts["ssh_options"]:
            scp_argv.extend(["-o", option])
        scp_argv.extend([f"{tts['ssh_target']}:{remote}", str(tmp)])
        run(scp_argv, timeout=tts["timeout_seconds"])
        if not tmp.is_file() or tmp.stat().st_size <= 0:
            raise AudioError(f"tts produced no dialogue WAV for: {line}")
    except BaseException as exc:
        primary_error = exc
    finally:
        if created:
            try:
                run(ssh_prefix() + [tts["ssh_target"], f"rm -f {shlex.quote(remote)}"])
            except BaseException as exc:
                cleanup_error = exc
        if primary_error is not None or cleanup_error is not None:
            if tmp.exists():
                tmp.unlink()
        if primary_error is not None:
            raise primary_error
        if cleanup_error is not None:
            raise cleanup_error
    try:
        duration = _wav_duration(tmp)
        tmp.replace(out)
    except AudioError:
        if tmp.exists():
            tmp.unlink()
        raise
    except OSError as exc:
        if tmp.exists():
            tmp.unlink()
        raise AudioError(f"failed to store dialogue stem: {exc}") from exc
    return {
        "provider": tts["provider"],
        "voice": tts["voice"],
        "voice_mode": "tts",
        "duration_seconds": round(duration, 3),
        "text": line,
        "job_id": job_id,
    }
