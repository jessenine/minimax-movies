"""Movie workspace status report: per-shot pipeline state from workspace artifacts.

Pure file reading, no worker calls: plan.yaml -> storyboard/ -> shots/<id>/shot.json + clip.mp4
-> final/manifest.json + final/<slug>.mp4. States advance
planned -> stilled -> rendered -> qa_passed -> assembled; a failed QA verdict or unavailable
judge is recorded in notes and never shown as passed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

STATES = ("planned", "stilled", "rendered", "qa_passed", "assembled")
_RENDERED_META_STATUSES = {"done", "qa_failed", "qa_unavailable"}


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _non_empty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _qa_summary(qa: Any) -> dict[str, Any] | None:
    if not isinstance(qa, dict):
        return None
    attempts = [a for a in (qa.get("attempts") or []) if isinstance(a, dict)]
    last = attempts[-1] if attempts else {}
    status = str(qa.get("status") or "")
    summary: dict[str, Any] = {
        "status": status or None,
        "backend": last.get("backend"),
        "verdict": last.get("verdict"),
        "reason": last.get("reason"),
        "takes": len(attempts),
    }
    if not summary["status"] and not summary["verdict"]:
        return None
    return summary


def _notes_for(meta: dict[str, Any] | None, qa: dict[str, Any] | None) -> list[str]:
    notes: list[str] = []
    if isinstance(meta, dict):
        status = str(meta.get("status") or "")
        if status == "failed" and meta.get("error"):
            notes.append(f"render failed: {meta['error']}")
        elif status == "qa_failed" and not (qa and qa.get("reason")):
            notes.append("qa failed")
    if qa:
        if qa.get("status") == "failed" and qa.get("reason"):
            notes.append(f"qa failed: {qa['reason']}")
        elif qa.get("status") == "qa_unavailable" and meta:
            tried = meta.get("qa", {}).get("attempted_backends") if isinstance(meta.get("qa"), dict) else None
            notes.append(
                "qa unavailable (backends tried: "
                + (", ".join(str(b) for b in tried or []) or "none")
                + ")"
            )
    return notes


def build_status(movie_dir: str | Path) -> dict[str, Any]:
    """Derive the pipeline status of every planned shot in a movie workspace."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(
            f"plan.yaml not found in {movie}; run `minimax_movies plan` first"
        )
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise ValueError(f"plan.yaml in {movie} must be a mapping")
    shots = [s for s in (plan.get("shots") or []) if isinstance(s, dict)]

    story_dir = movie / "storyboard"
    story_manifest = _read_json(story_dir / "manifest.json") or {}
    stills_by_shot: dict[str, dict[str, Any]] = {}
    for entry in story_manifest.get("shots") or []:
        if isinstance(entry, dict) and entry.get("shot"):
            stills_by_shot[str(entry["shot"])] = entry

    final_manifest = _read_json(movie / "final" / "manifest.json")
    final_section: dict[str, Any] | None = None
    assembled_ids: set[str] = set()
    slug = str((final_manifest or {}).get("movie") or movie.name)
    if final_manifest is not None:
        output = final_manifest.get("output") if isinstance(final_manifest.get("output"), dict) else {}
        rel_file = str(output.get("file") or f"final/{slug}.mp4")
        present = _non_empty_file(movie / rel_file)
        final_section = {
            "file": rel_file,
            "present": present,
            "allow_partial": bool(final_manifest.get("allow_partial")),
            "expected_duration_seconds": final_manifest.get("expected_duration_seconds"),
        }
        if present:
            assembled_ids = {
                str(s.get("shot"))
                for s in (final_manifest.get("shots") or [])
                if isinstance(s, dict) and s.get("shot")
            }

    entries: list[dict[str, Any]] = []
    counts = {state: 0 for state in STATES}
    ordered = sorted(
        shots,
        key=lambda s: (int(s.get("order") or 0), str(s.get("id") or "")),
    )
    for shot in ordered:
        shot_id = str(shot.get("id") or "?")
        still_manifest_entry = stills_by_shot.get(shot_id)
        still_path = story_dir / f"{shot_id}.png"
        manifest_complete = (
            isinstance(still_manifest_entry, dict)
            and str(still_manifest_entry.get("status") or "") == "complete"
        )
        stilled = manifest_complete or _non_empty_file(still_path)
        still_rel = (
            str(still_manifest_entry.get("file"))
            if manifest_complete and still_manifest_entry.get("file")
            else (f"storyboard/{shot_id}.png" if _non_empty_file(still_path) else None)
        )
        if not still_rel and stilled:
            still_rel = f"storyboard/{shot_id}.png"

        shot_dir = movie / "shots" / shot_id
        clip_path = shot_dir / "clip.mp4"
        meta = _read_json(shot_dir / "shot.json")
        clip_present = _non_empty_file(clip_path)
        meta_status = str((meta or {}).get("status") or "")
        rendered = clip_present and meta_status in _RENDERED_META_STATUSES
        qa = _qa_summary((meta or {}).get("qa"))
        qa_passed = rendered and meta_status == "done" and bool(qa) and qa.get("status") == "passed"
        assembled = shot_id in assembled_ids

        if assembled:
            state = "assembled"
        elif qa_passed:
            state = "qa_passed"
        elif rendered:
            state = "rendered"
        elif stilled:
            state = "stilled"
        else:
            state = "planned"

        counts[state] += 1
        entries.append(
            {
                "shot": shot_id,
                "order": shot.get("order"),
                "duration_seconds": shot.get("duration_seconds"),
                "state": state,
                "still": still_rel,
                "clip": f"shots/{shot_id}/clip.mp4" if clip_present else None,
                "worker": (meta or {}).get("worker"),
                "seed": (meta or {}).get("seed", shot.get("seed")),
                "qa": qa,
                "notes": _notes_for(meta, qa),
            }
        )

    return {
        "movie": str((story_manifest.get("movie") or slug)),
        "shots": entries,
        "counts": counts,
        "final": final_section,
    }


def format_status(report: dict[str, Any]) -> str:
    """One line per shot in plan order, plus the final cut line when assembled."""
    lines: list[str] = [f"status: {report.get('movie')} - {len(report.get('shots') or [])} shots"]
    for entry in report.get("shots") or []:
        state = str(entry.get("state") or "planned")
        duration = entry.get("duration_seconds")
        extras: list[str] = []
        if duration is not None:
            extras.append(f"{float(duration):g}s")
        qa = entry.get("qa")
        if isinstance(qa, dict) and qa.get("status"):
            backend = f" via {qa['backend']}" if qa.get("backend") else ""
            extras.append(f"qa={qa['status']}{backend}")
        if entry.get("worker"):
            extras.append(f"worker={entry['worker']}")
        suffix = f"  ({', '.join(extras)})" if extras else ""
        lines.append(f"{entry.get('shot')}  {state:<9}{suffix}")
        for note in entry.get("notes") or []:
            lines.append(f"    note: {note}")
    final = report.get("final")
    if isinstance(final, dict):
        state_text = "present" if final.get("present") else "missing"
        partial = ", partial" if final.get("allow_partial") else ""
        lines.append(f"final: {final.get('file')} ({state_text}{partial})")
    return "\n".join(lines)
