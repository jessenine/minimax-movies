"""MiniMax H3 image-to-video / reference-to-video ComfyUI graph builder.

Node class names and model file names come from the capability snapshot written by
``doctor --live --write`` (e03s02). The graph is pure and covered by golden tests.
"""

from __future__ import annotations

from typing import Any

from minimax_movies.errors import CapabilityError, ShootError
from minimax_movies.shoot.h3_prompt import ENGINE_R2V as PROMPT_R2V, build_h3_prompt
from minimax_movies.shoot.trim import h3_grid_length

CONTEXT_WINDOW_FRAMES = 124
CONTEXT_WINDOW_OVERLAP = 39
SPATIAL_STEP = 32
ENGINE_I2V = "minimax-h3-image-to-video"
ENGINE_R2V = "minimax-h3-reference-to-video"


def _loader_combo(
    model_choices: dict[str, Any],
    preferred_node: str,
    field: str,
    preferences: list[str],
):
    node = preferred_node
    values: Any = None
    mapping = model_choices.get(preferred_node)
    if isinstance(mapping, dict) and field in mapping:
        values = mapping[field]
    else:
        for name, candidate in model_choices.items():
            if isinstance(candidate, dict) and field in candidate:
                node = name
                values = candidate[field]
                break
    if not isinstance(values, list) or not values:
        raise CapabilityError(
            f"capability snapshot has no model choices for {preferred_node}.{field}",
            node=preferred_node,
            field=field,
        )
    lowered = [str(value) for value in values]
    for preference in preferences:
        needle = preference.lower()
        for value in lowered:
            if needle in value.lower():
                return node, value
    return node, lowered[0]


