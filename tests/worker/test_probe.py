"""Capability probe: required nodes and model choices snapshot (e03s02 t01)."""

from __future__ import annotations

from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient, TransportError
from minimax_movies.comfy.workers import load_workers_config

REQUIRED = [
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


def test_probe_returns_snapshot_with_required_nodes(fake_comfy):
    cfg = load_workers_config()
    client = ComfyClient(fake_comfy.base_url)
    snap = probe_capabilities(client, cfg)
    assert snap["schema_version"] == 1
    assert snap["worker"] == "cruisah"
    assert snap["comfyui_version"] == "0.49.0"
    assert "NVIDIA GeForce RTX 3060" in snap["gpu"]
    assert snap["vram_total"] == 12884901888
    assert snap["vram_gb"] == 12.0
    assert snap["node_count"] == 9
    for node in REQUIRED:
        assert snap["nodes_present"][node] is True
    choices = snap["model_choices"]
    assert choices["MiniMaxH3ImageToVideo"]["model"] == ["minimax_h3.safetensors"]
    assert choices["MiniMaxH3ImageToVideo"]["vae"] == ["minimax_h3_vae.safetensors"]
    assert choices["MiniMaxMusic3TextEncode"]["clip"] == ["minimax_music_clip.safetensors"]


def test_probe_extracts_loader_choices_for_live_schema(fake_comfy):
    # live cruisah native H3 nodes take linked CLIP/VAE inputs; file choices come from loaders
    fake_comfy.object_info = {
        "MiniMaxH3ImageToVideo": {
            "input": {
                "required": {
                    "clip": ["CLIP", {}],
                    "vae": ["VAE", {}],
                    "prompt": ["STRING", {}],
                }
            }
        },
        "MiniMaxH3ReferenceToVideo": {"input": {"required": {"clip": ["CLIP", {}]}}},
        "MiniMaxH3ContextWindows": {"input": {"required": {}}},
        "MiniMaxH3ImageConditioning": {"input": {"required": {}}},
        "MiniMaxH3AddGuide": {"input": {"required": {}}},
        "MiniMaxH3SigmaShift": {"input": {"required": {}}},
        "EmptyMiniMaxH3LatentAV": {"input": {"required": {}}},
        "MiniMaxMusic3TextEncode": {"input": {"required": {"clip": ["CLIP", {}]}}},
        "EmptyMiniMaxMusic3LatentAudio": {"input": {"required": {}}},
        "UNETLoader": {
            "input": {
                "required": {
                    "unet_name": [
                        [
                            "flux-2-klein-9b-fp8.safetensors",
                            "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                            "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                        ]
                    ]
                }
            }
        },
        "VAELoader": {
            "input": {
                "required": {
                    "vae_name": [
                        [
                            "ae.safetensors",
                            "minimax_h3_audio_vae_fp32.safetensors",
                            "minimax_h3_video_vae_fp16.safetensors",
                        ]
                    ]
                }
            }
        },
        "CLIPLoader": {
            "input": {
                "required": {
                    "clip_name": [
                        [
                            "clip_l.safetensors",
                            "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                        ]
                    ]
                }
            }
        },
    }
    cfg = load_workers_config()
    client = ComfyClient(fake_comfy.base_url)
    snap = probe_capabilities(client, cfg)
    choices = snap["model_choices"]
    assert choices["UNETLoader"]["unet_name"] == [
        "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    ]
    assert choices["VAELoader"]["vae_name"] == [
        "minimax_h3_audio_vae_fp32.safetensors",
        "minimax_h3_video_vae_fp16.safetensors",
    ]
    assert choices["CLIPLoader"]["clip_name"] == [
        "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
    ]


def test_probe_records_overflow_reachable_and_unreachable(fake_comfy):
    cfg = load_workers_config()
    client = ComfyClient(fake_comfy.base_url)

    reachable = probe_capabilities(client, cfg, overflow_client=ComfyClient(fake_comfy.base_url))
    assert reachable["overflow"]["worker"] == "jix-omen"
    assert reachable["overflow"]["reachable"] is True
    assert reachable["overflow"]["comfyui_version"] == "0.49.0"

    def failing(method, url, headers, body, timeout):
        raise TransportError("connection refused")

    down = probe_capabilities(
        client,
        cfg,
        overflow_client=ComfyClient("http://jix-omen.local:8188", transport=failing, retry=0),
    )
    assert down["overflow"]["worker"] == "jix-omen"
    assert down["overflow"]["reachable"] is False
    assert "transport error" in down["overflow"]["detail"].lower()
    # cruisah snapshot is still complete
    assert all(down["nodes_present"][node] is True for node in REQUIRED)
