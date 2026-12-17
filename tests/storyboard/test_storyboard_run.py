"""Storyboard generation, manifest, skip/resume and error paths (e04s01 t02)."""

from __future__ import annotations

import copy
import hashlib
import json
import struct
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief
from minimax_movies.cli import main
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.storyboard.stills import run_storyboard
from tests.storyboard.conftest import image_object_info, write_sources_manifest
from tests.conftest import tiny_png


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_manifest(movie: Path) -> dict:
    return json.loads((movie / "storyboard" / "manifest.json").read_text(encoding="utf-8"))


def _snapshot_fixture(movie: Path) -> dict:
    snap = {
        "schema_version": 1,
        "worker": "cruisah",
        "comfyui_version": "0.49.0",
        "gpu": "RTX 3060",
        "vram_total": 12884901888,
        "vram_gb": 12.0,
        "node_count": 1,
        "nodes_present": {},
        "model_choices": {},
        "image_model": {
            "model_name": "from-snapshot.safetensors",
            "unet_name": "from-snapshot.safetensors",
            "clip_name": "snapshot-clip.safetensors",
            "clip_type": "flux2",
            "vae_name": "snapshot-vae.safetensors",
            "weight_dtype": "default",
            "sampler": "lcm",
            "steps": 4,
            "nodes": {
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
            },
            "reference_nodes": None,
            "supports_reference_images": False,
        },
    }
    (movie / "capabilities.json").write_text(json.dumps(snap, indent=2), encoding="utf-8")
    return snap


def test_storyboard_cli_renders_stills_and_manifest(storyboard_fake, movie_dir, capsys):
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    plan = yaml.safe_load((movie_dir / "plan.yaml").read_text(encoding="utf-8"))
    story_dir = movie_dir / "storyboard"
    manifest = _read_manifest(movie_dir)
    assert manifest["schema_version"] == 1
    assert manifest["worker"] == "cruisah"
    assert manifest["references_conditioning"] == "prompt-only"
    assert [entry["shot"] for entry in manifest["shots"]] == ["s01", "s02", "s03", "s04"]
    for entry, shot in zip(manifest["shots"], plan["shots"]):
        still = movie_dir / entry["file"]
        assert still.is_file()
        data = still.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        assert len(data) > 0
        assert entry["status"] == "complete"
        assert entry["worker"] == "cruisah"
        assert entry["seed"] == shot["seed"]
        assert entry["digest"] == hashlib.sha256(data).hexdigest()
        assert entry["prompt_id"].startswith("pid-still-")
        assert entry["references_conditioning"] == "prompt-only"
    # one submitted graph per shot, using capability-probed names and shot seeds
    assert len(storyboard_fake.prompt_graphs) == 4
    for graph, shot in zip(storyboard_fake.prompt_graphs, plan["shots"]):
        unet = [n for n in graph.values() if n["class_type"] == "UNETLoader"][0]
        assert unet["inputs"]["unet_name"] == "flux-2-klein-9b-fp8.safetensors"
        noise = [n for n in graph.values() if n["class_type"] == "RandomNoise"][0]
        assert noise["inputs"]["noise_seed"] == shot["seed"]
        save = [n for n in graph.values() if n["class_type"] == "SaveImage"][0]
        assert save["inputs"]["filename_prefix"] == f"storyboard_{shot['id']}"
    # capabilities snapshot written under the movie dir, not the repo root
    assert (movie_dir / "capabilities.json").is_file()
    assert (story_dir / "contact-sheet.png").is_file()
    assert manifest["contact_sheet"]["file"] == "storyboard/contact-sheet.png"
    assert manifest["contact_sheet"]["shots"] == ["s01", "s02", "s03", "s04"]
    assert manifest["contact_sheet"]["digest"] == _sha256(story_dir / "contact-sheet.png")


def test_rerun_skips_completed_stills(storyboard_fake, movie_dir, capsys):
    assert _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)[0] == 0
    assert len(storyboard_fake.prompt_graphs) == 4
    manifest_before = _read_manifest(movie_dir)

    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    assert len(storyboard_fake.prompt_graphs) == 4  # nothing re-rendered
    assert _read_manifest(movie_dir)["shots"] == manifest_before["shots"]
    assert "skipped" in out.lower() or "0 rendered" in out.lower()


