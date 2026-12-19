"""Reference-versus-output visual QA (reference-qa-v1).

Builds contact sheets from the movie's original reference material (character/style images and
frames from supplied character footage) and from the rendered clip, then asks the vision judge for
timestamped, evidence-backed discrepancies across facial geometry, silhouette, materials,
costume construction, physical movement, camera characteristics and historical style.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from minimax_movies import vision as base_vision
from minimax_movies.errors import QaError, QaUnavailable
from minimax_movies.qa.frames import build_labeled_contact_sheet, extract_frame, sample_labeled_frames
from minimax_movies.qa.util import ask_json
from minimax_movies.storyboard.stills import load_sources_manifest

REFERENCE_QA_VERSION = "reference-qa-v1"
CATEGORIES = (
    "facial_geometry",
    "character_silhouette",
    "material_appearance",
    "costume_construction",
    "physical_movement",
    "camera_characteristics",
    "historical_production_style",
)
OUTPUT_SAMPLE_TIMES = (0.2, 2.0, 4.0, 6.0, 7.5)


def _manifest_refs(movie_dir: Path, shot: dict[str, Any]) -> tuple[list[Path], list[Path]]:
    referenced = {str(name) for name in (shot.get("references") or [])}
    images: list[Path] = []
    videos: list[Path] = []
    for entry in load_sources_manifest(movie_dir):
        if entry.get("status") != "ingested":
            continue
        role = entry.get("role")
        local = entry.get("local")
        if not local:
            continue
        path = movie_dir / str(local)
        if not path.is_file():
            continue
        if role == "style_ref":
            if entry.get("kind") == "image":
                images.append(path)
        elif role == "character_ref" and str(entry.get("character") or "") in referenced:
            if entry.get("kind") == "image":
                images.append(path)
        elif role == "character_voice" and str(entry.get("character") or "") in referenced:
            if entry.get("kind") == "video":
                videos.append(path)
    return images, videos


def build_reference_qa_prompt(
    shot: dict[str, Any],
    *,
    output_times: tuple[float, ...] = OUTPUT_SAMPLE_TIMES,
    prompt_version: str = REFERENCE_QA_VERSION,
) -> str:
    times = ", ".join(f"{t:.1f}s" for t in output_times)
    return (
        f"Reference-versus-output visual QA ({prompt_version}) for shot {shot.get('id') or '?'}.\n"
        "Image 1 is a contact sheet of ORIGINAL reference material from the supplied footage and "
        "reference images. Image 2 is a contact sheet of frames sampled from the GENERATED clip "
        f"at {times}; each tile has its timestamp label.\n"
        "Judge the generated footage directly against the reference material. Do NOT give credit "
        "merely because written prompt attributes are present. Compare independently: facial "
        "geometry, character silhouette, material appearance, costume construction, physical "
        "movement, camera characteristics, historical production style.\n"
        "Reply with STRICT JSON only, no prose and no code fences, with exactly:\n"
        f'{{"verdict":"pass|fail|uncertain","scores":{{{",".join(f"{c}:0-10" for c in CATEGORIES)}}},'
        '"discrepancies":[{"category":"one_of_the_categories","timestamp":"2.8-4.5s",'
        '"evidence":"concrete visible difference"}],"reason":"..."}\n'
        "Every category score is required (0-10). Every discrepancy must include a timestamp or "
        "timestamp range and concrete visual evidence. Use fail if the character construction, "
        "proportions or motion materially differs from the reference; use uncertain if evidence "
        "cannot be seen."
    )


def parse_reference_result(content: str, shot_id: str) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("reference QA content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"reference QA is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("reference QA JSON must be an object")
    verdict = data.get("verdict")
    if verdict not in ("pass", "fail", "uncertain"):
        raise ValueError("reference QA verdict must be pass, fail or uncertain")
    scores_raw = data.get("scores")
    if not isinstance(scores_raw, dict):
        raise ValueError("reference QA scores must be an object")
    scores: dict[str, float] = {}
    for category in CATEGORIES:
        if category not in scores_raw:
            raise ValueError(f"reference QA scores missing {category}")
        raw = scores_raw[category]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(f"reference QA score {category} must be a number")
        if not (0 <= float(raw) <= 10):
            raise ValueError(f"reference QA score {category} must be between 0 and 10")
        scores[category] = float(raw)
    discrepancies_raw = data.get("discrepancies")
    if not isinstance(discrepancies_raw, list):
        raise ValueError("reference QA discrepancies must be a list")
    discrepancies: list[dict[str, str]] = []
    for index, item in enumerate(discrepancies_raw):
        if not isinstance(item, dict):
            raise ValueError(f"reference QA discrepancies[{index}] must be an object")
        category = item.get("category")
        if category not in CATEGORIES:
            raise ValueError(f"reference QA discrepancies[{index}] has invalid category")
        timestamp = item.get("timestamp")
        evidence = item.get("evidence")
        if not isinstance(timestamp, str) or not timestamp.strip():
            raise ValueError(f"reference QA discrepancies[{index}] needs a timestamp")
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError(f"reference QA discrepancies[{index}] needs evidence")
        discrepancies.append(
            {"category": category, "timestamp": timestamp.strip(), "evidence": evidence.strip()}
        )
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("reference QA reason must be non-empty")
    return {
        "shot_id": shot_id,
        "verdict": verdict,
        "scores": scores,
        "discrepancies": discrepancies,
        "reason": reason.strip(),
    }


def evaluate_reference_result(
    parsed: dict[str, Any], *, min_score: float = 6.0
) -> dict[str, Any]:
    failures: list[str] = []
    if parsed["verdict"] != "pass":
        failures.append(f"verdict={parsed['verdict']}")
    low = [f"{c}={parsed['scores'][c]:g}" for c in CATEGORIES if parsed["scores"][c] < min_score]
    if low:
        failures.append(f"scores below {min_score:g}: {', '.join(low)}")
    status = "passed" if not failures else "failed"
    return {
        "status": status,
        "verdict": parsed["verdict"],
        "scores": parsed["scores"],
        "discrepancies": parsed["discrepancies"],
        "reason": parsed["reason"],
        "failures": failures,
        "min_score": min_score,
    }


def prepare_reference_inputs(
    movie_dir: Path,
    shot: dict[str, Any],
    clip_path: Path,
    work_dir: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    output_times: tuple[float, ...] = OUTPUT_SAMPLE_TIMES,
    extract_fn: Callable[..., Path] | None = None,
) -> tuple[Path, Path, list[str]]:
    movie_dir = Path(movie_dir)
    images, videos = _manifest_refs(movie_dir, shot)
    if not images and not videos:
        raise QaError("reference QA needs at least one ingested character/style reference or video")
    work_dir.mkdir(parents=True, exist_ok=True)
    extractor = extract_fn or extract_frame
    ref_entries: list[tuple[str, Path]] = []
    for index, path in enumerate(images):
        ref_entries.append((f"ref-image-{index + 1}", path))
    for video_index, video in enumerate(videos):
        for frame_index, seconds in enumerate((2.5, 14.0)):
            frame_path = work_dir / f"ref-video-{video_index}-{frame_index}.png"
            frame = extractor(
                video, seconds, frame_path, ffmpeg_bin=ffmpeg_bin, run=None
            )
            ref_entries.append((f"original-{seconds:.1f}s", frame))
    reference_sheet = work_dir / "reference-sheet.png"
    build_labeled_contact_sheet(ref_entries, reference_sheet, thumb_width=420, thumb_height=315)
    out_entries, output_sheet = sample_labeled_frames(
        clip_path,
        list(output_times),
        work_dir,
        prefix="generated",
        ffmpeg_bin=ffmpeg_bin,
        extract_fn=extract_fn,
    )
    labels = [label for label, _path in ref_entries] + [label for label, _path in out_entries]
    return reference_sheet, output_sheet, labels


def run_reference_qa(
    movie_dir: str | Path,
    shot: dict[str, Any],
    clip_path: str | Path,
    *,
    backends: list[dict[str, Any]] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
    min_score: float = 6.0,
    ffmpeg_bin: str = "ffmpeg",
    output_times: tuple[float, ...] = OUTPUT_SAMPLE_TIMES,
    extract_fn: Callable[..., Path] | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    movie = Path(movie_dir)
    shot_id = str(shot.get("id") or "?")
    clip = Path(clip_path)
    shot_dir = movie / "shots" / shot_id
    work_dir = shot_dir / "qa-reference"
    reference_sheet, output_sheet, labels = prepare_reference_inputs(
        movie,
        shot,
        clip,
        work_dir,
        ffmpeg_bin=ffmpeg_bin,
        output_times=output_times,
        extract_fn=extract_fn,
    )
    prompt = build_reference_qa_prompt(shot, output_times=output_times)
    try:
        result = ask_json(
            [reference_sheet, output_sheet],
            prompt,
            parser=lambda content: parse_reference_result(content, shot_id),
            backends=backends,
            transport=transport,
        )
    except QaUnavailable as exc:
        report = {
            "schema_version": 1,
            "shot": shot_id,
            "provider": "reference-qa-v1",
            "status": "qa_unavailable",
            "prompt_version": REFERENCE_QA_VERSION,
            "reason": str(exc),
            "errors": list(getattr(exc, "errors", [])),
            "attempted_backends": list(getattr(exc, "backends", [])),
            "reference_images": [
                "sources/" + str(p.relative_to(movie / "sources")) if Path(p).is_relative_to(movie / "sources") else str(p)
                for p in [reference_sheet]
            ],
            "output_contact_sheet": str(output_sheet.relative_to(movie)).replace("\\", "/"),
        }
        if write_report:
            report_path = shot_dir / "reference_qa.json"
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise
    evaluated = evaluate_reference_result(result["parsed"], min_score=min_score)
    report = {
        "schema_version": 1,
        "shot": shot_id,
        "provider": "reference-qa-v1",
        "prompt_version": REFERENCE_QA_VERSION,
        "backend": result["backend"],
        "status": evaluated["status"],
        "verdict": evaluated["verdict"],
        "scores": evaluated["scores"],
        "discrepancies": evaluated["discrepancies"],
        "reason": evaluated["reason"],
        "failures": evaluated["failures"],
        "min_score": min_score,
        "attempted_backends": result["attempted_backends"],
        "errors": result["errors"],
        "reference_sheet": str(reference_sheet.relative_to(movie)).replace("\\", "/"),
        "output_contact_sheet": str(output_sheet.relative_to(movie)).replace("\\", "/"),
        "labels": labels,
    }
    if write_report:
        report_path = shot_dir / "reference_qa.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if evaluated["status"] != "passed":
        raise QaError(
            f"reference QA failed for shot {shot_id}: "
            f"{'; '.join(evaluated['failures']) or evaluated['reason']}"
        )
    return report
