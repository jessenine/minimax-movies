"""Voice performance and pronunciation QA (voice-qa-v1).

Analyzes the clean dialogue stem with stdlib audio features (speaking rate, RMS/energy, pitch
contour and first/second-half progression), compares those features to the supplied reference
recording when available, and validates the ASR transcript including proper-name pronunciation
review (e.g. Fairchilde -> fairchild lexicon alias).
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from minimax_movies.audio.asr import (
    _canonical_token,
    _tokens,
    load_asr_config,
    transcribe_final_audio,
)
from minimax_movies.brief import load_brief
from minimax_movies.errors import AudioError

VOICE_QA_VERSION = "voice-qa-v1"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _read_wav_mono(path: Path) -> tuple[list[float], int]:
    try:
        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
    except (wave.Error, OSError, EOFError) as exc:
        raise AudioError(f"cannot read WAV for voice QA: {path}: {exc}") from exc
    if rate <= 0 or channels <= 0 or width != 2:
        raise AudioError(f"voice QA needs 16-bit PCM WAV: {path}")
    import array

    samples = array.array("h")
    samples.frombytes(frames)
    if channels > 1:
        mono = []
        for i in range(0, len(samples), channels):
            mono.append(sum(samples[i : i + channels]) / channels / 32768.0)
        return mono, rate
    return [s / 32768.0 for s in samples], rate


def _resample_to_16k(samples: list[float], rate: int) -> tuple[list[float], int]:
    if rate == 16000:
        return samples, 16000
    if rate <= 0:
        return [], 16000
    ratio = rate / 16000.0
    out_len = max(1, int(len(samples) / ratio))
    out = []
    for index in range(out_len):
        src = index * ratio
        lo = int(src)
        hi = min(len(samples) - 1, lo + 1)
        frac = src - lo
        out.append(samples[lo] * (1 - frac) + samples[hi] * frac)
    return out, 16000


def _rms(samples: list[float]) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def _db(value: float) -> float:
    return 20.0 * math.log10(max(value, 1e-9))


def _estimate_pitch(frame: list[float], sr: int = 16000) -> float | None:
    if len(frame) < 160:
        return None
    mean = sum(frame) / len(frame)
    centered = [x - mean for x in frame]
    energy = sum(x * x for x in centered)
    if energy <= 1e-6:
        return None
    min_lag = max(20, int(sr / 400))  # 400 Hz ceiling
    max_lag = min(len(centered) - 1, int(sr / 80))  # 80 Hz floor
    best_lag = None
    best_corr = 0.0
    for lag in range(min_lag, max_lag + 1):
        corr = 0.0
        limit = len(centered) - lag
        for i in range(0, limit, 2):
            corr += centered[i] * centered[i + lag]
        normalizer = energy / 2.0
        score = corr / max(normalizer, 1e-9)
        if score > best_corr:
            best_corr = score
            best_lag = lag
    if best_lag is None or best_corr < 0.25:
        return None
    return sr / float(best_lag)


def analyze_audio_file(path: str | Path) -> dict[str, Any]:
    """Return deterministic audio metrics for a WAV file."""
    samples, rate = _read_wav_mono(Path(path))
    if not samples:
        raise AudioError(f"voice QA WAV is empty: {path}")
    mono16, sr = _resample_to_16k(samples, rate)
    duration = len(mono16) / float(sr)
    rms = _rms(mono16)
    peak = max(abs(x) for x in mono16)
    crossings = sum(
        1 for a, b in zip(mono16, mono16[1:]) if (a < 0 <= b) or (a >= 0 > b)
    )
    frame_size = 512
    hop = 512
    pitches: list[dict[str, float]] = []
    frame_rms: list[tuple[float, float]] = []
    for start in range(0, max(1, len(mono16) - frame_size + 1), hop):
        frame = mono16[start : start + frame_size]
        if len(frame) < frame_size:
            break
        level = _rms(frame)
        frame_rms.append((start / float(sr), level))
        if level > max(rms * 0.25, 0.004):
            hz = _estimate_pitch(frame, sr)
            if hz is not None:
                pitches.append({"time": round(start / float(sr), 3), "hz": round(hz, 2)})
    half = len(mono16) // 2
    first_rms = _rms(mono16[:half])
    second_rms = _rms(mono16[half:])
    pitch_values = [p["hz"] for p in pitches]
    first_pitch = [p["hz"] for p in pitches if p["time"] < duration / 2.0]
    second_pitch = [p["hz"] for p in pitches if p["time"] >= duration / 2.0]
    mean_first = sum(first_pitch) / len(first_pitch) if first_pitch else None
    mean_second = sum(second_pitch) / len(second_pitch) if second_pitch else None
    pitch_change = None
    if mean_first and mean_second and mean_first > 0 and mean_second > 0:
        pitch_change = 12.0 * math.log2(mean_second / mean_first)
    return {
        "duration_seconds": round(duration, 4),
        "sample_rate_hz": sr,
        "rms": round(rms, 6),
        "rms_db": round(_db(rms), 3),
        "peak": round(peak, 6),
        "zero_crossings": crossings,
        "voiced_frames": len(pitches),
        "frame_count": len(frame_rms),
        "pitch_contour_hz": pitches,
        "pitch_mean_hz": round(sum(pitch_values) / len(pitch_values), 2) if pitch_values else None,
        "pitch_min_hz": round(min(pitch_values), 2) if pitch_values else None,
        "pitch_max_hz": round(max(pitch_values), 2) if pitch_values else None,
        "first_half_pitch_mean_hz": round(mean_first, 2) if mean_first else None,
        "second_half_pitch_mean_hz": round(mean_second, 2) if mean_second else None,
        "pitch_change_semitones": round(pitch_change, 3) if pitch_change is not None else None,
        "first_half_rms": round(first_rms, 6),
        "second_half_rms": round(second_rms, 6),
        "dynamic_change_db": round(_db(second_rms) - _db(first_rms), 3),
    }


def _decode_reference_audio(reference_path: Path, tmpdir: Path) -> Path:
    if reference_path.suffix.lower() == ".wav":
        return reference_path
    out = tmpdir / "reference-16k.wav"
    argv = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(reference_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        "-t",
        "20",
        str(out),
    ]
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AudioError(f"voice QA reference decode failed: {exc}") from exc
    if result.returncode != 0 or not out.is_file() or out.stat().st_size <= 44:
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        raise AudioError(f"voice QA reference decode failed: {detail}")
    return out


def compare_to_reference(
    dialogue: dict[str, Any], reference: dict[str, Any]
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "reference_duration_seconds": reference["duration_seconds"],
        "reference_pitch_mean_hz": reference["pitch_mean_hz"],
        "reference_pitch_range_hz": [
            reference["pitch_min_hz"],
            reference["pitch_max_hz"],
        ],
        "reference_rms_db": reference["rms_db"],
        "reference_voiced_fraction": round(
            reference["voiced_frames"] / max(1, reference["frame_count"]), 3
        ),
        "pitch_mean_delta_hz": None,
        "pitch_mean_delta_semitones": None,
        "pitch_range_ratio": None,
        "rms_delta_db": round(dialogue["rms_db"] - reference["rms_db"], 3),
        "pitch_similarity": None,
    }
    dp, rp = dialogue["pitch_mean_hz"], reference["pitch_mean_hz"]
    if dp and rp and dp > 0 and rp > 0:
        semitones = 12.0 * math.log2(dp / rp)
        out["pitch_mean_delta_hz"] = round(dp - rp, 2)
        out["pitch_mean_delta_semitones"] = round(semitones, 3)
        out["pitch_similarity"] = round(max(0.0, 1.0 - abs(semitones) / 12.0), 3)
    if dialogue["pitch_min_hz"] and dialogue["pitch_max_hz"] and rp:
        d_range = dialogue["pitch_max_hz"] - dialogue["pitch_min_hz"]
        r_range = (reference["pitch_max_hz"] or rp) - (reference["pitch_min_hz"] or rp)
        if r_range > 0:
            out["pitch_range_ratio"] = round(d_range / r_range, 3)
    return out


def evaluate_pronunciation(
    expected_line: str, transcript: dict[str, Any] | None
) -> dict[str, Any]:
    if transcript is None:
        return {
            "status": "not_checked",
            "expected": expected_line,
            "transcript": None,
            "review_required": False,
            "alias_matches": [],
            "details": "no ASR transcript supplied",
        }
    words = transcript.get("words") or []
    observed = [str(w.get("word") or "") for w in words]
    expected_tokens = _tokens(expected_line)
    observed_tokens = [tok for word in observed for tok in _tokens(word)]
    expected_canon = [_canonical_token(t) for t in expected_tokens]
    observed_canon = [_canonical_token(t) for t in observed_tokens]
    found_at = None
    for start in range(len(observed_canon) - len(expected_canon) + 1):
        if observed_canon[start : start + len(expected_canon)] == expected_canon:
            found_at = start
            break
    alias_matches: list[dict[str, str]] = []
    if found_at is not None:
        for expected_token, actual_token in zip(
            expected_tokens, observed_tokens[found_at : found_at + len(expected_tokens)]
        ):
            if expected_token != actual_token:
                alias_matches.append(
                    {
                        "expected": expected_token,
                        "heard": actual_token,
                        "canonical": _canonical_token(expected_token),
                    }
                )
    if found_at is None:
        return {
            "status": "mismatch",
            "expected": expected_line,
            "transcript": str(transcript.get("text") or " ".join(observed)),
            "review_required": True,
            "alias_matches": [],
            "details": "expected dialogue words were not found in the ASR transcript",
        }
    status = "alias_review_required" if alias_matches else "matched"
    return {
        "status": status,
        "expected": expected_line,
        "transcript": str(transcript.get("text") or " ".join(observed)),
        "review_required": bool(alias_matches),
        "alias_matches": alias_matches,
        "details": (
            "proper-name spelling differs from the ASR lexicon form; manual pronunciation review "
            "recommended"
            if alias_matches
            else "expected words matched the ASR transcript"
        ),
    }


def evaluate_voice(
    dialogue_path: str | Path,
    expected_line: str,
    *,
    reference_audio_path: str | Path | None = None,
    transcript: dict[str, Any] | None = None,
) -> dict[str, Any]:
    dialogue = analyze_audio_file(dialogue_path)
    words = _tokens(expected_line)
    speaking_rate = round(len(words) / dialogue["duration_seconds"] * 60.0, 1)
    reference_metrics: dict[str, Any] | None = None
    comparison: dict[str, Any] | None = None
    if reference_audio_path is not None:
        ref_path = Path(reference_audio_path)
        if ref_path.is_file():
            with tempfile.TemporaryDirectory(prefix="minimax-voice-qa-") as tmp:
                decoded = _decode_reference_audio(ref_path, Path(tmp))
                reference_metrics = analyze_audio_file(decoded)
            comparison = compare_to_reference(dialogue, reference_metrics)
        else:
            raise AudioError(f"voice QA reference audio missing: {ref_path}")
    pronunciation = evaluate_pronunciation(expected_line, transcript)
    performance = {
        "speaking_rate_wpm": speaking_rate,
        "word_count": len(words),
        "pitch_change_semitones": dialogue["pitch_change_semitones"],
        "dynamic_change_db": dialogue["dynamic_change_db"],
        "pitch_contour_hz": dialogue["pitch_contour_hz"],
        "progression": {
            "first_half_pitch_mean_hz": dialogue["first_half_pitch_mean_hz"],
            "second_half_pitch_mean_hz": dialogue["second_half_pitch_mean_hz"],
            "pitch_changed": dialogue["pitch_change_semitones"] is not None
            and abs(dialogue["pitch_change_semitones"]) >= 0.5,
            "dynamic_changed": abs(dialogue["dynamic_change_db"]) >= 0.5,
        },
    }
    failures: list[str] = []
    if pronunciation["status"] == "mismatch":
        failures.append(pronunciation["details"])
    status = "passed" if not failures else "failed"
    return {
        "schema_version": 1,
        "provider": "voice-qa-v1",
        "prompt_version": VOICE_QA_VERSION,
        "status": status,
        "expected_line": expected_line,
        "dialogue": {
            "duration_seconds": dialogue["duration_seconds"],
            "rms_db": dialogue["rms_db"],
            "peak": dialogue["peak"],
            "pitch_mean_hz": dialogue["pitch_mean_hz"],
            "pitch_min_hz": dialogue["pitch_min_hz"],
            "pitch_max_hz": dialogue["pitch_max_hz"],
            "pitch_change_semitones": dialogue["pitch_change_semitones"],
            "first_half_pitch_mean_hz": dialogue["first_half_pitch_mean_hz"],
            "second_half_pitch_mean_hz": dialogue["second_half_pitch_mean_hz"],
            "dynamic_change_db": dialogue["dynamic_change_db"],
            "speaking_rate_wpm": speaking_rate,
        },
        "performance": performance,
        "reference_comparison": comparison,
        "pronunciation": pronunciation,
        "failures": failures,
    }


def run_voice_qa(
    movie_dir: str | Path,
    config: Any | None = None,
    *,
    transcript: dict[str, Any] | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    import yaml

    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file() or not brief_path.is_file():
        raise AudioError(f"movie workspace missing plan.yaml/brief.yaml: {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    load_brief(brief_path)
    shot = None
    for candidate in plan.get("shots") or []:
        if candidate.get("audio", {}).get("dialogue"):
            shot = candidate
            break
    if shot is None:
        raise AudioError("voice QA needs a shot with mapped dialogue")
    shot_id = str(shot.get("id"))
    dialogue_path = movie / "shots" / shot_id / "dialogue.wav"
    if not dialogue_path.is_file():
        raise AudioError(f"dialogue stem missing: {dialogue_path}")
    expected = " ".join(
        str(line.get("line") or "").strip()
        for line in (shot.get("audio", {}).get("dialogue") or [])
        if isinstance(line, dict) and str(line.get("line") or "").strip()
    )
    if not expected:
        raise AudioError(f"shot {shot_id} has no expected dialogue line")
    ref_audio: Path | None = None
    manifest_path = movie / "sources" / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
        for entry in manifest.get("sources") or []:
            if (
                isinstance(entry, dict)
                and entry.get("status") == "ingested"
                and entry.get("role") == "character_voice"
                and entry.get("local")
            ):
                candidate = movie / str(entry["local"])
                if candidate.is_file():
                    ref_audio = candidate
                    break
    asr_transcript = transcript
    if asr_transcript is None and config is not None and load_asr_config(config) is not None:
        asr_transcript = transcribe_final_audio(
            dialogue_path,
            config,
            grammar=[" ".join(_tokens(expected))],
        )
    report = evaluate_voice(
        dialogue_path,
        expected,
        reference_audio_path=ref_audio,
        transcript=asr_transcript,
    )
    report["movie"] = str((yaml.safe_load(brief_path.read_text(encoding="utf-8")).get("movie") or {}).get("slug") or movie.name)
    report["shot"] = shot_id
    report["dialogue_file"] = f"shots/{shot_id}/dialogue.wav"
    report["reference_audio"] = (
        str(ref_audio.relative_to(movie)).replace("\\", "/") if ref_audio else None
    )
    if write_report:
        audio_dir = movie / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        path = audio_dir / "voice_qa.json"
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    return report