def test_missing_still_rerendered_and_force_rerenders_all(storyboard_fake, movie_dir, capsys):
    assert _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)[0] == 0
    assert len(storyboard_fake.prompt_graphs) == 4
    (movie_dir / "storyboard" / "s02.png").unlink()

    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    assert len(storyboard_fake.prompt_graphs) == 5  # only the missing s02 redone
    assert (movie_dir / "storyboard" / "s02.png").is_file()

    code, out, err = _run(
        capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url, "--force"
    )
    assert code == 0, out + err
    assert len(storyboard_fake.prompt_graphs) == 9  # all four redone with --force
    manifest = _read_manifest(movie_dir)
    for entry in manifest["shots"]:
        assert entry["digest"] == _sha256(movie_dir / entry["file"])


def test_changed_still_digest_is_rerendered(storyboard_fake, movie_dir, capsys):
    assert _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)[0] == 0
    (movie_dir / "storyboard" / "s03.png").write_bytes(tiny_png(8, 8, (1, 2, 3)))
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    assert len(storyboard_fake.prompt_graphs) == 5
    manifest = _read_manifest(movie_dir)
    s03 = [e for e in manifest["shots"] if e["shot"] == "s03"][0]
    assert s03["digest"] == _sha256(movie_dir / "storyboard" / "s03.png")
    assert s03["digest"] == hashlib.sha256(tiny_png(32, 18)).hexdigest()


def test_zero_byte_download_fails_naming_shot(storyboard_fake, movie_dir, capsys):
    storyboard_fake.still_bytes = b""
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 1
    combined = (out + err)
    assert "s01" in combined
    assert "zero" in combined.lower() or "empty" in combined.lower()


def test_missing_output_fails_naming_shot(storyboard_fake, movie_dir, capsys):
    storyboard_fake.drop_still_outputs = True
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 1
    combined = out + err
    assert "s01" in combined
    assert "output" in combined.lower()


def test_worker_error_fails_naming_shot(storyboard_fake, movie_dir, capsys):
    storyboard_fake.prompt_error_status = 500
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 1
    combined = out + err
    assert "s01" in combined
    assert "500" in combined


def test_existing_capabilities_json_is_used_without_probing(storyboard_fake, movie_dir, capsys):
    _snapshot_fixture(movie_dir)
    storyboard_fake.object_info = {}  # probing would fail
    storyboard_fake.calls.clear()
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    assert not any("/object_info" in call["path"] for call in storyboard_fake.calls)
    assert not any("/system_stats" in call["path"] for call in storyboard_fake.calls)
    unet = [
        n for n in storyboard_fake.prompt_graphs[0].values() if n["class_type"] == "UNETLoader"
    ][0]
    assert unet["inputs"]["unet_name"] == "from-snapshot.safetensors"


def test_reference_images_condition_graph_when_supported(
    storyboard_fake, movie_dir, capsys
):
    storyboard_fake.object_info = image_object_info(with_reference_nodes=True)
    png = tiny_png(16, 9)
    write_sources_manifest(
        movie_dir,
        [
            {"id": "src-001", "name": "style.png", "role": "style_ref"},
            {"id": "src-002", "name": "pip.png", "role": "character_ref", "character": "Pip"},
        ],
        png,
    )
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    uploads = [c for c in storyboard_fake.calls if c["path"] == "/upload/image"]
    assert len(uploads) == 8  # 2 references for each of 4 shots
    manifest = _read_manifest(movie_dir)
    assert manifest["references_conditioning"] == "image-references"
    assert all(e["references_conditioning"] == "image-references" for e in manifest["shots"])
    assert all(e["reference_images"] == ["sources/src-001-style.png", "sources/src-002-pip.png"] for e in manifest["shots"])
    for graph in storyboard_fake.prompt_graphs:
        assert any(n["class_type"] == "LoadImage" for n in graph.values())
        assert any(n["class_type"] == "ReferenceLatent" for n in graph.values())


def test_references_prompt_only_when_nodes_do_not_accept_images(
    storyboard_fake, movie_dir, capsys
):
    storyboard_fake.object_info = image_object_info(with_reference_nodes=False)
    png = tiny_png(16, 9)
    write_sources_manifest(
        movie_dir, [{"id": "src-001", "name": "style.png", "role": "style_ref"}], png
    )
    code, out, err = _run(capsys, "storyboard", str(movie_dir), "--url", storyboard_fake.base_url)
    assert code == 0, out + err
    assert not any(c["path"] == "/upload/image" for c in storyboard_fake.calls)
    manifest = _read_manifest(movie_dir)
    assert manifest["references_conditioning"] == "prompt-only"
    assert all(e["references_conditioning"] == "prompt-only" for e in manifest["shots"])
    for graph in storyboard_fake.prompt_graphs:
        assert not any(n["class_type"] == "LoadImage" for n in graph.values())
