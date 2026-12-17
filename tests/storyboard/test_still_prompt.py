"""Still prompt builder, reference resolution and image graph (e04s01 t01)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CapabilityError, StoryboardError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import PlanError, compile_plan
from minimax_movies.storyboard.stills import (
    StillJob,
    build_still_graph,
    build_still_jobs,
    build_still_prompt,
)
from tests.conftest import tiny_png
from tests.storyboard.conftest import (
    EXAMPLE,
    image_object_info,
    write_sources_manifest,
)


@pytest.fixture()
def brief():
    return copy.deepcopy(load_brief(EXAMPLE))


@pytest.fixture()
def plan(brief):
    return compile_plan(brief, load_question_bank())


@pytest.fixture()
def movie_dir(tmp_path, brief, plan):
    from minimax_movies.brief import write_brief
    from minimax_movies.plan.compiler import plan_yaml

    movie = tmp_path / "movie"
    movie.mkdir()
    write_brief(movie / "brief.yaml", brief)
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    return movie


def _snapshot(fake_comfy, with_refs=False):
    fake_comfy.object_info = image_object_info(with_reference_nodes=with_refs)
    cfg = load_workers_config()
    return probe_capabilities(ComfyClient(fake_comfy.base_url), cfg)


def test_capability_probe_records_image_model_names(fake_comfy):
    snap = _snapshot(fake_comfy, with_refs=False)
    model = snap["image_model"]
    assert model["unet_name"] == "flux-2-klein-9b-fp8.safetensors"
    assert model["clip_name"] == "qwen_3_8b_fp8mixed.safetensors"
    assert model["clip_type"] == "flux2"
    assert model["vae_name"] == "flux2-vae.safetensors"
    assert model["sampler"] == "lcm"
    assert model["weight_dtype"] == "default"
    assert model["steps"] == 4
    assert model["nodes"]["save_image"] == "SaveImage"
    assert model["nodes"]["latent_image"] == "EmptyFlux2LatentImage"
    assert model["supports_reference_images"] is False
    assert model["reference_nodes"] is None


def test_capability_probe_records_reference_nodes(fake_comfy):
    snap = _snapshot(fake_comfy, with_refs=True)
    model = snap["image_model"]
    assert model["supports_reference_images"] is True
    assert model["reference_nodes"] == {
        "load_image": "LoadImage",
        "vae_encode": "VAEEncode",
        "reference_latent": "ReferenceLatent",
    }


def test_capability_probe_without_image_nodes_has_no_image_model(fake_comfy):
    fake_comfy.object_info = image_object_info(with_reference_nodes=False)
    for node in ("UNETLoader", "CLIPLoader", "VAELoader", "EmptyFlux2LatentImage", "SaveImage"):
        fake_comfy.object_info.pop(node)
    cfg = load_workers_config()
    snap = probe_capabilities(ComfyClient(fake_comfy.base_url), cfg)
    assert snap.get("image_model") is None


def test_build_still_prompt_has_look_action_camera_and_anchors(brief, plan):
    shot = plan["shots"][0]
    positive, negative = build_still_prompt(shot, brief)
    look = brief["look"]
    for value in (look["style"], look["setting"], look["lighting"], look["palette"]):
        assert value in positive
    assert shot["action"] in positive
    assert shot["camera"] in positive
    for anchor in brief["characters"][0]["appearance_anchors"]:
        assert anchor in positive
    assert "Pip" in positive
    for word in ("blurry", "low quality", "watermark"):
        assert word in negative.lower()


def test_build_still_prompt_unknown_character_raises_plan_error(brief, plan):
    shot = copy.deepcopy(plan["shots"][0])
    shot["references"] = ["Ghost"]
    with pytest.raises(PlanError) as exc:
        build_still_prompt(shot, brief)
    message = str(exc.value)
    assert "s01" in message
    assert "Ghost" in message


def test_build_still_prompt_empty_action_raises_naming_shot(brief, plan):
    shot = copy.deepcopy(plan["shots"][0])
    shot["action"] = "   "
    with pytest.raises(PlanError) as exc:
        build_still_prompt(shot, brief)
    assert "s01" in str(exc.value)


def test_build_still_jobs_prompt_only_when_references_unsupported(
    fake_comfy, brief, plan, movie_dir
):
    png = tiny_png(16, 9)
    write_sources_manifest(
        movie_dir,
        [
            {"id": "src-001", "name": "style.png", "role": "style_ref"},
            {"id": "src-002", "name": "pip.png", "role": "character_ref", "character": "Pip"},
        ],
        png,
    )
    capability = _snapshot(fake_comfy, with_refs=False)
    jobs = build_still_jobs(plan, brief, movie_dir, capability)
    assert len(jobs) == 4
    for job in jobs:
        assert job.references_conditioning == "prompt-only"
        assert len(job.reference_images) == 2
        assert all(path.is_file() for path in job.reference_images)
        assert job.shot_id == job.shot_id.strip()
        assert job.prompt and job.negative


def test_build_still_jobs_character_refs_only_for_referenced_characters(
    fake_comfy, brief, plan, movie_dir
):
    png = tiny_png(16, 9)
    write_sources_manifest(
        movie_dir,
        [
            {"id": "src-001", "name": "style.png", "role": "style_ref"},
            {"id": "src-002", "name": "pip.png", "role": "character_ref", "character": "Pip"},
            {"id": "src-003", "name": "narrator.png", "role": "character_ref", "character": "Nobody"},
        ],
        png,
    )
    capability = _snapshot(fake_comfy, with_refs=True)
    plan = copy.deepcopy(plan)
    plan["shots"][1]["references"] = []
    jobs = build_still_jobs(plan, brief, movie_dir, capability)
    assert all(job.references_conditioning == "image-references" for job in jobs[:1])
    assert [p.name for p in jobs[0].reference_images] == ["src-001-style.png", "src-002-pip.png"]
    assert [p.name for p in jobs[1].reference_images] == ["src-001-style.png"]
    # the unreferenced character ref is never attached
    assert all("src-003" not in p.name for job in jobs for p in job.reference_images)


def test_build_still_jobs_missing_source_file_raises_storyboard_error(
    fake_comfy, brief, plan, movie_dir
):
    png = tiny_png(16, 9)
    write_sources_manifest(
        movie_dir, [{"id": "src-001", "name": "style.png", "role": "style_ref"}], png
    )
    (movie_dir / "sources" / "src-001-style.png").unlink()
    capability = _snapshot(fake_comfy, with_refs=False)
    with pytest.raises(StoryboardError) as exc:
        build_still_jobs(plan, brief, movie_dir, capability)
    assert "src-001" in str(exc.value)


def _job(plan, brief):
    positive, negative = build_still_prompt(plan["shots"][0], brief)
    shot = plan["shots"][0]
    return StillJob(
        shot_id=shot["id"],
        order=shot["order"],
        prompt=positive,
        negative=negative,
        seed=shot["seed"],
        width=shot["width"],
        height=shot["height"],
    )


def test_build_still_graph_uses_capability_names(fake_comfy, brief, plan):
    capability = _snapshot(fake_comfy, with_refs=False)
    model = capability["image_model"]
    job = _job(plan, brief)
    graph = build_still_graph(job, model, uploaded_refs=None)
    by_class = {}
    for node_id, node in graph.items():
        by_class.setdefault(node["class_type"], []).append(node)
    assert model["nodes"]["unet_loader"] in by_class
    unet = by_class[model["nodes"]["unet_loader"]][0]["inputs"]
    assert unet["unet_name"] == model["unet_name"]
    clip = by_class[model["nodes"]["clip_loader"]][0]["inputs"]
    assert clip["clip_name"] == model["clip_name"]
    assert clip["type"] == model["clip_type"]
    vae = by_class[model["nodes"]["vae_loader"]][0]["inputs"]
    assert vae["vae_name"] == model["vae_name"]
    texts = [n["inputs"]["text"] for n in by_class[model["nodes"]["clip_text_encode"]]]
    assert job.prompt in texts
    assert job.negative in texts
    latent = by_class[model["nodes"]["latent_image"]][0]["inputs"]
    assert latent["width"] == 1280 and latent["height"] == 720
    noise = by_class[model["nodes"]["noise"]][0]["inputs"]
    assert noise["noise_seed"] == job.seed
    save = by_class[model["nodes"]["save_image"]][0]["inputs"]
    assert save["filename_prefix"] == f"storyboard_{job.shot_id}"
    assert model["nodes"]["reference_latent"] not in by_class
    assert model["nodes"]["load_image"] not in by_class if "load_image" in model["nodes"] else True


def test_build_still_graph_requires_capability_image_model(brief, plan):
    job = _job(plan, brief)
    with pytest.raises(CapabilityError) as exc:
        build_still_graph(job, None, uploaded_refs=None)
    assert "image model" in str(exc.value).lower()


def test_build_still_graph_wires_references_when_uploaded(fake_comfy, brief, plan):
    capability = _snapshot(fake_comfy, with_refs=True)
    model = capability["image_model"]
    job = _job(plan, brief)
    job.references_conditioning = "image-references"
    graph = build_still_graph(job, model, uploaded_refs=["ref-a.png", "ref-b.png"])
    loads = [n for n in graph.values() if n["class_type"] == model["reference_nodes"]["load_image"]]
    assert sorted(n["inputs"]["image"] for n in loads) == ["ref-a.png", "ref-b.png"]
    encodes = [n for n in graph.values() if n["class_type"] == model["reference_nodes"]["vae_encode"]]
    assert len(encodes) == 2
    ref_latents = [
        (node_id, n) for node_id, n in graph.items() if n["class_type"] == model["reference_nodes"]["reference_latent"]
    ]
    assert len(ref_latents) == 2
    # chained: first ref conditions on text encode, second on the first reference latent
    text_encode_id = next(
        node_id for node_id, n in graph.items() if n["class_type"] == model["nodes"]["clip_text_encode"] and n["inputs"]["text"] == job.prompt
    )
    first_id, first = ref_latents[0]
    assert first["inputs"]["conditioning"] == [text_encode_id, 0]
    second_id, second = ref_latents[1]
    assert second["inputs"]["conditioning"] == [first_id, 0]
    guider = [n for n in graph.values() if n["class_type"] == model["nodes"]["guider"]][0]
    assert guider["inputs"]["positive"] == [second_id, 0]


def test_build_still_graph_references_without_reference_nodes_raises(fake_comfy, brief, plan):
    capability = _snapshot(fake_comfy, with_refs=False)
    model = capability["image_model"]
    job = _job(plan, brief)
    job.references_conditioning = "image-references"
    with pytest.raises(CapabilityError) as exc:
        build_still_graph(job, model, uploaded_refs=["ref-a.png"])
    assert "reference" in str(exc.value).lower()
