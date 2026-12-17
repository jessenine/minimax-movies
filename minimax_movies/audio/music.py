"""MiniMax Music 3 graph builder and music-bed runner (audio/music.wav + audio/music.json)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.audio.lyrics import derive_lyrics
from minimax_movies.brief import load_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import WorkersConfig
from minimax_movies.errors import AudioError, CapabilityError, WorkerError
from minimax_movies.storyboard.stills import load_sources_manifest

CFG_SCALE = 1.7
TOP_K = 50
STEPS = 30
SAMPLER_NAME = "euler"
SCHEDULER = "simple"
MUSIC_NODES = ("MiniMaxMusic3TextEncode", "EmptyMiniMaxMusic3LatentAudio")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _find_music_model(
    model_choices: dict[str, Any],
    preferred_node: str,
    field: str,
    preferences: list[str],
):
    node = preferred_node
    values: Any = None
    mapping = model_choices.get(preferred_node)
    if isinstance(mapping, dict) and isinstance(mapping.get(field), list):
        values = mapping[field]
    else:
        for name, candidate in model_choices.items():
            if isinstance(candidate, dict) and isinstance(candidate.get(field), list):
                node = name
                values = candidate[field]
                break
    if not isinstance(values, list) or not values:
        raise CapabilityError(
            f"capability snapshot has no model choices for {preferred_node}.{field}",
            node=preferred_node,
            field=field,
        )
    music_values = [
        str(value)
        for value in values
        if "music3" in str(value).lower() or "music_3" in str(value).lower()
    ]
    if not music_values:
        raise CapabilityError(
            f"capability snapshot has no MiniMax Music 3 model files for {preferred_node}.{field}; "
            "install the minimax_music3 models on the worker",
            node=preferred_node,
            field=field,
        )
    for preference in preferences:
        needle = preference.lower()
        for value in music_values:
            if needle in value.lower():
                return node, value
    return node, music_values[0]


def build_music_caption(brief: dict[str, Any], reference_description: str | None = None) -> str:
    music = (brief.get("sound") or {}).get("music") or {}
    parts = [str(part).strip() for part in (music.get("genre"), music.get("mood")) if str(part or "").strip()]
    caption = ", ".join(parts)
    if reference_description:
        caption = f"{caption}; reference audio: {reference_description}" if caption else f"reference audio: {reference_description}"
    return caption


def find_music_reference(movie_dir: str | Path) -> tuple[str | None, list[dict[str, Any]]]:
    """Return (description, recorded sources) for ingested sound.music.reference_audio entries."""
    description: str | None = None
    sources: list[dict[str, Any]] = []
    for entry in load_sources_manifest(Path(movie_dir)):
        if entry.get("status") != "ingested":
            continue
        if entry.get("role") != "music_ref":
            continue
        local = entry.get("local")
        origin = entry.get("origin")
        desc = str(origin or local or "").strip()
        if description is None:
            description = desc or None
        sources.append(
            {
                "id": entry.get("id"),
                "role": "music_ref",
                "local": local,
                "origin": origin,
            }
        )
    return description, sources


def build_music_graph(
    brief: dict[str, Any],
    capability: dict[str, Any],
    *,
    reference_description: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Build the MiniMax Music 3 text-to-music graph from the capability snapshot."""
    nodes_present = capability.get("nodes_present") if isinstance(capability, dict) else None
    if not isinstance(nodes_present, dict):
        nodes_present = {}
    for node in MUSIC_NODES:
        if not nodes_present.get(node):
            raise CapabilityError(
                f"capability snapshot lacks required node {node}", node=node
            )
    model_choices = capability.get("model_choices") if isinstance(capability, dict) else None
    if not isinstance(model_choices, dict):
        model_choices = {}
    unet_node, unet_name = _find_music_model(
        model_choices, "UNETLoader", "unet_name", ["dit", "minimax_music3"]
    )
    clip_node, clip_name = _find_music_model(
        model_choices, "CLIPLoader", "clip_name", ["text_encoder", "minimax_music3"]
    )
    vae_node, vae_name = _find_music_model(
        model_choices, "VAELoader", "vae_name", ["dav", "minimax_music3"]
    )
    clip_fields = model_choices.get(clip_node) if isinstance(model_choices.get(clip_node), dict) else {}
    clip_types = clip_fields.get("type") if isinstance(clip_fields.get("type"), list) else []
    clip_type = next(
        (str(v) for v in clip_types if "minimax" in str(v).lower()), "minimax"
    )
    unet_fields = model_choices.get(unet_node) if isinstance(model_choices.get(unet_node), dict) else {}
    weight_dtypes = unet_fields.get("weight_dtype") if isinstance(unet_fields.get("weight_dtype"), list) else []
    weight_dtype = next(
        (str(v) for v in weight_dtypes if "default" in str(v).lower()), "default"
    )

    music = (brief.get("sound") or {}).get("music") or {}
    lyrics_info = derive_lyrics(brief)
    caption = build_music_caption(brief, reference_description)
    seed = int((brief.get("render") or {}).get("seed") or 0)
    max_duration = float(music.get("duration_seconds") or 30)

    graph: dict[str, dict[str, Any]] = {}
    graph["1"] = {
        "class_type": unet_node,
        "inputs": {"unet_name": unet_name, "weight_dtype": weight_dtype},
    }
    graph["2"] = {
        "class_type": clip_node,
        "inputs": {"clip_name": clip_name, "type": clip_type},
    }
    graph["3"] = {
        "class_type": vae_node,
        "inputs": {"vae_name": vae_name},
    }
    graph["4"] = {
        "class_type": "MiniMaxMusic3TextEncode",
        "inputs": {
            "clip": ["2", 0],
            "caption": caption,
            "lyrics": lyrics_info["text"],
            "seed": seed,
            "max_duration": max_duration,
            "cfg_scale": CFG_SCALE,
            "top_k": TOP_K,
        },
    }
    graph["5"] = {
        "class_type": "ConditioningZeroOut",
        "inputs": {"conditioning": ["4", 0]},
    }
    graph["6"] = {
        "class_type": "EmptyMiniMaxMusic3LatentAudio",
        "inputs": {"seconds": max_duration, "batch_size": 1},
    }
    graph["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["1", 0],
            "seed": seed,
            "steps": STEPS,
            "cfg": CFG_SCALE,
            "sampler_name": SAMPLER_NAME,
            "scheduler": SCHEDULER,
            "positive": ["4", 0],
            "negative": ["5", 0],
            "latent_image": ["6", 0],
            "denoise": 1.0,
        },
    }
    graph["8"] = {
        "class_type": "VAEDecodeAudio",
        "inputs": {"samples": ["7", 0], "vae": ["3", 0]},
    }
    graph["9"] = {
        "class_type": "SaveAudio",
        "inputs": {"audio": ["8", 0], "filename_prefix": "audio/music"},
    }
    return graph


