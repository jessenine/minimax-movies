"""Fixtures for shoot tests: capability snapshot and a movie dir with stills."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from tests.conftest import tiny_png

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

REQUIRED_H3_NODES = [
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


def capability_snapshot() -> dict:
    return {
        "schema_version": 1,
        "worker": "cruisah",
        "comfyui_version": "0.49.0",
        "gpu": "NVIDIA GeForce RTX 3060",
        "vram_total": 12884901888,
        "vram_gb": 12.0,
        "node_count": 1322,
        "nodes_present": {node: True for node in REQUIRED_H3_NODES},
        "model_choices": {
            "UNETLoader": {
                "unet_name": [
                    "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                    "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                ]
            },
            "VAELoader": {
                "vae_name": [
                    "minimax_h3_audio_vae_fp32.safetensors",
                    "minimax_h3_video_vae_fp16.safetensors",
                ]
            },
            "CLIPLoader": {
                "clip_name": ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"],
                "type": ["minimax", "flux2"],
            },
        },
    }


@pytest.fixture()
def movie_dir(tmp_path):
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    story = movie / "storyboard"
    story.mkdir()
    for shot in plan["shots"]:
        (story / f"{shot['id']}.png").write_bytes(tiny_png(32, 18))
    (movie / "capabilities.json").write_text(
        json.dumps(capability_snapshot(), indent=2), encoding="utf-8"
    )
    return movie


def write_sources_manifest(movie_dir: Path, entries: list[dict]) -> None:
    sources = movie_dir / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    rows = []
    for entry in entries:
        local_rel = f"sources/{entry['id']}-{entry['name']}"
        (movie_dir / local_rel).write_bytes(tiny_png(16, 9))
        rows.append(
            {
                "id": entry["id"],
                "role": entry.get("role", "character_ref"),
                "character": entry.get("character"),
                "origin": local_rel,
                "local": local_rel,
                "kind": "image",
                "status": "ingested",
                "size_bytes": 12,
            }
        )
    (sources / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "movie": "tiny-robot-mars", "sources": rows}, indent=2),
        encoding="utf-8",
    )
