"""Live capability probe: prove required MiniMax H3 / Music 3 nodes and model files exist.

Reads the real /object_info from a ComfyUI worker and records:
- comfyui_version, GPU name and VRAM from /system_stats
- nodes_present: every node in workers.<primary>.required_nodes
- model_choices: clip/vae/model combo lists (from required node inputs when present, and from
  loader nodes such as UNETLoader / VAELoader / CLIPLoader filtered to MiniMax H3/Music files)

A missing node, an empty model choice or no model choices at all raises CapabilityError naming
the node and field; a partial snapshot is never returned.
"""

from __future__ import annotations

from typing import Any

from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import WorkersConfig
from minimax_movies.errors import CapabilityError, WorkerError

SCHEMA_VERSION = 1
MODEL_FIELDS = ("model", "vae", "clip")
LOADER_FIELDS = {
    "UNETLoader": ("unet_name",),
    "VAELoader": ("vae_name",),
    "CLIPLoader": ("clip_name",),
    "DualCLIPLoader": ("clip_name1", "clip_name2"),
    "LoraLoaderModelOnly": ("lora_name",),
}
H3_MARKERS = ("minimax", "h3", "music3")

IMAGE_GRAPH_NODES = {
    "unet_loader": "UNETLoader",
    "clip_loader": "CLIPLoader",
    "vae_loader": "VAELoader",
    "clip_text_encode": "CLIPTextEncode",
    "latent_image": "EmptyFlux2LatentImage",
    "scheduler": "Flux2Scheduler",
    "sampler_select": "KSamplerSelect",
    "guider": "CFGGuider",
    "sampler": "SamplerCustomAdvanced",
    "noise": "RandomNoise",
    "vae_decode": "VAEDecode",
    "save_image": "SaveImage",
}
REFERENCE_GRAPH_NODES = {
    "load_image": "LoadImage",
    "vae_encode": "VAEEncode",
    "reference_latent": "ReferenceLatent",
}


def _combo_choices(spec: Any) -> list[str] | None:
    """Return the string choices of a ComfyUI combo input spec, or None if not a combo."""
    if isinstance(spec, list) and spec and isinstance(spec[0], list):
        values = spec[0]
        if all(isinstance(value, str) for value in values):
            return list(values)
    if (
        isinstance(spec, list)
        and len(spec) >= 2
        and spec[0] == "COMBO"
        and isinstance(spec[1], dict)
    ):
        options = spec[1].get("options")
        if isinstance(options, list) and all(isinstance(value, str) for value in options):
            return list(options)
    return None


def _field_combo(object_info: dict[str, Any], node: str, field: str) -> list[str] | None:
    meta = object_info.get(node)
    for name, spec in _iter_inputs(meta):
        if name == field:
            return _combo_choices(spec)
    return None


def _pick_preferred(choices: list[str], preferences: list[str]) -> str | None:
    lowered = [(value, value.lower()) for value in choices]
    for preference in preferences:
        needle = preference.lower()
        for value, low in lowered:
            if needle in low:
                return value
    return choices[0] if choices else None


def _probe_image_model(object_info: dict[str, Any]) -> dict[str, Any] | None:
    """Record the Flux.2 Klein loader/model names from /object_info, never from memory."""
    if not all(node in object_info for node in IMAGE_GRAPH_NODES.values()):
        return None
    unets = _field_combo(object_info, "UNETLoader", "unet_name")
    clips = _field_combo(object_info, "CLIPLoader", "clip_name")
    clip_types = _field_combo(object_info, "CLIPLoader", "type")
    vaes = _field_combo(object_info, "VAELoader", "vae_name")
    if not (unets and clips and clip_types and vaes):
        return None
    if "flux2" not in clip_types:
        return None
    unet = _pick_preferred(unets, ["flux-2-klein", "klein", "flux-2"])
    clip = _pick_preferred(clips, ["qwen_3_8b_fp8mixed", "qwen_3_8b"])
    vae = _pick_preferred(vaes, ["flux2-vae", "flux2"])
    if not unet or not clip or not vae:
        return None
    weight_dtypes = _field_combo(object_info, "UNETLoader", "weight_dtype") or []
    samplers = _field_combo(object_info, "KSamplerSelect", "sampler_name") or []
    reference_nodes = (
        dict(REFERENCE_GRAPH_NODES)
        if all(node in object_info for node in REFERENCE_GRAPH_NODES.values())
        else None
    )
    return {
        "model_name": unet,
        "unet_name": unet,
        "clip_name": clip,
        "clip_type": "flux2",
        "vae_name": vae,
        "weight_dtype": _pick_preferred(weight_dtypes, ["default"]) or "default",
        "sampler": _pick_preferred(samplers, ["lcm", "euler"]) or "lcm",
        "cfg": 1.0,
        "steps": 4,
        "nodes": dict(IMAGE_GRAPH_NODES),
        "reference_nodes": reference_nodes,
        "supports_reference_images": reference_nodes is not None,
    }



