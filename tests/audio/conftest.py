"""Fixtures for audio tests (music graph, lyrics, dialogue provenance)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

REQUIRED_NODES = [
    "MiniMaxH3ImageToVideo",
    "MiniMaxH3ReferenceToVideo",
    "MiniMaxH3ContextWindows",
    "MiniMaxH3ImageConditioning",
    "MiniMaxH3AddGuide",
    "MiniMaxH3SigmaShift",
    "EmptyMiniMaxH3LatentAV",
    "MiniMaxMusic3TextEncode",
    "EmptyMiniMaxMusic3LatentAudio",
]


def music_capability(*, voice_node: bool = False, music_models: bool = True) -> dict:
    unet = ["minimax_h3_fl2va_pruned_int8_convrot.safetensors"]
    clip = ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"]
    vae = [
        "minimax_h3_audio_vae_fp32.safetensors",
        "minimax_h3_video_vae_fp16.safetensors",
    ]
    if music_models:
        unet.append("minimax_music3_dit_fp16.safetensors")
        clip.append("minimax_music3_text_encoder_pruned_int8_convrot.safetensors")
        vae.append("minimax_music3_dav.safetensors")
    nodes = {node: True for node in REQUIRED_NODES}
    if voice_node:
        nodes["MiniMaxVoiceClone"] = True
    return {
        "schema_version": 1,
        "worker": "cruisah",
        "comfyui_version": "0.49.0",
        "gpu": "NVIDIA GeForce RTX 3060",
        "vram_total": 12884901888,
        "vram_gb": 12.0,
        "node_count": 1322,
        "nodes_present": nodes,
        "model_choices": {
            "UNETLoader": {"unet_name": unet},
            "VAELoader": {"vae_name": vae},
            "CLIPLoader": {"clip_name": clip, "type": ["minimax", "flux2"]},
        },
    }


def make_movie(
    tmp_path: Path,
    *,
    music_enabled: bool = True,
    instrumental: bool = True,
    lyrics=None,
    duration_seconds: float = 30,
    dialogue: bool = True,
    capabilities: dict | None = None,
    clips: dict[str, bytes] | None = None,
):
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    brief["sound"]["music"]["enabled"] = music_enabled
    brief["sound"]["music"]["instrumental"] = instrumental
    brief["sound"]["music"]["lyrics"] = lyrics
    brief["sound"]["music"]["duration_seconds"] = duration_seconds
    if not dialogue:
        brief["words"]["dialogue"] = []
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    if capabilities is not None:
        (movie / "capabilities.json").write_text(
            json.dumps(capabilities, indent=2), encoding="utf-8"
        )
    if clips:
        for shot_id, data in clips.items():
            shot_dir = movie / "shots" / shot_id
            shot_dir.mkdir(parents=True)
            (shot_dir / "clip.mp4").write_bytes(data)
            (shot_dir / "shot.json").write_text(
                json.dumps({"shot": shot_id, "status": "done", "digest": hashlib.sha256(data).hexdigest()}),
                encoding="utf-8",
            )
    return movie, plan, brief


def write_sources(movie: Path, entries: list[dict]) -> dict:
    sources = movie / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    rows = []
    for entry in entries:
        local = f"sources/{entry['id']}-{entry['name']}"
        (movie / local).write_bytes(b"source-bytes")
        rows.append(
            {
                "id": entry["id"],
                "role": entry["role"],
                "character": entry.get("character"),
                "origin": entry.get("origin", entry["name"]),
                "local": local,
                "kind": entry.get("kind", "audio"),
                "sha256": hashlib.sha256(b"source-bytes").hexdigest(),
                "size_bytes": 12,
                "status": "ingested",
                "reason": None,
                "note": None,
            }
        )
    manifest = {"schema_version": 1, "movie": "tiny-robot-mars", "sources": rows}
    (sources / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


class FakeAudioFfmpeg:
    def __init__(self, wav_bytes: bytes = b"RIFF-fake-wav"):
        self.calls: list[list[str]] = []
        self.wav_bytes = wav_bytes

    def __call__(self, cmd: list[str]):
        self.calls.append(list(cmd))
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self.wav_bytes)
        return 0, "", ""
