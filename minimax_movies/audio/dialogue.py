"""Dialogue-to-shot mapping, dialogue.wav exposure and voice provenance."""

from __future__ import annotations

import copy
import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.audio.tts import load_tts_config, synthesize_dialogue
from minimax_movies.brief import load_brief
from minimax_movies.errors import AudioError
from minimax_movies.storyboard.stills import load_sources_manifest

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "when", "while", "into", "onto", "over",
    "under", "with", "from", "that", "this", "then", "there", "here", "of", "to",
    "in", "on", "at", "as", "is", "are", "was", "were", "be", "by", "for", "it",
    "its", "his", "her", "their", "he", "she", "they", "we", "you", "i", "me",
    "my", "our", "your", "up", "down", "out", "off", "again", "about", "after",
    "before", "between", "through", "during", "without", "within", "along", "across",
}


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if token not in STOPWORDS
    }


def map_dialogue_to_shots(plan: dict[str, Any], brief: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Map words.dialogue lines to shots via shot_hint (shot id or keywords) or beat order."""
    shots = [s for s in (plan.get("shots") or []) if isinstance(s, dict)]
    mapping: dict[str, list[dict[str, Any]]] = {str(s.get("id")): [] for s in shots}
    dialogue_lines = (brief.get("words") or {}).get("dialogue") or []
    if not shots or not dialogue_lines:
        return mapping
    for index, line in enumerate(dialogue_lines):
        if not isinstance(line, dict):
            continue
        hint = str(line.get("shot_hint") or "").strip()
        target = None
        mapped_by = "beat_order"
        if hint and re.fullmatch(r"s\d+", hint.lower()):
            target = next(
                (s for s in shots if str(s.get("id")).lower() == hint.lower()), None
            )
            if target is not None:
                mapped_by = "shot_id"
        if target is None and hint:
            hint_tokens = _tokens(hint)
            best = None
            best_score = 0
            for shot in shots:
                shot_tokens = _tokens(f"{shot.get('action', '')} {shot.get('prompt', '')}")
                score = len(hint_tokens & shot_tokens)
                if score > best_score:
                    best_score = score
                    best = shot
            if best is not None and best_score > 0:
                target = best
                mapped_by = "hint"
        if target is None:
            target = shots[index % len(shots)]
            mapped_by = "beat_order"
        target_id = str(target.get("id"))
        mapping[target_id].append(
            {
                "speaker": line.get("speaker"),
                "line": line.get("line"),
                "shot_hint": line.get("shot_hint"),
                "mapped_by": mapped_by,
                "shot": target_id,
            }
        )
    return mapping


def apply_dialogue_mapping(plan: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of plan with each shot's audio.dialogue expectations replaced by the mapping."""
    updated = copy.deepcopy(plan)
    mapping = map_dialogue_to_shots(plan, brief)
    for shot in updated.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        shot_id = str(shot.get("id"))
        audio = shot.setdefault("audio", {})
        if not isinstance(audio, dict):
            audio = {}
            shot["audio"] = audio
        audio["dialogue"] = list(mapping.get(shot_id) or [])
    return updated


def _has_voice_node(capability: dict[str, Any] | None) -> bool:
    if not isinstance(capability, dict):
        return False
    nodes_present = capability.get("nodes_present")
    if not isinstance(nodes_present, dict):
        return False
    for name, present in nodes_present.items():
        if not present:
            continue
        lowered = str(name).lower()
        if any(marker in lowered for marker in ("tts", "voice", "speech")):
            return True
    return False


def _voice_record(
    local_rel: str | None,
    capability: dict[str, Any] | None,
    label: str,
) -> dict[str, Any]:
    if not local_rel:
        return {
            "voice_sample": None,
            "voice_mode": None,
            "voice_reference": None,
            "casting_note": None,
        }
    if _has_voice_node(capability):
        return {
            "voice_sample": local_rel,
            "voice_mode": "reference",
            "voice_reference": local_rel,
            "casting_note": None,
        }
    return {
        "voice_sample": local_rel,
        "voice_mode": "casting_note",
        "voice_reference": None,
        "casting_note": (
            f"{label} voice sample {local_rel} kept as a casting note "
            "(no TTS/voice node on the probed worker)"
        ),
    }


def _find_voice_entry(
    entries: list[dict[str, Any]], *, role: str, character: str | None = None
) -> dict[str, Any] | None:
    for entry in entries:
        if entry.get("status") != "ingested":
            continue
        if entry.get("role") != role:
            continue
        if character is not None and str(entry.get("character") or "") != str(character):
            continue
        if entry.get("local"):
            return entry
    return None


def _probe_has_audio(
    clip_path: Path,
    *,
    ffprobe_bin: str,
    ffprobe_run: Callable[[list[str]], tuple[int, str, str]] | None,
) -> tuple[bool, str | None]:
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(clip_path),
    ]
    if ffprobe_run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"ffprobe failed to run on clip: {exc}"
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = ffprobe_run(cmd)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        return False, f"ffprobe failed on clip: {detail}"
    try:
        data = json.loads(stdout)
    except (TypeError, ValueError) as exc:
        return False, f"ffprobe returned invalid JSON for clip: {exc}"
    streams = data.get("streams") if isinstance(data, dict) else None
    streams = [s for s in (streams or []) if isinstance(s, dict)]
    return any(s.get("codec_type") == "audio" for s in streams), None


