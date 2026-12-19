"""Final-MP4 ASR dialogue timing verification (e16s02).

The transcriber is an external command configured under ``asr`` in config/workers.yaml; the
package itself stays stdlib+PyYAML. Decode the final MP4 audio to 16 kHz mono PCM, run the
configured transcriber, then require each expected dialogue line's words to appear in order
inside its shot window and finish before the shot ends (no truncation).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from minimax_movies.errors import AudioError

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_asr_config(config: Any) -> dict[str, Any] | None:
    section = config.get("asr") if isinstance(config, dict) else getattr(config, "asr", None)
    if section is None:
        return None
    if not isinstance(section, dict):
        raise AudioError("asr config must be a mapping")
    if not bool(section.get("enabled", False)):
        return None
    command = section.get("command")
    if (
        not isinstance(command, list)
        or not command
        or not all(isinstance(part, str) and part for part in command)
    ):
        raise AudioError("asr.command must be a non-empty list of strings")
    timeout = section.get("timeout_seconds", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or float(timeout) <= 0:
        raise AudioError("asr.timeout_seconds must be positive")
    pythonpath = section.get("pythonpath")
    if pythonpath is not None and not isinstance(pythonpath, str):
        raise AudioError("asr.pythonpath must be a string")
    return {
        "enabled": True,
        "command": list(command),
        "pythonpath": pythonpath,
        "timeout_seconds": float(timeout),
    }


def _default_decode(argv: list[str], timeout: float) -> Any:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def _grammar_phrase(text: str) -> str:
    """Normalize an expected line to lowercase words suitable for a Vosk grammar."""
    return " ".join(re.findall(r"[a-z0-9']+", str(text).lower()))


def transcribe_final_audio(
    final_path: str | Path,
    config: Any,
    *,
    decode_runner: Callable[[list[str], float], Any] | None = None,
    asr_runner: Callable[[list[str], float], Any] | None = None,
    ffmpeg_bin: str = "ffmpeg",
    grammar: list[str] | None = None,
) -> dict[str, Any]:
    asr = load_asr_config(config)
    if asr is None:
        raise AudioError("asr is disabled or not configured")
    path = Path(final_path)
    if not path.is_file() or path.stat().st_size <= 0:
        raise AudioError(f"final cut missing or empty for ASR: {path}")
    decode = decode_runner or _default_decode
    with tempfile.TemporaryDirectory(prefix="minimax-asr-") as tmpdir:
        wav = Path(tmpdir) / "final-16k.wav"
        decode_argv = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ]
        try:
            result = decode(decode_argv, float(asr["timeout_seconds"]))
        except subprocess.TimeoutExpired as exc:
            raise AudioError(f"ASR ffmpeg decode timed out: {exc}") from exc
        except OSError as exc:
            raise AudioError(f"ASR ffmpeg decode failed to start: {exc}") from exc
        if int(getattr(result, "returncode", 1)) != 0:
            detail = getattr(result, "stderr", "") or getattr(result, "stdout", "") or "no output"
            raise AudioError(f"ASR ffmpeg decode failed: {str(detail).strip()}")
        if not wav.is_file() or wav.stat().st_size <= 44:
            raise AudioError("ASR ffmpeg decode produced no audio WAV")

        argv = list(asr["command"]) + [str(wav)]
        env = os.environ.copy()
        if asr.get("pythonpath"):
            extra = str((REPO_ROOT / asr["pythonpath"]).resolve())
            env["PYTHONPATH"] = extra + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        used_grammar = None
        if grammar is not None:
            phrases = []
            for phrase in grammar:
                normalized = _grammar_phrase(phrase)
                if normalized and normalized not in phrases:
                    phrases.append(normalized)
            if not phrases:
                raise AudioError("ASR grammar must contain at least one non-empty phrase")
            env["MINIMAX_ASR_GRAMMAR"] = json.dumps(phrases)
            used_grammar = phrases
        runner = asr_runner
        try:
            if runner is None:
                result = subprocess.run(
                    argv,
                    capture_output=True,
                    text=True,
                    timeout=asr["timeout_seconds"],
                    cwd=str(REPO_ROOT),
                    env=env,
                )
            else:
                result = runner(argv, asr["timeout_seconds"])
        except subprocess.TimeoutExpired as exc:
            raise AudioError(f"ASR command timed out: {exc}") from exc
        except OSError as exc:
            raise AudioError(f"ASR command failed to start: {exc}") from exc
        if int(getattr(result, "returncode", 1)) != 0:
            detail = getattr(result, "stderr", "") or getattr(result, "stdout", "") or "no output"
            raise AudioError(f"ASR command failed: {str(detail).strip()}")
        stdout = getattr(result, "stdout", "")
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        try:
            data = json.loads(str(stdout).strip())
        except (TypeError, ValueError) as exc:
            raise AudioError(f"ASR command returned invalid JSON: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("words"), list):
            raise AudioError("ASR JSON must contain a words list")
        words = []
        for index, item in enumerate(data["words"]):
            if not isinstance(item, dict):
                raise AudioError(f"ASR words[{index}] must be an object")
            word = str(item.get("word") or "").strip()
            if not word:
                raise AudioError(f"ASR words[{index}] has no word")
            try:
                start = float(item.get("start", 0.0))
                end = float(item.get("end", 0.0))
            except (TypeError, ValueError) as exc:
                raise AudioError(f"ASR words[{index}] timing invalid") from exc
            if end < start:
                raise AudioError(f"ASR words[{index}] end < start")
            words.append({"word": word, "start": start, "end": end, "conf": float(item.get("conf", 0.0))})
        return {
            "text": str(data.get("text") or " ".join(w["word"] for w in words)).strip(),
            "words": words,
            "duration_seconds": float(data.get("duration_seconds") or 0.0),
            "grammar": list(used_grammar or []),
        }


def _tokens(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9']+", text.lower()) if tok]


def _canonical_token(token: str) -> str:
    """Comparison form tolerant of the Vosk lexicon's trailing silent-e variants.

    Small Vosk models contain e.g. "fairchild" but not "fairchilde"; the transcriber maps an
    out-of-vocabulary trailing-e word to its lexicon form, so the matcher compares the same
    trailing-e-normalized form on both sides while still requiring every expected token.
    """
    if len(token) >= 5 and token.endswith("e"):
        return token[:-1]
    return token


def _expected_line(shot: dict[str, Any]) -> str:
    entries = (shot.get("audio") or {}).get("dialogue") or []
    parts = []
    for entry in entries:
        if isinstance(entry, dict) and str(entry.get("line") or "").strip():
            parts.append(str(entry["line"]).strip())
        elif isinstance(entry, str) and entry.strip():
            parts.append(entry.strip())
    return " ".join(parts).strip()


def verify_dialogue_transcript(
    transcript: dict[str, Any],
    checks: list[dict[str, Any]],
    expectations: dict[str, str],
    *,
    timing_tolerance_seconds: float = 0.35,
) -> dict[str, Any]:
    words = transcript.get("words") or []
    normalized = [
        [_canonical_token(tok) for tok in _tokens(str(w["word"]))] for w in words
    ]
    checks_out: list[dict[str, Any]] = []
    failures: list[str] = []
    for check in checks:
        shot = str(check["shot"])
        expected = str(expectations.get(shot) or "").strip()
        expected_tokens = _tokens(expected)
        if not expected_tokens:
            raise AudioError(f"ASR verification: shot {shot} has no expected dialogue text")
        expected_normalized = [_canonical_token(tok) for tok in expected_tokens]
        offset = float(check["offset_seconds"])
        shot_end = offset + float(check["shot_duration_seconds"])
        match_start = None
        for start_index in range(len(normalized)):
            if normalized[start_index:start_index + len(expected_normalized)] == [
                [tok] for tok in expected_normalized
            ]:
                match_start = start_index
                break
        if match_start is None:
            failures.append(
                f"shot {shot}: expected {expected!r} not found in ASR text {transcript.get('text')!r}"
            )
            checks_out.append(
                {
                    "shot": shot,
                    "expected_text": expected,
                    "matched": False,
                    "detected_text": transcript.get("text") or "",
                    "expected_offset_seconds": offset,
                    "shot_end_seconds": shot_end,
                }
            )
            continue
        matched_words = words[match_start:match_start + len(expected_tokens)]
        detected_start = float(matched_words[0]["start"])
        detected_end = float(matched_words[-1]["end"])
        in_window = (
            detected_start >= offset - timing_tolerance_seconds
            and detected_end <= shot_end + timing_tolerance_seconds
        )
        contained = detected_end <= shot_end + 1e-3
        ok = in_window and contained
        record = {
            "shot": shot,
            "expected_text": expected,
            "matched": True,
            "detected_text": " ".join(w["word"] for w in matched_words),
            "expected_offset_seconds": offset,
            "detected_start_seconds": detected_start,
            "detected_end_seconds": detected_end,
            "shot_end_seconds": shot_end,
            "timing_ok": in_window,
            "contained": contained,
            "ok": ok,
        }
        checks_out.append(record)
        if not ok:
            failures.append(
                f"shot {shot}: ASR timing {detected_start:.3f}-{detected_end:.3f}s outside "
                f"expected window {offset:.3f}-{shot_end:.3f}s"
            )
    result = {
        "status": "passed" if not failures else "failed",
        "text": transcript.get("text") or "",
        "duration_seconds": float(transcript.get("duration_seconds") or 0.0),
        "checks": checks_out,
        "failures": failures,
    }
    if failures:
        raise AudioError("ASR dialogue verification failed: " + "; ".join(failures))
    return result


def verify_final_dialogue(
    final_path: str | Path,
    included_shots: list[dict[str, Any]],
    checks: list[dict[str, Any]],
    config: Any,
    *,
    decode_runner: Callable[[list[str], float], Any] | None = None,
    asr_runner: Callable[[list[str], float], Any] | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> dict[str, Any]:
    asr = load_asr_config(config)
    if asr is None:
        raise AudioError("asr is disabled or not configured")
    if not checks:
        return {"status": "skipped", "reason": "no dialogue checks", "checks": []}
    expectations = {str(shot.get("id")): _expected_line(shot) for shot in included_shots}
    grammar: list[str] = []
    for check in checks:
        line = _grammar_phrase(expectations.get(str(check.get("shot")) or ""))
        if line and line not in grammar:
            grammar.append(line)
    transcript = transcribe_final_audio(
        final_path,
        config,
        decode_runner=decode_runner,
        asr_runner=asr_runner,
        ffmpeg_bin=ffmpeg_bin,
        grammar=grammar,
    )
    verified = verify_dialogue_transcript(transcript, checks, expectations)
    return {
        "status": verified["status"],
        "provider": "external-asr",
        "command": list(asr["command"]),
        "grammar": grammar,
        "text": verified["text"],
        "duration_seconds": verified["duration_seconds"],
        "checks": verified["checks"],
        "failures": verified["failures"],
    }