def build_h3_graph(
    shot: dict,
    still_filename: str | None,
    capability: dict,
    render_defaults: dict | None = None,
    reference_images: list[str] | None = None,
    *,
    sound: dict | None = None,
) -> dict[str, dict[str, Any]]:
    """Build the MiniMax H3 workflow graph for one plan shot."""
    defaults = render_defaults or {}
    shot_id = str(shot.get("id") or "?")
    duration = float(shot.get("duration_seconds") or 0)
    max_shot = float(defaults.get("max_shot_seconds", 8))
    if duration > max_shot:
        raise ShootError(
            f"shot {shot_id}: duration {duration:g}s exceeds render.max_shot_seconds={max_shot:g}; "
            "split the shot upstream in the plan compiler (e02) or raise render.max_shot_seconds",
            shot_id,
        )
    width = int(shot.get("width") or defaults.get("width") or 1280)
    height = int(shot.get("height") or defaults.get("height") or 720)
    if width % SPATIAL_STEP != 0 or height % SPATIAL_STEP != 0:
        snapped_w = max(SPATIAL_STEP, (width // SPATIAL_STEP) * SPATIAL_STEP)
        snapped_h = max(SPATIAL_STEP, (height // SPATIAL_STEP) * SPATIAL_STEP)
        raise ShootError(
            f"shot {shot_id}: width {width} x height {height} must be multiples of {SPATIAL_STEP} "
            f"for MiniMax H3 (e.g. {snapped_w}x{snapped_h}); recompile the plan",
            shot_id,
        )
    fps = int(shot.get("fps") or defaults.get("fps") or 24)
    length = int(round(duration * fps))
    if length < 5:
        raise ShootError(
            f"shot {shot_id}: length {length} frames is below MiniMax H3 minimum 5 frames",
            shot_id,
        )
    # MiniMax H3 snaps length up to its 17k+5 frame grid; snap here so the graph is explicit.
    length = h3_grid_length(length)

    engine = str(shot.get("engine") or ENGINE_I2V)
    nodes_present = capability.get("nodes_present") if isinstance(capability, dict) else None
    if not isinstance(nodes_present, dict):
        nodes_present = {}
    model_choices = capability.get("model_choices") if isinstance(capability, dict) else None
    if not isinstance(model_choices, dict):
        model_choices = {}

    if engine == ENGINE_R2V:
        h3_node = "MiniMaxH3ReferenceToVideo"
    else:
        h3_node = "MiniMaxH3ImageToVideo"
    if not nodes_present.get(h3_node):
        raise CapabilityError(
            f"capability snapshot lacks required node {h3_node}", node=h3_node
        )
    context_node = "MiniMaxH3ContextWindows"
    if not nodes_present.get(context_node):
        raise CapabilityError(
            f"capability snapshot lacks required node {context_node}", node=context_node
        )

    if engine == ENGINE_R2V:
        if not reference_images:
            raise ShootError(
                f"shot {shot_id}: engine {ENGINE_R2V} needs reference images from "
                "sources/manifest.json",
                shot_id,
            )
    elif not still_filename:
        raise ShootError(
            f"shot {shot_id}: image-to-video needs the storyboard still as first frame",
            shot_id,
        )

    unet_prefs = ["ref2va", "fl2va"] if engine == ENGINE_R2V else ["fl2va", "ref2va"]
    unet_node, unet_name = _loader_combo(
        model_choices, "UNETLoader", "unet_name", unet_prefs
    )
    clip_node, clip_name = _loader_combo(
        model_choices, "CLIPLoader", "clip_name", ["minimax_h3", "minimax"]
    )
    video_vae_node, video_vae_name = _loader_combo(
        model_choices, "VAELoader", "vae_name", ["video_vae", "video"]
    )
    audio_vae_node, audio_vae_name = _loader_combo(
        model_choices, "VAELoader", "vae_name", ["audio_vae", "audio"]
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

    prompt = build_h3_prompt(shot, engine=engine, sound=sound)
    seed = int(shot.get("seed") or 0)

    sampler_name = str(defaults.get("h3_sampler") or "res_multistep")
    turbo_mode = bool(defaults.get("h3_turbo_mode", False))
    steps = int(defaults.get("h3_steps", 20))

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
        "class_type": video_vae_node,
        "inputs": {"vae_name": video_vae_name},
    }
    graph["4"] = {
        "class_type": audio_vae_node,
        "inputs": {"vae_name": audio_vae_name},
    }

    base_model_ref: list[Any] = ["1", 0]
    if turbo_mode:
        lora_pref = str(defaults.get("h3_turbo_lora") or "minimax_h3_fl2v_turbo")
        lora_fields = model_choices.get("LoraLoaderModelOnly")
        lora_values = (
            lora_fields.get("lora_name")
            if isinstance(lora_fields, dict) and isinstance(lora_fields.get("lora_name"), list)
            else []
        )
        if not lora_values:
            raise CapabilityError(
                "turbo mode needs an H3 turbo LoRA from LoraLoaderModelOnly.lora_name; "
                f"install a LoRA matching '{lora_pref}' on the worker and re-probe capabilities",
                node="LoraLoaderModelOnly",
                field="lora_name",
            )
        lora_name = next(
            (str(v) for v in lora_values if lora_pref.lower() in str(v).lower()),
            str(lora_values[0]),
        )
        graph["17"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": lora_name,
                "strength_model": 1.0,
            },
        }
        base_model_ref = ["17", 0]
        steps = int(defaults.get("h3_turbo_steps", 8))

    model_ref: list[Any] = base_model_ref
    if length > CONTEXT_WINDOW_FRAMES:
        graph["16"] = {
            "class_type": context_node,
            "inputs": {
                "model": base_model_ref,
                "context_length": CONTEXT_WINDOW_FRAMES,
                "context_overlap": CONTEXT_WINDOW_OVERLAP,
                "fuse_method": "pyramid",
                "freenoise": True,
                "split_conds_to_windows": False,
            },
        }
        model_ref = ["16", 0]

    if engine == ENGINE_R2V:
        h3_inputs: dict[str, Any] = {
            "clip": ["2", 0],
            "vae": ["3", 0],
            "audio_vae": ["4", 0],
            "prompt": prompt,
            "width": width,
            "height": height,
            "length": length,
            "ref_image_size": "match",
        }
        for index, image_name in enumerate(reference_images or []):
            load_id = str(20 + index)
            graph[load_id] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
            h3_inputs[f"ref_images.ref_image_{index}"] = [load_id, 0]
        graph["6"] = {"class_type": h3_node, "inputs": h3_inputs}
    else:
        graph["5"] = {"class_type": "LoadImage", "inputs": {"image": still_filename}}
        graph["6"] = {
            "class_type": h3_node,
            "inputs": {
                "clip": ["2", 0],
                "vae": ["3", 0],
                "prompt": prompt,
                "width": width,
                "height": height,
                "length": length,
                "first_frame": ["5", 0],
            },
        }

    graph["7"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": sampler_name}}
    graph["8"] = {
        "class_type": "BasicScheduler",
        "inputs": {"model": model_ref, "scheduler": "simple", "steps": steps, "denoise": 1.0},
    }
    graph["9"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    graph["10"] = {
        "class_type": "BasicGuider",
        "inputs": {"model": model_ref, "conditioning": ["6", 0]},
    }
    graph["11"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {
            "noise": ["9", 0],
            "guider": ["10", 0],
            "sampler": ["7", 0],
            "sigmas": ["8", 0],
            "latent_image": ["6", 1],
        },
    }
    graph["12"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["11", 0], "vae": ["3", 0]},
    }
    graph["13"] = {
        "class_type": "VAEDecodeAudio",
        "inputs": {"samples": ["11", 0], "vae": ["4", 0]},
    }
    graph["14"] = {
        "class_type": "CreateVideo",
        "inputs": {"images": ["12", 0], "fps": fps, "audio": ["13", 0]},
    }
    graph["15"] = {
        "class_type": "SaveVideo",
        "inputs": {
            "video": ["14", 0],
            "filename_prefix": f"shots/{shot_id}",
            "format": "mp4",
            "format.codec": "h264",
            "format.codec.encoding": "auto",
        },
    }
    return graph
