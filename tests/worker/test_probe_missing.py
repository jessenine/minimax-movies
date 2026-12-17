"""Missing required node or empty model choice raises CapabilityError (e03s02 t02)."""

from __future__ import annotations

import copy

import pytest

from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CapabilityError


def _full_info() -> dict:
    return {
        "MiniMaxH3ImageToVideo": {
            "input": {"required": {"model": [["h3.safetensors"]], "vae": [["h3_vae.safetensors"]]}}
        },
        "MiniMaxH3ReferenceToVideo": {"input": {"required": {"model": [["h3.safetensors"]]}}},
        "MiniMaxH3ContextWindows": {"input": {"required": {}}},
        "MiniMaxH3ImageConditioning": {"input": {"required": {}}},
        "MiniMaxH3AddGuide": {"input": {"required": {}}},
        "MiniMaxH3SigmaShift": {"input": {"required": {}}},
        "EmptyMiniMaxH3LatentAV": {"input": {"required": {}}},
        "MiniMaxMusic3TextEncode": {"input": {"required": {"clip": [["music_clip.safetensors"]]}}},
        "EmptyMiniMaxMusic3LatentAudio": {"input": {"required": {}}},
    }


def _probe(fake_comfy, info):
    fake_comfy.object_info = info
    cfg = load_workers_config()
    return probe_capabilities(ComfyClient(fake_comfy.base_url), cfg)


def test_missing_required_node_raises_naming_node(fake_comfy):
    info = _full_info()
    del info["MiniMaxH3ImageToVideo"]
    with pytest.raises(CapabilityError) as exc:
        _probe(fake_comfy, info)
    err = exc.value
    assert err.node == "MiniMaxH3ImageToVideo"
    assert "MiniMaxH3ImageToVideo" in str(err)
    assert "missing" in str(err).lower()


def test_empty_model_choice_raises_naming_node_and_field(fake_comfy):
    info = _full_info()
    info["MiniMaxH3ImageToVideo"]["input"]["required"]["vae"] = [[], {}]
    with pytest.raises(CapabilityError) as exc:
        _probe(fake_comfy, info)
    err = exc.value
    assert err.node == "MiniMaxH3ImageToVideo"
    assert err.field == "vae"
    assert "MiniMaxH3ImageToVideo" in str(err)
    assert "vae" in str(err)


def test_empty_clip_choice_raises_naming_node_and_field(fake_comfy):
    info = _full_info()
    info["MiniMaxMusic3TextEncode"]["input"]["required"]["clip"] = [[]]
    with pytest.raises(CapabilityError) as exc:
        _probe(fake_comfy, info)
    err = exc.value
    assert err.node == "MiniMaxMusic3TextEncode"
    assert err.field == "clip"
    assert "clip" in str(err)


def test_empty_loader_choice_raises_naming_loader(fake_comfy):
    info = _full_info()
    # make native nodes link-only, then supply a loader with no H3 model files
    info["MiniMaxH3ImageToVideo"] = {"input": {"required": {"clip": ["CLIP", {}], "vae": ["VAE", {}]}}}
    info["MiniMaxH3ReferenceToVideo"] = {"input": {"required": {"clip": ["CLIP", {}]}}}
    info["MiniMaxMusic3TextEncode"] = {"input": {"required": {"clip": ["CLIP", {}]}}}
    info["UNETLoader"] = {"input": {"required": {"unet_name": [["flux-2-klein-9b-fp8.safetensors"]]}}}
    info["VAELoader"] = {"input": {"required": {"vae_name": [["ae.safetensors"]]}}}
    info["CLIPLoader"] = {"input": {"required": {"clip_name": [["clip_l.safetensors"]]}}}
    with pytest.raises(CapabilityError) as exc:
        _probe(fake_comfy, info)
    err = exc.value
    assert err.node == "UNETLoader"
    assert err.field == "unet_name"
    assert "UNETLoader" in str(err)


def test_no_model_choices_anywhere_raises(fake_comfy):
    info = _full_info()
    info["MiniMaxH3ImageToVideo"] = {"input": {"required": {"clip": ["CLIP", {}], "vae": ["VAE", {}]}}}
    info["MiniMaxH3ReferenceToVideo"] = {"input": {"required": {"clip": ["CLIP", {}]}}}
    info["MiniMaxMusic3TextEncode"] = {"input": {"required": {"clip": ["CLIP", {}]}}}
    with pytest.raises(CapabilityError) as exc:
        _probe(fake_comfy, info)
    assert "model choices" in str(exc.value).lower()


def test_probe_accepts_copy_of_info_without_mutating(fake_comfy):
    info = copy.deepcopy(_full_info())
    snap = _probe(fake_comfy, info)
    assert snap["model_choices"]
    assert info == _full_info()