def _extract_audio_output(record: dict) -> tuple[str, str, str]:
    outputs = record.get("outputs") if isinstance(record, dict) else None
    if isinstance(outputs, dict):
        for node_output in outputs.values():
            if not isinstance(node_output, dict):
                continue
            for key in ("audio", "images"):
                items = node_output.get(key)
                if isinstance(items, list) and items:
                    item = items[0]
                    if isinstance(item, dict) and item.get("filename"):
                        return (
                            str(item["filename"]),
                            str(item.get("subfolder") or ""),
                            str(item.get("type") or "output"),
                        )
    raise AudioError("worker returned no audio output for music")


def _convert_to_wav(
    temp_path: Path,
    wav_path: Path,
    *,
    ffmpeg_bin: str,
    run_ffmpeg: Callable[[list[str]], tuple[int, str, str]] | None,
) -> list[str]:
    args = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(temp_path),
        "-vn",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    if run_ffmpeg is None:
        try:
            completed = subprocess.run(args, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AudioError(f"music wav conversion failed to run: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run_ffmpeg(args)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise AudioError(f"music wav conversion failed: {detail}", file="audio/music.wav")
    if not wav_path.is_file() or wav_path.stat().st_size <= 0:
        raise AudioError(f"music wav conversion produced no file: {wav_path}", file="audio/music.wav")
    return args


def run_music(
    movie_dir: str | Path,
    client: ComfyClient,
    config: WorkersConfig,
    *,
    force: bool = False,
    run_ffmpeg: Callable[[list[str]], tuple[int, str, str]] | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> dict[str, Any]:
    """Generate audio/music.wav via MiniMax Music 3 and write audio/music.json."""
    movie = Path(movie_dir)
    brief_path = movie / "brief.yaml"
    if not brief_path.is_file():
        raise FileNotFoundError(f"brief.yaml not found in {movie}")
    brief = load_brief(brief_path)
    slug = str((brief.get("movie") or {}).get("slug") or movie.name)
    music = (brief.get("sound") or {}).get("music") or {}
    audio_dir = movie / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = audio_dir / "music.json"
    wav_path = audio_dir / "music.wav"

    if not bool(music.get("enabled")):
        manifest = {
            "schema_version": 1,
            "movie": slug,
            "enabled": False,
            "status": "disabled",
            "submitted": False,
            "reason": "sound.music.enabled is false",
            "file": None,
        }
        _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
        print("music: disabled (no-op recorded in audio/music.json)")
        return manifest

    reference_description, reference_sources = find_music_reference(movie)
    lyrics_info = derive_lyrics(brief)
    caption = build_music_caption(brief, reference_description)
    seed = int((brief.get("render") or {}).get("seed") or 0)
    max_duration = float(music.get("duration_seconds") or 30)
    input_digest = _sha256(
        json.dumps(
            {
                "music": music,
                "lyrics": lyrics_info,
                "caption": caption,
                "seed": seed,
                "reference_sources": reference_sources,
            },
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    )

    if not force and wav_path.is_file() and wav_path.stat().st_size > 0 and manifest_path.is_file():
        try:
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            saved = None
        if (
            isinstance(saved, dict)
            and saved.get("status") == "done"
            and saved.get("input_digest") == input_digest
            and saved.get("digest") == _sha256(wav_path.read_bytes())
        ):
            print("music: skipped audio/music.wav (unchanged input digest)")
            return saved

    cap_path = movie / "capabilities.json"
    if cap_path.is_file():
        try:
            capability = json.loads(cap_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise AudioError(f"capabilities.json is invalid: {exc}") from exc
    else:
        capability = probe_capabilities(client, config)
        _atomic_write_text(cap_path, json.dumps(capability, indent=2) + "\n")

    graph = build_music_graph(brief, capability, reference_description=reference_description)
    prompt_id = None
    try:
        prompt_id = client.submit(graph, client_id=f"music-{slug}")
        record = client.wait(prompt_id)
        filename, subfolder, folder_type = _extract_audio_output(record)
        data = client.download(filename, subfolder=subfolder, folder_type=folder_type)
    except WorkerError as exc:
        raise AudioError(f"music generation worker error: {exc}", file="audio/music.wav") from exc
    if not data:
        raise AudioError("music generation returned a zero-byte audio file", file="audio/music.wav")

    suffix = Path(filename).suffix or ".flac"
    temp_path = audio_dir / f"music.tmp{suffix}"
    temp_path.write_bytes(data)
    ffmpeg_args: list[list[str]] = []
    try:
        if suffix.lower() == ".wav" and data[:4] == b"RIFF":
            wav_path.write_bytes(data)
        else:
            ffmpeg_args.append(
                _convert_to_wav(
                    temp_path, wav_path, ffmpeg_bin=ffmpeg_bin, run_ffmpeg=run_ffmpeg
                )
            )
    finally:
        if temp_path.is_file():
            temp_path.unlink()

    wav_digest = _sha256(wav_path.read_bytes())
    manifest = {
        "schema_version": 1,
        "movie": slug,
        "enabled": True,
        "status": "done",
        "submitted": True,
        "worker": config.primary.name,
        "prompt_id": prompt_id,
        "seed": seed,
        "duration_seconds": round(max_duration, 3),
        "caption": caption,
        "lyrics": lyrics_info["text"],
        "lyrics_derived": bool(lyrics_info["derived"]),
        "lyrics_source": lyrics_info["source"],
        "cfg_scale": CFG_SCALE,
        "top_k": TOP_K,
        "steps": STEPS,
        "sampler_name": SAMPLER_NAME,
        "scheduler": SCHEDULER,
        "reference_sources": reference_sources,
        "reference_audio_description": reference_description,
        "file": "audio/music.wav",
        "digest": wav_digest,
        "input_digest": input_digest,
        "ffmpeg_args": ffmpeg_args,
    }
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
    print(f"music: wrote audio/music.wav ({prompt_id}, {max_duration:g}s, digest {wav_digest[:12]})")
    return manifest
