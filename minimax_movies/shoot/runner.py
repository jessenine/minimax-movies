"""Shot runner: submit MiniMax H3 graphs sequentially, download clips, gate and QA them."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.brief import load_brief
from minimax_movies.comfy.capability import probe_capabilities
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import WorkersConfig
from minimax_movies.errors import ClipProbeError, QaUnavailable, ShootError, WorkerError
from minimax_movies.qa import retry as qa_retry
from minimax_movies.qa import semantic as qa_semantic
from minimax_movies.qa import vision as qa_vision
from minimax_movies.shoot.continuity import extract_last_frame
from minimax_movies.shoot.h3_graph import ENGINE_R2V, build_h3_graph
from minimax_movies.shoot.native import H3MetalClient
from minimax_movies.shoot.trim import h3_grid_length, trim_clip_to_frames
from minimax_movies.storyboard.stills import load_sources_manifest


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


def _extract_video_output(record: dict, shot_id: str) -> tuple[str, str, str]:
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
    raise ShootError(f"shot {shot_id}: worker returned no video output", shot_id)


def _character_refs_for_shot(movie: Path, shot: dict) -> list[Path]:
    shot_id = str(shot.get("id") or "?")
    referenced = {str(name) for name in (shot.get("references") or [])}
    paths: list[Path] = []
    for entry in load_sources_manifest(movie):
        if entry.get("status") != "ingested" or entry.get("kind") != "image":
            continue
        if entry.get("role") != "character_ref":
            continue
        if str(entry.get("character") or "") not in referenced:
            continue
        local_rel = entry.get("local")
        path = movie / str(local_rel) if local_rel else None
        if path is None or not path.is_file() or path.stat().st_size <= 0:
            raise ShootError(
                f"shot {shot_id}: character reference {entry.get('id')} local file missing: {local_rel}",
                shot_id,
            )
        paths.append(path)
    return paths


def _write_failed_meta(
    meta_path: Path,
    shot_id: str,
    config: WorkersConfig,
    shot: dict,
    attempts: int,
    error: str,
    prompt_id: str | None,
    worker_name: str | None = None,
) -> None:
    meta = {
        "schema_version": 1,
        "shot": shot_id,
        "prompt_id": prompt_id,
        "worker": worker_name or config.primary.name,
        "seed": shot.get("seed"),
        "attempts": attempts,
        "duration": shot.get("duration_seconds"),
        "file": f"shots/{shot_id}/clip.mp4",
        "digest": None,
        "status": "failed",
        "error": error,
    }
    _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")


def run_shots(
    movie_dir: str | Path,
    client: ComfyClient | None,
    config: WorkersConfig,
    *,
    force: bool = False,
    only: str | None = None,
    clip_probe_fn: Callable[[Path, dict], dict] | None = None,
    trim_fn: Callable[[Path, int, int], object] | None = None,
    qa: bool = False,
    qa_strict: bool = False,
    qa_judge: Callable[[dict, Path], dict] | None = None,
    qa_transport: Callable[[str, dict, float], dict] | None = None,
    qa_backends: list[dict] | None = None,
    qa_frame_run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    extract_frame_fn: Callable[[Path, Path], Path] | None = None,
    native_client: Any | None = None,
) -> dict[str, Any]:
    """Render each planned shot to shots/<shot-id>/clip.mp4 and shot.json (optionally with QA)."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(f"plan.yaml not found in {movie}; run `minimax_movies plan` first")
    if not brief_path.is_file():
        raise FileNotFoundError(f"brief.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise ShootError(f"plan.yaml in {movie} must be a mapping")
    brief = load_brief(brief_path)

    shot_worker = config.shot_worker
    if client is not None:
        backend = "comfyui"
        worker_name = config.primary.name
        native = None
        capability = None
        cap_path = movie / "capabilities.json"
        if cap_path.is_file():
            try:
                capability = json.loads(cap_path.read_text(encoding="utf-8"))
            except ValueError as exc:
                raise ShootError(f"capabilities.json is invalid: {exc}") from exc
        else:
            capability = probe_capabilities(client, config)
            _atomic_write_text(cap_path, json.dumps(capability, indent=2) + "\n")
    else:
        if shot_worker.kind != "h3-metal":
            raise ShootError(
                f"shot worker {shot_worker.name} has kind {shot_worker.kind}; "
                "pass a ComfyClient or configure an h3-metal shot worker"
            )
        backend = "h3-metal"
        worker_name = shot_worker.name
        native = native_client or H3MetalClient(shot_worker, config.render_defaults)
        capability = None

    shots = [s for s in (plan.get("shots") or []) if isinstance(s, dict)]
    if only is not None:
        matches = [s for s in shots if str(s.get("id")) == only]
        if not matches:
            available = ", ".join(str(s.get("id")) for s in shots)
            raise ShootError(f"unknown shot {only}; plan has {available}", only)
        shots = matches

    if clip_probe_fn is None:
        from minimax_movies.shoot import clip_probe as clip_probe_mod

        clip_probe_fn = clip_probe_mod.probe_clip
        if trim_fn is None:
            trim_fn = trim_clip_to_frames
    slug = str((brief.get("movie") or {}).get("slug") or movie.name)
    retry_limit = int(config.render_defaults.get("retry_on_worker_error", 1))
    max_attempts = 1 + max(0, retry_limit)
    quality_mode = str((brief.get("deliverable") or {}).get("quality_mode") or "draft")

    results: list[dict[str, Any]] = []
    for shot in shots:
        shot_id = str(shot.get("id"))
        shot_dir = movie / "shots" / shot_id
        shot_dir.mkdir(parents=True, exist_ok=True)
        clip_path = shot_dir / "clip.mp4"
        meta_path = shot_dir / "shot.json"

        previous: dict[str, Any] | None = None
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    previous = loaded
            except ValueError:
                previous = None
        if (
            not force
            and previous is not None
            and previous.get("status") == "done"
            and clip_path.is_file()
            and clip_path.stat().st_size > 0
            and previous.get("digest") == _sha256(clip_path.read_bytes())
        ):
            results.append({"shot": shot_id, "status": "skipped", "meta": previous})
            print(f"shoot: skipped {shot_id} (done digest matches)")
            continue

        engine = str(shot.get("engine") or "minimax-h3-image-to-video")
        uploaded_refs: list[str] = []
        still_name: str | None = None
        still_path: Path | None = None
        conditioning_info: dict[str, str] | None = None
        if engine == ENGINE_R2V:
            if backend == "h3-metal":
                raise ShootError(
                    f"shot {shot_id}: engine {ENGINE_R2V} is not supported by the native "
                    "h3-metal backend (Ref2VA weights are not installed on mac-studio)",
                    shot_id,
                )
            ref_paths = _character_refs_for_shot(movie, shot)
            if not ref_paths:
                raise ShootError(
                    f"shot {shot_id}: engine {ENGINE_R2V} has no ingested character reference "
                    "images in sources/manifest.json",
                    shot_id,
                )
            for ref_path in ref_paths:
                try:
                    uploaded_refs.append(str(client.upload_image(ref_path)["name"]))
                except WorkerError as exc:
                    raise ShootError(
                        f"shot {shot_id}: upload of reference {ref_path.name} failed: {exc}",
                        shot_id,
                    ) from exc
        else:
            continue_from = shot.get("continue_from")
            if continue_from:
                dep_clip = movie / "shots" / str(continue_from) / "clip.mp4"
                if not dep_clip.is_file() or dep_clip.stat().st_size <= 0:
                    raise ShootError(
                        f"shot {shot_id}: continuity depends on {continue_from} clip missing: "
                        f"{dep_clip}; render {continue_from} first",
                        shot_id,
                    )
                continuity_path = shot_dir / "continuity.png"
                extractor = extract_frame_fn or extract_last_frame
                extractor(dep_clip, continuity_path)
                if not continuity_path.is_file() or continuity_path.stat().st_size <= 0:
                    raise ShootError(
                        f"shot {shot_id}: continuity frame missing or empty: {continuity_path}",
                        shot_id,
                    )
                conditioning_info = {
                    "source": f"shots/{continue_from}/clip.mp4",
                    "image": f"shots/{shot_id}/continuity.png",
                }
                still_path = continuity_path
            else:
                still_path = movie / "storyboard" / f"{shot_id}.png"
                if not still_path.is_file() or still_path.stat().st_size <= 0:
                    raise ShootError(
                        f"shot {shot_id}: storyboard still missing or empty: {still_path}",
                        shot_id,
                    )
            if backend == "comfyui":
                try:
                    still_name = str(client.upload_image(still_path)["name"])
                except WorkerError as exc:
                    raise ShootError(
                        f"shot {shot_id}: upload of still failed: {exc}", shot_id
                    ) from exc

        base_seed = int(shot.get("seed") or 0)
        fps_value = int(shot.get("fps") or config.render_defaults.get("fps") or 24)
        planned_frames = int(round(float(shot.get("duration_seconds") or 0) * fps_value))
        grid_frames = (
            h3_grid_length(planned_frames) if planned_frames >= 5 else planned_frames
        )
        needs_trim = planned_frames >= 5 and grid_frames != planned_frames

        def trim_if_needed(path: Path) -> None:
            if needs_trim and trim_fn is not None:
                trim_fn(path, planned_frames, fps_value)

        def probe_with_trim(path: Path, shot_for_probe: dict) -> dict:
            try:
                return clip_probe_fn(path, shot_for_probe) or {}
            except ClipProbeError as exc:
                if not needs_trim or trim_fn is None or "duration" not in str(exc).lower():
                    raise
                trim_if_needed(path)
                return clip_probe_fn(path, shot_for_probe) or {}

        def build_graph_for(take_seed: int) -> dict:
            shot_for_take = dict(shot)
            shot_for_take["seed"] = take_seed
            return build_h3_graph(
                shot_for_take,
                still_name or "",
                capability or {},
                config.render_defaults,
                reference_images=uploaded_refs or None,
                sound=brief.get("sound") if isinstance(brief.get("sound"), dict) else None,
            )

        def render_take(take_seed: int) -> tuple[str, bytes, int]:
            if backend == "h3-metal":
                attempts_local = 0
                job_id = ""
                prompt_text = str(shot.get("prompt") or "")
                while attempts_local < max_attempts:
                    attempts_local += 1
                    take_shot = dict(shot)
                    take_shot["seed"] = take_seed
                    take_path = shot_dir / f".native-{take_seed}.mp4"
                    try:
                        job_id = native.render(
                            take_shot,
                            prompt=prompt_text,
                            first_frame=still_path,
                            references=None,
                            seed=take_seed,
                            width=int(shot.get("width") or config.render_defaults.get("width") or 1280),
                            height=int(shot.get("height") or config.render_defaults.get("height") or 720),
                            frames=grid_frames,
                            output_path=take_path,
                            timeout=float(config.render_defaults.get("job_timeout_seconds", 5400)),
                        )
                        data = take_path.read_bytes() if take_path.is_file() else b""
                    except WorkerError as exc:
                        if attempts_local < max_attempts:
                            print(
                                f"shoot: attempt {attempts_local} for {shot_id} failed ({exc}); retrying"
                            )
                            continue
                        _write_failed_meta(
                            meta_path, shot_id, config, shot, attempts_local, str(exc), job_id,
                            worker_name=worker_name,
                        )
                        print(f"shoot: failed {shot_id} after {attempts_local} attempts: {exc}")
                        raise ShootError(
                            f"shot {shot_id}: failed after {attempts_local} attempt(s): {exc}",
                            shot_id,
                        ) from exc
                    finally:
                        if take_path.exists():
                            take_path.unlink()
                    if not data:
                        error = ShootError(
                            f"shot {shot_id}: worker returned a zero-byte clip", shot_id
                        )
                        _write_failed_meta(
                            meta_path, shot_id, config, shot, attempts_local, str(error), job_id,
                            worker_name=worker_name,
                        )
                        raise error
                    return job_id or "", data, attempts_local
                raise ShootError(f"shot {shot_id}: worker retry budget exhausted", shot_id)

            graph = build_graph_for(take_seed)
            attempts_local = 0
            prompt_id: str | None = None
            while attempts_local < max_attempts:
                attempts_local += 1
                try:
                    prompt_id = client.submit(graph, client_id=f"shoot-{slug}-{shot_id}")
                    record = client.wait(prompt_id)
                    filename, subfolder, folder_type = _extract_video_output(record, shot_id)
                    data = client.download(
                        filename, subfolder=subfolder, folder_type=folder_type
                    )
                except WorkerError as exc:
                    if attempts_local < max_attempts:
                        print(
                            f"shoot: attempt {attempts_local} for {shot_id} failed ({exc}); retrying"
                        )
                        continue
                    _write_failed_meta(
                        meta_path, shot_id, config, shot, attempts_local, str(exc), prompt_id,
                        worker_name=worker_name,
                    )
                    print(f"shoot: failed {shot_id} after {attempts_local} attempts: {exc}")
                    raise ShootError(
                        f"shot {shot_id}: failed after {attempts_local} attempt(s): {exc}",
                        shot_id,
                    ) from exc
                except ShootError as exc:
                    _write_failed_meta(
                        meta_path, shot_id, config, shot, attempts_local, str(exc), prompt_id,
                        worker_name=worker_name,
                    )
                    raise
                if not data:
                    error = ShootError(
                        f"shot {shot_id}: worker returned a zero-byte clip", shot_id
                    )
                    _write_failed_meta(
                        meta_path, shot_id, config, shot, attempts_local, str(error), prompt_id,
                        worker_name=worker_name,
                    )
                    raise error
                return prompt_id or "", data, attempts_local
            raise ShootError(f"shot {shot_id}: worker retry budget exhausted", shot_id)

        if not qa:
            prompt_id, data, attempts = render_take(base_seed)
            _atomic_write_bytes(clip_path, data)
            try:
                clip_info = probe_with_trim(clip_path, shot)
            except ClipProbeError as exc:
                _write_failed_meta(
                    meta_path, shot_id, config, shot, attempts, str(exc), prompt_id,
                    worker_name=worker_name,
                )
                raise
            digest = _sha256(clip_path.read_bytes())
            meta = {
                "schema_version": 1,
                "shot": shot_id,
                "prompt_id": prompt_id,
                "worker": worker_name,
                "seed": base_seed,
                "attempts": attempts,
                "duration": shot.get("duration_seconds"),
                "file": f"shots/{shot_id}/clip.mp4",
                "digest": digest,
                "status": "done",
                "engine": engine,
                "clip": clip_info,
            }
            if conditioning_info is not None:
                meta["conditioning"] = conditioning_info
            _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")
            results.append({"shot": shot_id, "status": "done", "meta": meta})
            print(f"shoot: rendered {shot_id} ({prompt_id}, {attempts} attempt(s))")
            continue

        # --- QA path -------------------------------------------------------
        meta: dict[str, Any] = {
            "schema_version": 1,
            "shot": shot_id,
            "prompt_id": None,
            "worker": worker_name,
            "seed": base_seed,
            "attempts": 0,
            "duration": shot.get("duration_seconds"),
            "file": f"shots/{shot_id}/clip.mp4",
            "digest": None,
            "status": "done",
            "engine": engine,
            "clip": {},
        }
        if conditioning_info is not None:
            meta["conditioning"] = conditioning_info
        recorded_attempts: list[dict[str, Any]] = []
        last_clip_info: dict[str, Any] = {}

        def run_take(take_number: int, take_seed: int) -> dict[str, Any]:
            prompt_id, data, work_attempts = render_take(take_seed)
            _atomic_write_bytes(clip_path, data)
            shot_for_take = dict(shot)
            shot_for_take["seed"] = take_seed
            try:
                clip_info = probe_with_trim(clip_path, shot_for_take)
            except ClipProbeError as exc:
                _write_failed_meta(
                    meta_path, shot_id, config, shot, work_attempts, str(exc), prompt_id,
                    worker_name=worker_name,
                )
                raise
            digest = _sha256(clip_path.read_bytes())
            nonlocal last_clip_info
            last_clip_info = clip_info
            frames_info = qa_vision.prepare_qa_frames(
                movie, shot_for_take, clip_path, run=qa_frame_run
            )
            contact_abs = movie / frames_info["contact_sheet"]
            try:
                if qa_judge is not None:
                    verdict_record = qa_judge(shot_for_take, contact_abs)
                elif isinstance(shot_for_take.get("contract"), dict):
                    verdict_record = qa_semantic.judge_shot_contract(
                        shot_for_take,
                        contact_abs,
                        backends=qa_backends,
                        transport=qa_transport,
                    )
                else:
                    verdict_record = qa_vision.judge_shot(
                        shot_for_take,
                        contact_abs,
                        backends=qa_backends,
                        transport=qa_transport,
                    )
                payload = {
                    "verdict": verdict_record.get("verdict"),
                    "reason": str(verdict_record.get("reason") or ""),
                    "backend": verdict_record.get("backend"),
                    "errors": list(verdict_record.get("errors") or []),
                    "attempted_backends": list(
                        verdict_record.get("attempted_backends") or []
                    ),
                }
                if "checks" in verdict_record:
                    payload["checks"] = verdict_record.get("checks")
            except QaUnavailable as exc:
                payload = {
                    "verdict": "qa_unavailable",
                    "reason": str(exc),
                    "backend": None,
                    "errors": list(getattr(exc, "errors", [])),
                    "attempted_backends": list(getattr(exc, "backends", [])),
                }
            attempt_result = {
                "prompt_id": prompt_id,
                "verdict": payload["verdict"],
                "reason": payload["reason"],
                "backend": payload["backend"],
                "errors": payload["errors"],
                "attempted_backends": payload["attempted_backends"],
                "contact_sheet": frames_info["contact_sheet"],
                "frames": frames_info["frames"],
                "clip_digest": digest,
                "worker_attempts": work_attempts,
            }
            if "checks" in payload:
                attempt_result["checks"] = payload["checks"]
            return attempt_result

        def on_attempt(attempt: dict[str, Any]) -> None:
            recorded_attempts.append(dict(attempt))
            qa_meta = meta.get("qa") if isinstance(meta.get("qa"), dict) else {}
            meta["qa"] = qa_meta
            qa_meta["quality_mode"] = quality_mode
            qa_meta["attempts"] = list(recorded_attempts)
            qa_meta["frames"] = list(attempt.get("frames") or [])
            qa_meta["contact_sheet"] = attempt.get("contact_sheet")
            meta["prompt_id"] = attempt.get("prompt_id")
            meta["digest"] = attempt.get("clip_digest")
            meta["attempts"] = int(attempt.get("worker_attempts") or 1)
            meta["clip"] = last_clip_info
            _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")

        retry_result = qa_retry.run_with_retries(
            quality_mode=quality_mode,
            base_seed=base_seed,
            run_take=run_take,
            on_attempt=on_attempt,
        )
        qa_retry.record_retry_result(meta, retry_result)
        meta["clip"] = last_clip_info
        _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")
        results.append({"shot": shot_id, "status": meta["status"], "meta": meta})
        print(
            f"shoot: {meta['status']} {shot_id} "
            f"(qa {meta['qa']['status']}, {len(retry_result['takes'])} take(s))"
        )

    return {"schema_version": 1, "movie": slug, "shots": results}
