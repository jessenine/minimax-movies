"""Capability probe records H3 LoRA choices for turbo mode (e09s01 t02)."""

from __future__ import annotations

from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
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


def _object_info():
    info = {node: {"input": {"required": {}}} for node in REQUIRED}
    info["UNETLoader"] = {
        "input": {
            "required": {
                "unet_name": [
                    ["minimax_h3_fl2va_pruned_int8_convrot.safetensors"]
                ],
                "weight_dtype": [["default", "fp8_e4m3fn"]],
            }
        }
    }
    info["VAELoader"] = {
        "input": {
            "required": {
                "vae_name": [
                    [
                        "minimax_h3_video_vae_fp16.safetensors",
                        "minimax_h3_audio_vae_fp32.safetensors",
                    ]
                ]
            }
        }
    }
    info["CLIPLoader"] = {
        "input": {
            "required": {
                "clip_name": [["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"]],
                "type": [["minimax", "flux2"]],
            }
        }
    }
    info["LoraLoaderModelOnly"] = {
        "input": {
            "required": {
                "model": ["MODEL", {}],
                "lora_name": [
                    [
                        "TaoMate-H3-3step-ComfyUI.safetensors",
                        "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
                        "some_face_lora.safetensors",
                    ]
                ],
                "strength_model": ["FLOAT", {"default": 1.0}],
            }
        }
    }
    return info


def test_probe_records_h3_loras_filtered_by_markers(fake_comfy):
    fake_comfy.object_info = _object_info()
    snap = probe_capabilities(ComfyClient(fake_comfy.base_url), load_workers_config())
    loras = snap["model_choices"]["LoraLoaderModelOnly"]["lora_name"]
    assert "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors" in loras
    assert "TaoMate-H3-3step-ComfyUI.safetensors" in loras
    assert "some_face_lora.safetensors" not in loras


def test_probe_without_lora_loader_node_still_succeeds(fake_comfy):
    fake_comfy.object_info = _object_info()
    del fake_comfy.object_info["LoraLoaderModelOnly"]
    snap = probe_capabilities(ComfyClient(fake_comfy.base_url), load_workers_config())
    assert "LoraLoaderModelOnly" not in snap["model_choices"]
