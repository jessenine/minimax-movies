"""MiniMax H3 image-to-video graph builder golden tests (e05s01 t01)."""

from __future__ import annotations

import copy

import pytest
import yaml

from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CapabilityError, ShootError
from minimax_movies.shoot.h3_graph import build_h3_graph
from tests.shoot.conftest import capability_snapshot


def _shot(movie_dir, index=0):
    return yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))["shots"][index]


def _by_class(graph: dict) -> dict[str, list[tuple[str, dict]]]:
    grouped: dict[str, list[tuple[str, dict]]] = {}
    for node_id, node in graph.items():
        grouped.setdefault(node["class_type"], []).append((node_id, node))
    return grouped


def test_golden_h3_graph_dimensions_are_multiples_of_32(movie_dir):
    shot = _shot(movie_dir)
    assert shot["width"] % 32 == 0 and shot["height"] % 32 == 0


def test_h3_graph_rejects_shot_off_the_32px_grid(movie_dir):
    shot = _shot(movie_dir)
    shot["height"] = 720
    cfg = load_workers_config()
    with pytest.raises(ShootError) as exc:
        build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    message = str(exc.value)
    assert "shot s01" in message
    assert "32" in message and "720" in message
    assert "1280x704" in message


def test_h3_graph_rejects_shot_width_off_the_32px_grid(movie_dir):
    shot = _shot(movie_dir)
    shot["width"] = 801
    cfg = load_workers_config()
    with pytest.raises(ShootError) as exc:
        build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    assert "801" in str(exc.value)


def test_golden_h3_image_to_video_graph(movie_dir):
    cfg = load_workers_config()
    shot = _shot(movie_dir)  # 8 s at 24 fps = 192 frames (> one 124-frame window)
    graph = build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    grouped = _by_class(graph)
    assert set(grouped.keys()) == {
        "UNETLoader",
        "CLIPLoader",
        "VAELoader",
        "LoadImage",
        "MiniMaxH3ImageToVideo",
        "MiniMaxH3ContextWindows",
        "KSamplerSelect",
        "BasicScheduler",
        "RandomNoise",
        "BasicGuider",
        "SamplerCustomAdvanced",
        "VAEDecode",
        "VAEDecodeAudio",
        "CreateVideo",
        "SaveVideo",
    }
    assert len(grouped["VAELoader"]) == 2

    unet_inputs = grouped["UNETLoader"][0][1]["inputs"]
    assert unet_inputs["unet_name"] == "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
    clip_inputs = grouped["CLIPLoader"][0][1]["inputs"]
    assert clip_inputs["clip_name"] == "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
    assert clip_inputs["type"] == "minimax"
    vae_names = sorted(n["inputs"]["vae_name"] for _id, n in grouped["VAELoader"])
    assert vae_names == [
        "minimax_h3_audio_vae_fp32.safetensors",
        "minimax_h3_video_vae_fp16.safetensors",
    ]

    load_id, load = grouped["LoadImage"][0]
    assert load["inputs"]["image"] == "s01.png"

    i2v_id, i2v = grouped["MiniMaxH3ImageToVideo"][0]
    inputs = i2v["inputs"]
    assert inputs["clip"] == ["2", 0]
    assert inputs["vae"] == ["3", 0]
    assert inputs["prompt"].startswith(
        "For the target video, at 0.00 seconds into the target video, "
        "<Picture 1> (from [Shot 1]) is fully referenced."
    )
    assert "integrated_multimodal_description: [Shot 1]" in inputs["prompt"]
    assert shot["prompt"] in inputs["prompt"]
    assert inputs["width"] == shot["width"]
    assert inputs["height"] == shot["height"]
    assert inputs["length"] == shot["duration_seconds"] * shot["fps"]  # 8 * 24 = 192
    assert inputs["first_frame"] == [load_id, 0]

    ctx_id, ctx = grouped["MiniMaxH3ContextWindows"][0]
    assert ctx["inputs"]["model"] == ["1", 0]
    assert ctx["inputs"]["context_length"] == 124
    assert ctx["inputs"]["context_overlap"] == 39
    assert ctx["inputs"]["fuse_method"] == "pyramid"
    assert ctx["inputs"]["freenoise"] is True
    assert ctx["inputs"]["split_conds_to_windows"] is False

    sampler_select = grouped["KSamplerSelect"][0][1]["inputs"]
    assert sampler_select["sampler_name"] == "res_multistep"
    scheduler = grouped["BasicScheduler"][0][1]["inputs"]
    assert scheduler["model"] == [ctx_id, 0]
    assert scheduler["scheduler"] == "simple"
    assert scheduler["steps"] == 20
    assert scheduler["denoise"] == 1.0
    noise = grouped["RandomNoise"][0][1]["inputs"]
    assert noise["noise_seed"] == shot["seed"]
    guider = grouped["BasicGuider"][0][1]["inputs"]
    assert guider["model"] == [ctx_id, 0]
    assert guider["conditioning"] == [i2v_id, 0]
    custom = grouped["SamplerCustomAdvanced"][0][1]["inputs"]
    assert custom["latent_image"] == [i2v_id, 1]
    assert custom["guider"] == [grouped["BasicGuider"][0][0], 0]
    assert custom["sampler"] == [grouped["KSamplerSelect"][0][0], 0]
    assert custom["sigmas"] == [grouped["BasicScheduler"][0][0], 0]
    assert custom["noise"] == [grouped["RandomNoise"][0][0], 0]
    decode = grouped["VAEDecode"][0][1]["inputs"]
    assert decode["samples"] == [grouped["SamplerCustomAdvanced"][0][0], 0]
    assert decode["vae"] == ["3", 0]
    audio_decode = grouped["VAEDecodeAudio"][0][1]["inputs"]
    assert audio_decode["samples"] == [grouped["SamplerCustomAdvanced"][0][0], 0]
    assert audio_decode["vae"] == ["4", 0]
    create_video = grouped["CreateVideo"][0][1]["inputs"]
    assert create_video["fps"] == shot["fps"]
    assert create_video["images"] == [grouped["VAEDecode"][0][0], 0]
    assert create_video["audio"] == [grouped["VAEDecodeAudio"][0][0], 0]
    save_video = grouped["SaveVideo"][0][1]["inputs"]
    assert save_video["video"] == [grouped["CreateVideo"][0][0], 0]
    assert save_video["filename_prefix"] == f"shots/{shot['id']}"
    assert save_video["format"] == "mp4"
    assert save_video["format.codec"] == "h264"


