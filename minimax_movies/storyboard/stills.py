"""Storyboard stills from a compiled plan.

Pure prompt/job/graph builders plus a fake-server-testable run loop:
- build_still_prompt: still prompt + negative prompt from the brief and one plan shot
- build_still_jobs: still jobs with sources/manifest.json reference images and conditioning mode
- build_still_graph: Flux.2 Klein image workflow using capability-probed node/model names
- run_storyboard: submit, poll, download, skip unchanged stills, write manifest and contact sheet
- make_contact_sheet: ffmpeg grid with drawtext labels, with a pure-stdlib layout fallback
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import struct
import subprocess
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from minimax_movies.brief import load_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.router import queue_depth, route_for_config
from minimax_movies.comfy.workers import WorkersConfig
from minimax_movies.errors import CapabilityError, CharacterLockError, QaError, StoryboardError, WorkerError
from minimax_movies.motion import motion_contract_clause, validate_motion_contract
from minimax_movies.plan.compiler import PlanError

NEGATIVE_PROMPT = (
    "photorealistic, realistic, 3d render, depth of field, blurry, low quality, "
    "jpeg artifacts, watermark, signature, text, gibberish letters, extra limbs, deformed"
)
MANIFEST_RELPATH = Path("storyboard") / "manifest.json"
CONTACT_SHEET_NAME = "contact-sheet.png"
CAPABILITIES_NAME = "capabilities.json"


@dataclass
class StillJob:
    shot_id: str
    order: int
    prompt: str
    negative: str
    seed: int
    width: int
    height: int
    references_conditioning: str = "prompt-only"
    reference_images: list[Path] = field(default_factory=list)


def build_still_prompt(shot: dict, brief: dict) -> tuple[str, str]:
    """Return (positive_prompt, negative_prompt) for one plan shot."""
    shot_id = str(shot.get("id") or "?")
    look = brief.get("look") or {}
    style = str(look.get("style") or "").strip()
    setting = str(look.get("setting") or "").strip()
    lighting = str(look.get("lighting") or "").strip()
    palette = str(look.get("palette") or "").strip()
    action = str(shot.get("action") or "").strip()
    camera = str(shot.get("camera") or look.get("camera_language") or "").strip()
    if not style or not setting or not action:
        raise PlanError(
            f"shot {shot_id}: empty still prompt (look.style, look.setting and action are required)",
            shot_id,
        )

    characters_by_name = {
        str(c.get("name")): c
        for c in (brief.get("characters") or [])
        if isinstance(c, dict) and c.get("name")
    }
    anchor_clauses: list[str] = []
    proportion_clauses: list[str] = []
    forbidden_terms: list[str] = []
    for name in shot.get("references") or []:
        key = str(name)
        if key not in characters_by_name:
            raise PlanError(f"shot {shot_id}: unknown character '{key}' referenced", shot_id)
        character = characters_by_name[key]
        anchors = [str(a) for a in (character.get("appearance_anchors") or [])]
        if anchors:
            anchor_clauses.append(f"{key}: {', '.join(anchors)}")
        proportions = str(character.get("proportions") or "").strip()
        if proportions:
            proportion_clauses.append(f"{key}: {proportions}")
        for term in character.get("forbidden_anatomy") or []:
            term_text = str(term).strip()
            if term_text and term_text not in forbidden_terms:
                forbidden_terms.append(term_text)

    parts = [style, f"Setting: {setting}", f"Lighting: {lighting}", f"Palette: {palette}"]
    parts.append(f"Action: {action}")
    if camera:
        parts.append(f"Camera: {camera}")
    if anchor_clauses:
        parts.append("Character anchors: " + "; ".join(anchor_clauses))
    if proportion_clauses:
        parts.append("Character proportions: " + "; ".join(proportion_clauses))
    motion_contract = shot.get("motion_contract")
    if isinstance(motion_contract, dict):
        clause = motion_contract_clause(validate_motion_contract(motion_contract, shot_id))
        if clause:
            parts.append(clause)
    positive = ". ".join(part.rstrip(".") for part in parts if part.strip()) + "."
    negative = NEGATIVE_PROMPT
    if forbidden_terms:
        negative = negative + ", " + ", ".join(forbidden_terms)
    return positive, negative


def load_sources_manifest(movie_dir: Path) -> list[dict[str, Any]]:
    path = Path(movie_dir) / "sources" / "manifest.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise StoryboardError(f"cannot read sources manifest {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StoryboardError(f"sources manifest {path} must be a JSON object")
    entries = data.get("sources") or []
    return [entry for entry in entries if isinstance(entry, dict)]


def _reference_images_for_shot(
    shot: dict, entries: list[dict[str, Any]], movie_dir: Path
) -> list[Path]:
    shot_id = str(shot.get("id") or "?")
    referenced = {str(name) for name in (shot.get("references") or [])}
    paths: list[Path] = []
    seen: set[Path] = set()
    for entry in entries:
        if entry.get("status") != "ingested" or entry.get("kind") != "image":
            continue
        role = entry.get("role")
        if role == "style_ref":
            pass
        elif role == "character_ref" and str(entry.get("character") or "") in referenced:
            pass
        else:
            continue
        local_rel = entry.get("local")
        if not local_rel:
            raise StoryboardError(
                f"shot {shot_id}: source {entry.get('id')} has no local file", shot_id
            )
        path = Path(movie_dir) / str(local_rel)
        if not path.is_file() or path.stat().st_size <= 0:
            raise StoryboardError(
                f"shot {shot_id}: source {entry.get('id')} local file missing or empty: {path}",
                shot_id,
            )
        if path not in seen:
            seen.add(path)
            paths.append(path)
    return paths


def build_still_jobs(
    plan: dict, brief: dict, movie_dir: Path, capability: dict | None
) -> list[StillJob]:
    movie_dir = Path(movie_dir)
    entries = load_sources_manifest(movie_dir)
    image_model = (capability or {}).get("image_model")
    supports_references = bool(image_model and image_model.get("supports_reference_images"))
    jobs: list[StillJob] = []
    for index, shot in enumerate(plan.get("shots") or [], 1):
        positive, negative = build_still_prompt(shot, brief)
        refs = _reference_images_for_shot(shot, entries, movie_dir)
        conditioning = "image-references" if (supports_references and refs) else "prompt-only"
        jobs.append(
            StillJob(
                shot_id=str(shot.get("id")),
                order=int(shot.get("order") or index),
                prompt=positive,
                negative=negative,
                seed=int(shot.get("seed") or 0),
                width=int(shot.get("width") or 1280),
                height=int(shot.get("height") or 720),
                references_conditioning=conditioning,
                reference_images=refs,
            )
        )
    return jobs


def build_still_graph(
    job: StillJob, image_model: dict | None, uploaded_refs: list[str] | None = None
) -> dict[str, dict[str, Any]]:
    """Build the Flux.2 Klein graph using capability-probed node and model names."""
    if not image_model or not isinstance(image_model.get("nodes"), dict):
        raise CapabilityError(
            "image model unavailable in capability snapshot; run `doctor --live --write` "
            "or let storyboard probe the worker first",
            node="image_model",
        )
    nodes = image_model["nodes"]
    required_keys = (
        "unet_loader",
        "clip_loader",
        "vae_loader",
        "clip_text_encode",
        "latent_image",
        "scheduler",
        "sampler_select",
        "guider",
        "sampler",
        "noise",
        "vae_decode",
        "save_image",
    )
    for key in required_keys:
        if key not in nodes:
            raise CapabilityError(
                f"capability snapshot image_model.nodes is missing '{key}'", node=key
            )

    graph: dict[str, dict[str, Any]] = {}
    graph["1"] = {
        "class_type": nodes["unet_loader"],
        "inputs": {
            "unet_name": image_model["unet_name"],
            "weight_dtype": image_model.get("weight_dtype", "default"),
        },
    }
    graph["2"] = {
        "class_type": nodes["clip_loader"],
        "inputs": {"clip_name": image_model["clip_name"], "type": image_model["clip_type"]},
    }
    graph["3"] = {
        "class_type": nodes["vae_loader"],
        "inputs": {"vae_name": image_model["vae_name"]},
    }
    graph["4"] = {
        "class_type": nodes["clip_text_encode"],
        "inputs": {"text": job.prompt, "clip": ["2", 0]},
    }
    graph["5"] = {
        "class_type": nodes["clip_text_encode"],
        "inputs": {"text": job.negative, "clip": ["2", 0]},
    }
    graph["6"] = {
        "class_type": nodes["latent_image"],
        "inputs": {"width": job.width, "height": job.height, "batch_size": 1},
    }
    graph["7"] = {
        "class_type": nodes["scheduler"],
        "inputs": {
            "steps": int(image_model.get("steps", 4)),
            "width": job.width,
            "height": job.height,
        },
    }
    graph["8"] = {
        "class_type": nodes["sampler_select"],
        "inputs": {"sampler_name": image_model.get("sampler", "lcm")},
    }

    positive_ref: list[Any] = ["4", 0]
    if uploaded_refs and job.references_conditioning == "image-references":
        ref_nodes = image_model.get("reference_nodes")
        if not ref_nodes:
            raise CapabilityError(
                "reference image conditioning requested but the capability snapshot has no "
                "reference nodes (LoadImage/VAEEncode/ReferenceLatent)",
                node="ReferenceLatent",
            )
        for index, uploaded in enumerate(uploaded_refs):
            load_id = str(100 + index * 2)
            encode_id = str(101 + index * 2)
            ref_id = str(200 + index)
            graph[load_id] = {
                "class_type": ref_nodes["load_image"],
                "inputs": {"image": uploaded},
            }
            graph[encode_id] = {
                "class_type": ref_nodes["vae_encode"],
                "inputs": {"pixels": [load_id, 0], "vae": ["3", 0]},
            }
            graph[ref_id] = {
                "class_type": ref_nodes["reference_latent"],
                "inputs": {"conditioning": positive_ref, "latent": [encode_id, 0]},
            }
            positive_ref = [ref_id, 0]

    graph["9"] = {
        "class_type": nodes["guider"],
        "inputs": {
            "model": ["1", 0],
            "positive": positive_ref,
            "negative": ["5", 0],
            "cfg": float(image_model.get("cfg", 1.0)),
        },
    }
    graph["10"] = {
        "class_type": nodes["noise"],
        "inputs": {"noise_seed": job.seed},
    }
    graph["11"] = {
        "class_type": nodes["sampler"],
        "inputs": {
            "noise": ["10", 0],
            "guider": ["9", 0],
            "sampler": ["8", 0],
            "sigmas": ["7", 0],
            "latent_image": ["6", 0],
        },
    }
    graph["12"] = {
        "class_type": nodes["vae_decode"],
        "inputs": {"samples": ["11", 0], "vae": ["3", 0]},
    }
    graph["13"] = {
        "class_type": nodes["save_image"],
        "inputs": {"images": ["12", 0], "filename_prefix": f"storyboard_{job.shot_id}"},
    }
    return graph


def _extract_image_output(record: dict, shot_id: str) -> tuple[str, str, str]:
    outputs = record.get("outputs") if isinstance(record, dict) else None
    if isinstance(outputs, dict):
        for node_output in outputs.values():
            if not isinstance(node_output, dict):
                continue
            images = node_output.get("images")
            if isinstance(images, list) and images:
                item = images[0]
                if isinstance(item, dict) and item.get("filename"):
                    return (
                        str(item["filename"]),
                        str(item.get("subfolder") or ""),
                        str(item.get("type") or "output"),
                    )
    raise StoryboardError(f"shot {shot_id}: worker returned no image output", shot_id)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def run_storyboard(
    movie_dir: str | Path,
    client: ComfyClient,
    config: WorkersConfig,
    *,
    force: bool = False,
    overflow_client: ComfyClient | None = None,
    continuity_lock: bool = False,
    sequence_judge: Any | None = None,
) -> dict[str, Any]:
    """Render every still in plan.yaml into storyboard/<shot-id>.png plus manifest + sheet."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(f"plan.yaml not found in {movie}; run `minimax_movies plan` first")
    if not brief_path.is_file():
        raise FileNotFoundError(f"brief.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise StoryboardError(f"plan.yaml in {movie} must be a mapping")
    brief = load_brief(brief_path)

    character_lock: dict[str, Any] | None = None
    if continuity_lock:
        from minimax_movies.characters.reference import require_ready_packages

        character_lock = require_ready_packages(movie)

    cap_path = movie / CAPABILITIES_NAME
    if cap_path.is_file():
        try:
            capability = json.loads(cap_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise StoryboardError(f"capabilities.json is invalid: {exc}") from exc
    else:
        capability = probe_capabilities(client, config)
        _atomic_write_text(cap_path, json.dumps(capability, indent=2) + "\n")

    image_model = capability.get("image_model") if isinstance(capability, dict) else None
    if not image_model:
        raise CapabilityError(
            "image model unavailable in the capability snapshot: worker lacks Flux.2 Klein "
            "nodes or model files",
            node="image_model",
        )

    jobs = build_still_jobs(plan, brief, movie, capability)
    story_dir = movie / "storyboard"
    story_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = movie / MANIFEST_RELPATH

    previous: dict[str, dict[str, Any]] = {}
    if manifest_path.is_file():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            for entry in old.get("shots") or []:
                if isinstance(entry, dict) and entry.get("shot"):
                    previous[str(entry["shot"])] = entry
        except (ValueError, AttributeError):
            previous = {}

    worker_name = config.primary.name
    overflow_worker = config.overflow
    overflow_name = overflow_worker.name if overflow_worker is not None else None
    jix_reachable = False
    if overflow_client is not None and overflow_name:
        try:
            overflow_client.queue()
            jix_reachable = True
        except WorkerError:
            jix_reachable = False
    slug = str((brief.get("movie") or {}).get("slug") or movie.name)
    entries_by_shot: dict[str, dict[str, Any]] = {}
    rendered = 0
    skipped = 0

    def _render_on(active: ComfyClient, graph: dict, shot_id: str) -> tuple[str, bytes]:
        prompt_id = active.submit(graph, client_id=f"storyboard-{slug}")
        record = active.wait(prompt_id)
        filename, subfolder, folder_type = _extract_image_output(record, shot_id)
        return prompt_id, active.download(filename, subfolder=subfolder, folder_type=folder_type)

    for job in jobs:
        target = story_dir / f"{job.shot_id}.png"
        rel_file = f"storyboard/{job.shot_id}.png"
        previous_entry = previous.get(job.shot_id)
        reusable = False
        if not force and previous_entry and previous_entry.get("status") == "complete":
            if previous_entry.get("file") == rel_file and target.is_file():
                if target.stat().st_size > 0:
                    actual = _sha256(target.read_bytes())
                    if actual == previous_entry.get("digest"):
                        reusable = True
        if reusable:
            entries_by_shot[job.shot_id] = dict(previous_entry)  # type: ignore[arg-type]
            skipped += 1
            print(f"storyboard: skipped {job.shot_id} (unchanged digest)")
            continue

        requested_worker = worker_name
        active_client = client
        if overflow_client is not None and jix_reachable and overflow_name:
            try:
                depth = queue_depth(client)
            except WorkerError:
                depth = 0
            chosen = route_for_config(config, "keyframe_still", depth, jix_reachable)
            if chosen == overflow_name:
                requested_worker = overflow_name
                active_client = overflow_client
        fallback_record: dict[str, str] | None = None

        uploaded: list[str] = []
        if job.references_conditioning == "image-references":
            for ref_path in job.reference_images:
                try:
                    uploaded.append(str(active_client.upload_image(ref_path)["name"]))
                except WorkerError as exc:
                    if active_client is overflow_client:
                        fallback_record = {
                            "from": overflow_name or "jix-omen",
                            "to": worker_name,
                            "reason": str(exc),
                        }
                        active_client = client
                        uploaded = []
                        try:
                            uploaded.append(str(active_client.upload_image(ref_path)["name"]))
                        except WorkerError as primary_exc:
                            raise StoryboardError(
                                f"shot {job.shot_id}: upload of {ref_path.name} failed: {primary_exc}",
                                job.shot_id,
                            ) from primary_exc
                        continue
                    raise StoryboardError(
                        f"shot {job.shot_id}: upload of {ref_path.name} failed: {exc}",
                        job.shot_id,
                    ) from exc

        graph = build_still_graph(job, image_model, uploaded_refs=uploaded or None)
        try:
            prompt_id, data = _render_on(active_client, graph, job.shot_id)
        except StoryboardError:
            raise
        except WorkerError as exc:
            if active_client is overflow_client:
                fallback_record = {
                    "from": overflow_name or "jix-omen",
                    "to": worker_name,
                    "reason": str(exc),
                }
                active_client = client
                try:
                    prompt_id, data = _render_on(active_client, graph, job.shot_id)
                except WorkerError as primary_exc:
                    raise StoryboardError(
                        f"shot {job.shot_id}: worker error: {primary_exc}", job.shot_id
                    ) from primary_exc
            else:
                raise StoryboardError(
                    f"shot {job.shot_id}: worker error: {exc}", job.shot_id
                ) from exc
        if not data:
            raise StoryboardError(
                f"shot {job.shot_id}: worker returned a zero-byte still", job.shot_id
            )
        _atomic_write_bytes(target, data)
        actual_worker = worker_name if active_client is client else (overflow_name or worker_name)
        relative_refs = [
            str(path.relative_to(movie)).replace("\\", "/") for path in job.reference_images
        ]
        entry: dict[str, Any] = {
            "shot": job.shot_id,
            "order": job.order,
            "prompt_id": prompt_id,
            "worker": actual_worker,
            "requested_worker": requested_worker,
            "seed": job.seed,
            "width": job.width,
            "height": job.height,
            "file": rel_file,
            "digest": _sha256(data),
            "status": "complete",
            "references_conditioning": job.references_conditioning,
            "reference_images": relative_refs,
        }
        if fallback_record is not None:
            entry["fallback"] = fallback_record
        entries_by_shot[job.shot_id] = entry
        rendered += 1
        print(f"storyboard: rendered {job.shot_id} ({prompt_id})")

    ordered_stills: list[tuple[str, Path]] = []
    for job in jobs:
        path = story_dir / f"{job.shot_id}.png"
        if path.is_file() and path.stat().st_size > 0:
            ordered_stills.append((job.shot_id, path))
    if not ordered_stills:
        raise StoryboardError(f"no stills available for contact sheet in {story_dir}")
    sheet_path = story_dir / CONTACT_SHEET_NAME
    make_contact_sheet(ordered_stills, sheet_path)

    sequence_qa: dict[str, Any] | None = None
    if continuity_lock:
        from minimax_movies.qa.sequence import run_sequence_qa

        sequence_qa = run_sequence_qa(movie, judge=sequence_judge, raise_on_fail=False)

    manifest = {
        "schema_version": 1,
        "movie": slug,
        "worker": worker_name,
        "workflow_worker": worker_name,
        "overflow_worker": overflow_name,
        "references_conditioning": (
            "image-references"
            if any(job.references_conditioning == "image-references" for job in jobs)
            else "prompt-only"
        ),
        "shots": [entries_by_shot[job.shot_id] for job in jobs],
        "contact_sheet": {
            "file": f"storyboard/{CONTACT_SHEET_NAME}",
            "shots": [shot_id for shot_id, _path in ordered_stills],
            "digest": _sha256(sheet_path.read_bytes()),
        },
    }
    if character_lock is not None:
        manifest["character_lock"] = {
            "file": character_lock.get("file", "references/packages.json"),
            "ready": bool(character_lock.get("ready")),
            "characters": list((character_lock.get("characters") or {}).keys()),
        }
    if sequence_qa is not None:
        manifest["sequence_qa"] = {
            "file": sequence_qa.get("file", "storyboard/sequence_report.json"),
            "status": sequence_qa.get("status"),
            "pairs": len(sequence_qa.get("pairs") or []),
            "failures": sequence_qa.get("failures") or [],
            "backends": sequence_qa.get("backends") or [],
        }
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(
        f"storyboard: wrote {manifest_path} "
        f"({rendered} rendered, {skipped} skipped, contact sheet {sheet_path.name})"
    )
    if sequence_qa is not None and sequence_qa.get("status") != "passed":
        raise QaError(
            "storyboard sequence QA failed: " + "; ".join(sequence_qa.get("failures") or [])
        )
    return manifest


# --------------------------------------------------------------------------- contact sheet


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise StoryboardError(f"not a PNG: {path}")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _find_font() -> str | None:
    candidates = [
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


def _escape_font(path: str) -> str:
    return path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _grid_dims(count: int, thumb_width: int, thumb_height: int) -> tuple[int, int]:
    cols = min(4, max(1, math.ceil(math.sqrt(count))))
    rows = math.ceil(count / cols)
    return cols, rows


def _run_ffmpeg_sheet(
    images: list[tuple[str, Path]],
    out_path: Path,
    thumb_width: int,
    thumb_height: int,
    cols: int,
    rows: int,
) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    font = _find_font()
    if not font:
        return False
    escaped_font = _escape_font(font)
    filters: list[str] = []
    labels: list[str] = []
    for index, (shot_id, path) in enumerate(images):
        label = shot_id.replace("'", "")
        filters.append(
            f"[{index}:v]scale={thumb_width}:{thumb_height}:force_original_aspect_ratio=decrease,"
            f"pad={thumb_width}:{thumb_height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"drawtext=fontfile='{escaped_font}':text='{label}':x=8:y=8:"
            f"fontsize=18:fontcolor=white:box=1:boxcolor=black@0.7[v{index}]"
        )
        labels.append(f"[v{index}]")
    if len(images) == 1:
        filter_complex = ";".join(filters) + f";{labels[0]}null[out]"
    else:
        layout_parts = []
        for index in range(len(images)):
            col = index % cols
            row = index // cols
            layout_parts.append(f"{col * thumb_width}_{row * thumb_height}")
        filter_complex = (
            ";".join(filters)
            + f";{''.join(labels)}xstack=inputs={len(images)}:"
            + f"layout={'|'.join(layout_parts)}:fill=black[out]"
        )
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for _shot_id, path in images:
        command.extend(["-i", str(path)])
    command.extend(["-filter_complex", filter_complex, "-map", "[out]", "-frames:v", "1", str(out_path)])
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=120, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode != 0:
        return False
    return out_path.is_file() and out_path.stat().st_size > 0


# --- pure-stdlib PNG layout fallback -----------------------------------------------------

_FONT_5X7 = {
    "s": ["01110", "10001", "10000", "01110", "00001", "10001", "01110"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "-": ["00000", "00000", "00000", "01110", "00000", "00000", "00000"],
}


def _decode_png(data: bytes) -> tuple[int, int, list[bytearray]]:
    """Decode an 8-bit non-interlaced PNG into RGB rows."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise StoryboardError("not a PNG file")
    pos = 8
    idat = bytearray()
    width = height = bit_depth = color_type = interlace = None
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _comp, _flt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
        elif tag == b"IDAT":
            idat += chunk
        elif tag == b"IEND":
            break
    if width is None or height is None or bit_depth != 8 or interlace != 0:
        raise StoryboardError("unsupported PNG (need 8-bit, non-interlaced)")
    if color_type not in (0, 2, 6):
        raise StoryboardError(f"unsupported PNG color type {color_type}")
    channels = {0: 1, 2: 3, 6: 4}[color_type]
    bpp = channels
    stride = width * channels
    raw = zlib.decompress(bytes(idat))
    rows: list[bytearray] = []
    previous = bytearray(stride)
    offset = 0
    for _y in range(height):
        filter_type = raw[offset]
        offset += 1
        row = bytearray(raw[offset : offset + stride])
        offset += stride
        if filter_type == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                row[i] = (row[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = previous[i]
                c = previous[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pred) & 0xFF
        elif filter_type != 0:
            raise StoryboardError(f"unsupported PNG filter {filter_type}")
        rows.append(row)
        previous = row
    rgb_rows: list[bytearray] = []
    for row in rows:
        rgb = bytearray(width * 3)
        for x in range(width):
            base = x * channels
            if channels == 1:
                value = row[base]
                rgb[x * 3 : x * 3 + 3] = bytes((value, value, value))
            else:
                rgb[x * 3 : x * 3 + 3] = row[base : base + 3]
        rgb_rows.append(rgb)
    return width, height, rgb_rows


def _encode_png(width: int, height: int, rows: list[bytearray]) -> bytes:
    raw = b"".join(b"\x00" + bytes(row) for row in rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _draw_label(canvas_rows: list[bytearray], width: int, x0: int, y0: int, label: str, scale: int = 2) -> None:
    glyph_w = 5 * scale
    glyph_h = 7 * scale
    spacing = glyph_w + scale
    box_w = len(label) * spacing + 4
    box_h = glyph_h + 4
    for y in range(y0 - 2, y0 + box_h):
        for x in range(x0 - 2, x0 + box_w):
            if 0 <= x < width and 0 <= y < len(canvas_rows):
                canvas_rows[y][x * 3 : x * 3 + 3] = b"\x00\x00\x00"
    for char_index, char in enumerate(label):
        glyph = _FONT_5X7.get(char)
        if not glyph:
            continue
        gx = x0 + char_index * spacing
        for row_index, row in enumerate(glyph):
            for col_index, bit in enumerate(row):
                if bit != "1":
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        px = gx + col_index * scale + dx
                        py = y0 + row_index * scale + dy
                        if 0 <= px < width and 0 <= py < len(canvas_rows):
                            canvas_rows[py][px * 3 : px * 3 + 3] = b"\xff\xff\xff"


def _pure_layout_sheet(
    images: list[tuple[str, Path]],
    out_path: Path,
    thumb_width: int,
    thumb_height: int,
    cols: int,
    rows: int,
) -> None:
    canvas_w = cols * thumb_width
    canvas_h = rows * thumb_height
    canvas = [bytearray(canvas_w * 3) for _ in range(canvas_h)]
    for index, (shot_id, path) in enumerate(images):
        src_w, src_h, src_rows = _decode_png(path.read_bytes())
        cell_col = index % cols
        cell_row = index // cols
        cell_x = cell_col * thumb_width
        cell_y = cell_row * thumb_height
        scale = min(thumb_width / src_w, thumb_height / src_h)
        new_w = max(1, int(src_w * scale))
        new_h = max(1, int(src_h * scale))
        off_x = cell_x + (thumb_width - new_w) // 2
        off_y = cell_y + (thumb_height - new_h) // 2
        for y in range(new_h):
            src_y = min(src_h - 1, int(y * src_h / new_h))
            src_row = src_rows[src_y]
            dest_row = canvas[off_y + y]
            for x in range(new_w):
                src_x = min(src_w - 1, int(x * src_w / new_w))
                dest_row[(off_x + x) * 3 : (off_x + x) * 3 + 3] = src_row[
                    src_x * 3 : src_x * 3 + 3
                ]
        _draw_label(canvas, canvas_w, cell_x + 8, cell_y + 8, shot_id)
    data = _encode_png(canvas_w, canvas_h, canvas)
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(out_path)


def make_contact_sheet(
    images: list[tuple[str, Path]],
    out_path: str | Path,
    *,
    thumb_width: int = 320,
    thumb_height: int = 180,
) -> Path:
    """Write a labelled grid of stills in shot order (ffmpeg drawtext, else pure layout)."""
    if not images:
        raise StoryboardError("cannot build a contact sheet with no stills")
    validated: list[tuple[str, Path]] = []
    for shot_id, path in images:
        file_path = Path(path)
        if not file_path.is_file() or file_path.stat().st_size <= 0:
            raise StoryboardError(f"still for shot {shot_id} is missing or empty: {file_path}")
        validated.append((str(shot_id), file_path))
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    cols, rows = _grid_dims(len(validated), thumb_width, thumb_height)
    if _run_ffmpeg_sheet(validated, out, thumb_width, thumb_height, cols, rows):
        return out
    try:
        _pure_layout_sheet(validated, out, thumb_width, thumb_height, cols, rows)
    except StoryboardError:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        raise StoryboardError(f"failed to build contact sheet: {exc}") from exc
    return out