def _iter_inputs(meta: Any):
    inputs = meta.get("input") if isinstance(meta, dict) else None
    if not isinstance(inputs, dict):
        return
    for section in ("required", "optional"):
        fields = inputs.get(section)
        if isinstance(fields, dict):
            for field, spec in fields.items():
                yield field, spec


def probe_capabilities(
    client: ComfyClient,
    config: WorkersConfig,
    *,
    overflow_client: ComfyClient | None = None,
) -> dict[str, Any]:
    """Probe the primary worker and return a capability snapshot, or raise CapabilityError."""
    stats = client.system_stats()
    object_info = client.object_info()

    required_nodes = list(config.primary.required_nodes)
    nodes_present: dict[str, bool] = {}
    model_choices: dict[str, dict[str, list[str]]] = {}

    for node in required_nodes:
        if not node or node not in object_info:
            raise CapabilityError(f"required node missing from /object_info: {node}", node=node)
        nodes_present[node] = True
        for field, spec in _iter_inputs(object_info.get(node)):
            if field not in MODEL_FIELDS:
                continue
            choices = _combo_choices(spec)
            if choices is None:
                continue
            if not choices:
                raise CapabilityError(
                    f"node {node} field {field} has no model choices", node=node, field=field
                )
            model_choices.setdefault(node, {})[field] = choices

    for loader, fields in LOADER_FIELDS.items():
        meta = object_info.get(loader)
        if not isinstance(meta, dict):
            continue
        by_field = {field: spec for field, spec in _iter_inputs(meta)}
        for field in fields:
            spec = by_field.get(field)
            if spec is None:
                continue
            choices = _combo_choices(spec)
            if choices is None:
                continue
            if not choices:
                raise CapabilityError(
                    f"node {loader} field {field} has no model choices", node=loader, field=field
                )
            filtered = [
                value
                for value in choices
                if any(marker in value.lower() for marker in H3_MARKERS)
            ]
            if not filtered:
                if loader == "LoraLoaderModelOnly":
                    # LoRA choices are optional; turbo mode fails closed when none is probed.
                    continue
                raise CapabilityError(
                    f"node {loader} field {field} offers no MiniMax H3/Music model files",
                    node=loader,
                    field=field,
                )
            model_choices.setdefault(loader, {})[field] = filtered

    if not model_choices:
        raise CapabilityError(
            "no model choices found in /object_info (expected model/vae/clip combo lists)",
            node=None,
            field=None,
        )

    system = stats.get("system") if isinstance(stats, dict) and isinstance(stats.get("system"), dict) else {}
    devices = stats.get("devices") if isinstance(stats, dict) and isinstance(stats.get("devices"), list) else []
    device = devices[0] if devices and isinstance(devices[0], dict) else {}
    comfyui_version = str(system.get("comfyui_version") or "unknown")
    gpu = str(device.get("name") or "unknown")
    vram_total = int(device.get("vram_total") or 0)
    vram_gb = round(vram_total / (1024 ** 3), 2) if vram_total else 0.0

    snapshot: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "worker": config.primary.name,
        "comfyui_version": comfyui_version,
        "gpu": gpu,
        "vram_total": vram_total,
        "vram_gb": vram_gb,
        "node_count": len(object_info),
        "nodes_present": nodes_present,
        "model_choices": model_choices,
        "image_model": _probe_image_model(object_info),
    }

    overflow = config.overflow
    if overflow is not None and overflow_client is not None:
        try:
            overflow_stats = overflow_client.system_stats()
            overflow_system = (
                overflow_stats.get("system")
                if isinstance(overflow_stats, dict) and isinstance(overflow_stats.get("system"), dict)
                else {}
            )
            snapshot["overflow"] = {
                "worker": overflow.name,
                "reachable": True,
                "comfyui_version": str(overflow_system.get("comfyui_version") or "unknown"),
            }
        except WorkerError as exc:
            snapshot["overflow"] = {
                "worker": overflow.name,
                "reachable": False,
                "detail": str(exc),
            }

    return snapshot