def test_config_defaults_declare_official_sampler_settings():
    cfg = load_workers_config()
    rd = cfg.render_defaults
    assert rd["h3_sampler"] == "res_multistep"
    assert rd["h3_steps"] == 20
    assert rd["h3_turbo_mode"] is False
    assert rd["h3_turbo_steps"] == 8
    assert "turbo" in str(rd.get("h3_turbo_lora") or "").lower()


def test_graph_reads_steps_and_sampler_from_render_defaults(movie_dir):
    shot = _shot(movie_dir)
    cfg = load_workers_config()
    defaults = dict(cfg.render_defaults)
    defaults["h3_steps"] = 4
    defaults["h3_sampler"] = "euler"
    graph = build_h3_graph(shot, "s01.png", capability_snapshot(), defaults)
    grouped = _by_class(graph)
    assert grouped["KSamplerSelect"][0][1]["inputs"]["sampler_name"] == "euler"
    assert grouped["BasicScheduler"][0][1]["inputs"]["steps"] == 4


def test_turbo_mode_inserts_probed_lora_and_uses_turbo_steps(movie_dir):
    shot = _shot(movie_dir)
    cfg = load_workers_config()
    defaults = dict(cfg.render_defaults)
    defaults["h3_turbo_mode"] = True
    cap = capability_snapshot()
    cap["model_choices"]["LoraLoaderModelOnly"] = {
        "lora_name": [
            "TaoMate-H3-3step-ComfyUI.safetensors",
            "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
        ]
    }
    graph = build_h3_graph(shot, "s01.png", cap, defaults)
    grouped = _by_class(graph)
    assert len(grouped["LoraLoaderModelOnly"]) == 1
    lora_id, lora = grouped["LoraLoaderModelOnly"][0]
    assert lora["inputs"]["model"] == ["1", 0]
    assert lora["inputs"]["lora_name"] == "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
    assert lora["inputs"]["strength_model"] == 1.0
    ctx_id, ctx = grouped["MiniMaxH3ContextWindows"][0]
    assert ctx["inputs"]["model"] == [lora_id, 0]
    scheduler = grouped["BasicScheduler"][0][1]["inputs"]
    assert scheduler["model"] == [lora_id, 0]
    assert scheduler["steps"] == 8
    assert grouped["KSamplerSelect"][0][1]["inputs"]["sampler_name"] == "res_multistep"


def test_turbo_mode_fails_closed_without_a_probed_lora(movie_dir):
    shot = _shot(movie_dir)
    cfg = load_workers_config()
    defaults = dict(cfg.render_defaults)
    defaults["h3_turbo_mode"] = True
    with pytest.raises(CapabilityError) as exc:
        build_h3_graph(shot, "s01.png", capability_snapshot(), defaults)
    message = str(exc.value)
    assert "turbo" in message.lower()
    assert "LoraLoaderModelOnly" in message


def test_short_shot_skips_context_windows(movie_dir):
    cfg = load_workers_config()
    shot = copy.deepcopy(_shot(movie_dir))
    shot["duration_seconds"] = 4  # 96 frames snapped up to 107 <= 124 window
    graph = build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    grouped = _by_class(graph)
    assert "MiniMaxH3ContextWindows" not in grouped
    scheduler = grouped["BasicScheduler"][0][1]["inputs"]
    guider = grouped["BasicGuider"][0][1]["inputs"]
    assert scheduler["model"] == ["1", 0]
    assert guider["model"] == ["1", 0]
    assert grouped["MiniMaxH3ImageToVideo"][0][1]["inputs"]["length"] == 107


