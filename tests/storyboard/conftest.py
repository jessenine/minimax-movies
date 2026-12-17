"""Fixtures and recorded object_info for storyboard tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def required_nodes_info() -> dict:
    return {
        "MiniMaxH3ImageToVideo": {
            "input": {
                "required": {
                    "model": [["minimax_h3.safetensors"]],
                    "vae": [["minimax_h3_vae.safetensors"]],
                }
            }
        },
        "MiniMaxH3ReferenceToVideo": {"input": {"required": {"model": [["minimax_h3.safetensors"]]}}},
        "MiniMaxH3ContextWindows": {"input": {"required": {}}},
        "MiniMaxH3ImageConditioning": {"input": {"required": {}}},
        "MiniMaxH3AddGuide": {"input": {"required": {}}},
        "MiniMaxH3SigmaShift": {"input": {"required": {}}},
        "EmptyMiniMaxH3LatentAV": {"input": {"required": {}}},
        "MiniMaxMusic3TextEncode": {"input": {"required": {"clip": [["minimax_music_clip.safetensors"]]}}},
        "EmptyMiniMaxMusic3LatentAudio": {"input": {"required": {}}},
    }


def image_object_info(with_reference_nodes: bool = False) -> dict:
    """A recorded /object_info fixture with the live Flux.2 Klein loader/node names."""
    info = required_nodes_info()
    info.update(
        {
            "UNETLoader": {
                "input": {
                    "required": {
                        "unet_name": [
                            [
                                "other_model.safetensors",
                                "flux-2-klein-9b-fp8.safetensors",
                                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                            ],
                            {},
                        ],
                        "weight_dtype": [["fp8_e4m3fn", "default"], {}],
                    }
                }
            },
            "CLIPLoader": {
                "input": {
                    "required": {
                        "clip_name": [
                            [
                                "clip_l.safetensors",
                                "qwen_3_8b_fp8mixed.safetensors",
                                "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                            ],
                            {},
                        ],
                        "type": [["stable_diffusion", "flux2"], {}],
                    }
                }
            },
            "VAELoader": {
                "input": {
                    "required": {
                        "vae_name": [
                            ["ae.safetensors", "flux2-vae.safetensors", "minimax_h3_video_vae_fp16.safetensors"],
                            {},
                        ]
                    }
                }
            },
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}], "clip": ["CLIP", {}]}}},
            "EmptyFlux2LatentImage": {"input": {"required": {}}},
            "Flux2Scheduler": {"input": {"required": {}}},
            "KSamplerSelect": {
                "input": {"required": {"sampler_name": ["COMBO", {"options": ["euler", "lcm"]}]}}
            },
            "CFGGuider": {"input": {"required": {}}},
            "SamplerCustomAdvanced": {"input": {"required": {}}},
            "RandomNoise": {"input": {"required": {}}},
            "VAEDecode": {"input": {"required": {}}},
            "SaveImage": {"input": {"required": {}}},
        }
    )
    if with_reference_nodes:
        info.update(
            {
                "LoadImage": {"input": {"required": {"image": [["example.png"], {}]}}},
                "VAEEncode": {"input": {"required": {"pixels": ["IMAGE", {}], "vae": ["VAE", {}]}}},
                "ReferenceLatent": {
                    "input": {"required": {"conditioning": ["CONDITIONING", {}]}, "optional": {"latent": ["LATENT", {}]}}
                },
            }
        )
    return info


@pytest.fixture()
def storyboard_fake(fake_comfy):
    fake_comfy.object_info = image_object_info(with_reference_nodes=False)
    return fake_comfy


@pytest.fixture()
def movie_dir(tmp_path):
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    return movie


def write_sources_manifest(movie_dir: Path, entries: list[dict], image_bytes: bytes) -> None:
    """Create sources/<id>-<name>.png files and sources/manifest.json for the given entries."""
    sources_dir = movie_dir / "sources"
    sources_dir.mkdir(parents=True, exist_ok=True)
    manifest_entries = []
    for entry in entries:
        local_rel = f"sources/{entry['id']}-{entry['name']}"
        (movie_dir / local_rel).write_bytes(image_bytes)
        manifest_entries.append(
            {
                "id": entry["id"],
                "role": entry.get("role", "style_ref"),
                "character": entry.get("character"),
                "origin": local_rel,
                "local": local_rel,
                "kind": "image",
                "status": "ingested",
                "size_bytes": len(image_bytes),
            }
        )
    manifest = {"schema_version": 1, "movie": "tiny-robot-mars", "sources": manifest_entries}
    (sources_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