def _extract_dialogue(
    clip_path: Path,
    out_path: Path,
    *,
    ffmpeg_bin: str,
    ffmpeg_run: Callable[[list[str]], tuple[int, str, str]] | None,
) -> tuple[bool, str | None, list[str]]:
    args = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(clip_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        str(out_path),
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if ffmpeg_run is None:
        try:
            completed = subprocess.run(args, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"ffmpeg dialogue extraction failed to run: {exc}", args
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = ffmpeg_run(args)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        return False, f"ffmpeg dialogue extraction failed: {detail}", args
    if not out_path.is_file() or out_path.stat().st_size <= 0:
        if out_path.is_file():
            out_path.unlink()
        return False, f"ffmpeg dialogue extraction produced no file: {out_path}", args
    return True, None, args


def run_dialogue(
    movie_dir: str | Path,
    config=None,
    *,
    capability: dict[str, Any] | None = None,
    ffprobe_run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    ffmpeg_run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    ffprobe_bin: str = "ffprobe",
    ffmpeg_bin: str = "ffmpeg",
    tts_fn: Callable[[str, Path], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Map dialogue to shots, expose dialogue.wav where possible and record provenance."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(f"plan.yaml not found in {movie}; run `minimax_movies plan` first")
    if not brief_path.is_file():
        raise FileNotFoundError(f"brief.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise AudioError(f"plan.yaml in {movie} must be a mapping")
    brief = load_brief(brief_path)
    slug = str((brief.get("movie") or {}).get("slug") or movie.name)
    tts_config = load_tts_config(config, profile=slug) if config is not None else None

    if capability is None:
        cap_path = movie / "capabilities.json"
        capability = {}
        if cap_path.is_file():
            try:
                loaded = json.loads(cap_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    capability = loaded
            except ValueError:
                capability = {}
    mapping = map_dialogue_to_shots(plan, brief)
    entries = load_sources_manifest(movie)

    narration_voice: dict[str, Any] | None = None
    narration = (brief.get("words") or {}).get("narration")
    if isinstance(narration, dict) and narration.get("voice_sample"):
        voice_entry = _find_voice_entry(entries, role="narration_voice")
        if voice_entry is not None:
            narration_voice = _voice_record(
                str(voice_entry.get("local")), capability, "Narration"
            )

    shot_results: list[dict[str, Any]] = []
    for shot in plan.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        shot_id = str(shot.get("id"))
        expected = mapping.get(shot_id) or []
        if not expected:
            continue
        dialog_entries = shot.get("audio", {}).get("dialogue") or expected
        speakers = [str(e.get("speaker")) for e in expected if e.get("speaker")]
        voice_sample_entry = _find_voice_entry(
            entries, role="character_voice", character=speakers[0] if speakers else None
        )
        voice_info = _voice_record(
            str(voice_sample_entry.get("local")) if voice_sample_entry else None,
            capability,
            speakers[0] if speakers else "Speaker",
        )

        clip_path = movie / "shots" / shot_id / "clip.mp4"
        dialogue_path = movie / "shots" / shot_id / "dialogue.wav"
        file_rel: str | None = None
        reason: str | None = None
        status = "dialogue_unavailable"
        ffmpeg_args: list[str] | None = None
        tts_info: dict[str, Any] | None = None
        if tts_config is not None:
            line_texts = [
                str(e.get("line") or "").strip()
                for e in (expected or dialog_entries)
                if isinstance(e, dict) and str(e.get("line") or "").strip()
            ]
            text = " ".join(line_texts)
            try:
                if tts_fn is not None:
                    tts_info = tts_fn(text, dialogue_path)
                else:
                    tts_info = synthesize_dialogue(text, dialogue_path, config, profile=slug)
                status = "ready"
                file_rel = f"shots/{shot_id}/dialogue.wav"
                voice_info = {
                    **voice_info,
                    "voice_mode": tts_info.get("voice_mode") or "tts",
                    "voice_provider": tts_info.get("provider"),
                    "voice_name": tts_info.get("voice"),
                    "voice_reference": tts_info.get("voice_reference")
                    or voice_info.get("voice_reference"),
                }
            except AudioError as exc:
                status = "dialogue_unavailable"
                reason = str(exc)
                tts_info = None
        if not clip_path.is_file() or clip_path.stat().st_size <= 0:
            if tts_config is None:
                reason = f"clip missing or empty for shot {shot_id}: {clip_path}"
        elif tts_config is None:
            has_audio, probe_error = _probe_has_audio(
                clip_path, ffprobe_bin=ffprobe_bin, ffprobe_run=ffprobe_run
            )
            if probe_error is not None:
                reason = probe_error
            elif not has_audio:
                reason = "clip has no audio stream"
            else:
                ok, extract_error, ffmpeg_args = _extract_dialogue(
                    clip_path,
                    dialogue_path,
                    ffmpeg_bin=ffmpeg_bin,
                    ffmpeg_run=ffmpeg_run,
                )
                if ok:
                    status = "ready"
                    file_rel = f"shots/{shot_id}/dialogue.wav"
                else:
                    reason = extract_error or "dialogue extraction failed"

        entry = {
            "shot": shot_id,
            "expected": expected,
            "status": status,
            "file": file_rel,
            "reason": reason,
            "ffmpeg_args": ffmpeg_args,
            "tts": tts_info,
            **voice_info,
        }
        shot_results.append(entry)

        meta_path = movie / "shots" / shot_id / "shot.json"
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except ValueError:
                meta = {}
        meta["dialogue"] = {
            "expected": expected,
            "status": status,
            "file": file_rel,
            "reason": reason,
            "tts": tts_info,
            **voice_info,
        }
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = meta_path.with_name(meta_path.name + ".tmp")
        tmp.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        tmp.replace(meta_path)

    primary = getattr(config, "primary", None) if config is not None else None
    manifest = {
        "schema_version": 1,
        "movie": slug,
        "worker": getattr(primary, "name", None), 
        "tts_provider": (tts_config or {}).get("provider") if tts_config else None,
        "shots": shot_results,
        "narration_voice": narration_voice,
    }
    audio_dir = movie / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    dialogue_manifest = audio_dir / "dialogue.json"
    tmp = dialogue_manifest.with_name(dialogue_manifest.name + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp.replace(dialogue_manifest)
    print(
        f"dialogue: wrote audio/dialogue.json "
        f"({sum(1 for s in shot_results if s['status'] == 'ready')} ready, "
        f"{sum(1 for s in shot_results if s['status'] == 'dialogue_unavailable')} unavailable)"
    )
    return manifest