def test_shot_longer_than_max_shot_seconds_is_rejected(movie_dir):
    cfg = load_workers_config()
    shot = copy.deepcopy(_shot(movie_dir))
    shot["duration_seconds"] = 10
    with pytest.raises(ShootError) as exc:
        build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    message = str(exc.value)
    assert "s01" in message
    assert str(cfg.render_defaults["max_shot_seconds"]) in message
    assert "split" in message.lower()
    assert "e02" in message.lower() or "upstream" in message.lower()


def test_uses_snapshot_model_names_not_hardcoded(movie_dir):
    cfg = load_workers_config()
    cap = capability_snapshot()
    cap["model_choices"] = {
        "UNETLoader": {"unet_name": ["custom_fl2va_model.safetensors"]},
        "VAELoader": {
            "vae_name": ["custom_audio_vae.safetensors", "custom_video_vae.safetensors"]
        },
        "CLIPLoader": {"clip_name": ["custom_minimax_clip.safetensors"], "type": ["minimax"]},
    }
    graph = build_h3_graph(_shot(movie_dir), "s01.png", cap, cfg.render_defaults)
    grouped = _by_class(graph)
    assert grouped["UNETLoader"][0][1]["inputs"]["unet_name"] == "custom_fl2va_model.safetensors"
    assert grouped["CLIPLoader"][0][1]["inputs"]["clip_name"] == "custom_minimax_clip.safetensors"
    vae_names = sorted(n["inputs"]["vae_name"] for _id, n in grouped["VAELoader"])
    assert vae_names == ["custom_audio_vae.safetensors", "custom_video_vae.safetensors"]


def test_missing_required_node_raises_capability_error(movie_dir):
    cfg = load_workers_config()
    cap = capability_snapshot()
    cap["nodes_present"]["MiniMaxH3ImageToVideo"] = False
    with pytest.raises(CapabilityError) as exc:
        build_h3_graph(_shot(movie_dir), "s01.png", cap, cfg.render_defaults)
    err = exc.value
    assert err.node == "MiniMaxH3ImageToVideo"
    assert "MiniMaxH3ImageToVideo" in str(err)


def test_missing_model_choice_raises_capability_error(movie_dir):
    cfg = load_workers_config()
    cap = capability_snapshot()
    cap["model_choices"]["UNETLoader"]["unet_name"] = []
    with pytest.raises(CapabilityError) as exc:
        build_h3_graph(_shot(movie_dir), "s01.png", cap, cfg.render_defaults)
    err = exc.value
    assert err.field == "unet_name"
    assert "unet_name" in str(err)


def test_reference_engine_uses_reference_node_and_ref_images(movie_dir):
    cfg = load_workers_config()
    shot = copy.deepcopy(_shot(movie_dir))
    shot["engine"] = "minimax-h3-reference-to-video"
    graph = build_h3_graph(
        shot,
        None,
        capability_snapshot(),
        cfg.render_defaults,
        reference_images=["pip_ref.png", "style_ref.png"],
    )
    grouped = _by_class(graph)
    assert "MiniMaxH3ReferenceToVideo" in grouped
    assert "MiniMaxH3ImageToVideo" not in grouped
    ref = grouped["MiniMaxH3ReferenceToVideo"][0][1]["inputs"]
    assert ref["clip"] == ["2", 0]
    assert ref["vae"] == ["3", 0]
    assert ref["audio_vae"] == ["4", 0]
    assert ref["ref_image_size"] == "match"
    assert ref["ref_images.ref_image_0"] == [grouped["LoadImage"][0][0], 0]
    assert ref["ref_images.ref_image_1"] == [grouped["LoadImage"][1][0], 0]
    loaded = sorted(n["inputs"]["image"] for _id, n in grouped["LoadImage"])
    assert loaded == ["pip_ref.png", "style_ref.png"]
    unet_name = grouped["UNETLoader"][0][1]["inputs"]["unet_name"]
    assert "ref2va" in unet_name
    assert "first_frame" not in ref


def test_reference_engine_without_references_is_rejected(movie_dir):
    cfg = load_workers_config()
    shot = copy.deepcopy(_shot(movie_dir))
    shot["engine"] = "minimax-h3-reference-to-video"
    with pytest.raises(ShootError) as exc:
        build_h3_graph(shot, None, capability_snapshot(), cfg.render_defaults, reference_images=[])
    assert "s01" in str(exc.value)
    assert "reference" in str(exc.value).lower()


def test_seed_comes_from_shot(movie_dir):
    cfg = load_workers_config()
    shot = copy.deepcopy(_shot(movie_dir))
    shot["seed"] = 4321
    graph = build_h3_graph(shot, "s01.png", capability_snapshot(), cfg.render_defaults)
    noise = _by_class(graph)["RandomNoise"][0][1]["inputs"]
    assert noise["noise_seed"] == 4321
