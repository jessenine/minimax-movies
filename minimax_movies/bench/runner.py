"""Miniature benchmark suite runner: brief planning gates + artifact scoring.

A suite (suite.yaml + briefs/) is compiled through the real brief gate and plan compiler twice
per brief to prove determinism. When a movie workspace with rendered shots exists under the
movies root (``movies/<slug>/shots/<id>/``), each rendered shot is probed against its plan
(duration/resolution/fps via the standard clip gate), checked for streams, counted for takes
and QA retries from shot.json, and graded by the VLM rubric on its contact sheet.

Nothing here renders new media: it measures the pipeline's output and reports honestly which
shots are still planned (not rendered). Reports are written as JSON and Markdown.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.bench.rubric import RUBRIC_VERSION, judge_rubric
from minimax_movies.brief import load_brief
from minimax_movies.errors import BenchError, ClipProbeError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import PlanError, compile_plan, plan_yaml
from minimax_movies.shoot.clip_probe import probe_clip

SCHEMA_VERSION = 1


def load_suite(path: str | Path) -> dict[str, Any]:
    """Load and validate a suite definition from a directory or suite.yaml path."""
    target = Path(path)
    suite_file = target / "suite.yaml" if target.is_dir() else target
    if not suite_file.is_file():
        raise BenchError(f"benchmark suite not found: {suite_file}")
    try:
        raw = yaml.safe_load(suite_file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise BenchError(f"cannot read benchmark suite {suite_file}: {exc}") from exc
    if not isinstance(raw, dict):
        raise BenchError(f"benchmark suite must be a mapping: {suite_file}")
    suite_id = str(raw.get("id") or "").strip()
    if not suite_id:
        raise BenchError("benchmark suite needs an id")
    briefs_raw = raw.get("briefs")
    if not isinstance(briefs_raw, list) or not briefs_raw:
        raise BenchError("benchmark suite needs a non-empty briefs list")
    base_dir = suite_file.parent
    briefs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, entry in enumerate(briefs_raw):
        if not isinstance(entry, dict):
            raise BenchError(f"suite briefs[{index}] must be a mapping")
        entry_id = str(entry.get("id") or "").strip()
        rel = str(entry.get("file") or "").strip()
        if not entry_id or not rel:
            raise BenchError(f"suite briefs[{index}] needs id and file")
        if entry_id in seen:
            raise BenchError(f"duplicate brief id in suite: {entry_id}")
        seen.add(entry_id)
        brief_file = (base_dir / rel).resolve()
        if not brief_file.is_file():
            raise BenchError(f"suite brief {entry_id}: file not found: {brief_file}")
        workspace = str(entry.get("workspace") or entry_id)
        briefs.append({"id": entry_id, "file": str(brief_file), "workspace": workspace})
    return {
        "id": suite_id,
        "title": str(raw.get("title") or suite_id),
        "rubric_version": str(raw.get("rubric_version") or RUBRIC_VERSION),
        "briefs": briefs,
        "base_dir": str(base_dir),
    }


def _default_judge(shot: dict, contact_sheet: Path) -> dict[str, Any]:
    return judge_rubric(shot, contact_sheet)


def _default_probe(shot: dict, clip_path: str | Path) -> dict[str, Any]:
    return probe_clip(clip_path, shot)


def _shot_artifact(
    shot_plan: dict,
    movie_dir: Path,
    *,
    judge: Callable[[dict, Path], dict] | None,
    probe_fn: Callable[[dict, Path], dict],
    rubric: bool,
) -> dict[str, Any]:
    shot_id = str(shot_plan.get("id") or "?")
    shot_dir = movie_dir / "shots" / shot_id
    meta_path = shot_dir / "shot.json"
    clip_path = shot_dir / "clip.mp4"
    contact_path = shot_dir / "qa-contact-sheet.png"
    meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            loaded = yaml.safe_load(meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                meta = loaded
        except Exception:
            meta = {}
    rendered = meta_path.is_file() and clip_path.is_file()
    record: dict[str, Any] = {
        "id": shot_id,
        "planned_duration_seconds": float(shot_plan.get("duration_seconds") or 0),
        "rendered": rendered,
        "state": str(meta.get("status") or ("rendered" if rendered else "planned")),
        "takes": 0,
        "retries": 0,
        "qa_verdict": None,
        "qa_reason": None,
        "probe_ok": False,
        "probe_error": None,
        "probe": None,
        "streams_ok": False,
        "artifact_gate": False,
        "rubric": None,
        "rubric_error": None,
    }
    if not rendered:
        return record

    qa = meta.get("qa") if isinstance(meta.get("qa"), dict) else {}
    attempts = qa.get("attempts") if isinstance(qa.get("attempts"), list) else []
    if attempts:
        takes = len(attempts)
        last = attempts[-1] if isinstance(attempts[-1], dict) else {}
        verdict = last.get("verdict")
        reason = last.get("reason")
    else:
        raw_attempts = meta.get("attempts")
        takes = int(raw_attempts) if isinstance(raw_attempts, (int, float)) and raw_attempts else 1
        verdict = qa.get("verdict")
        reason = qa.get("reason")
    record["takes"] = max(int(takes), 1)
    record["retries"] = max(record["takes"] - 1, 0)
    record["qa_verdict"] = verdict
    record["qa_reason"] = reason

    try:
        probe = probe_fn(shot_plan, clip_path)
        record["probe"] = probe
        record["probe_ok"] = True
        record["streams_ok"] = bool(probe.get("has_audio"))
    except ClipProbeError as exc:
        record["probe_error"] = str(exc)
    except Exception as exc:  # unexpected probe failure is a failed gate, never hidden
        record["probe_error"] = f"probe failed: {exc}"
    record["artifact_gate"] = record["probe_ok"] and record["streams_ok"]

    if rubric and judge is not None and contact_path.is_file():
        try:
            result = judge(shot_plan, contact_path)
            max_total = int(result.get("max_total") or 20)
            total = int(result.get("total") or 0)
            normalized = round(total / max_total * 100.0, 1) if max_total else 0.0
            record["rubric"] = {
                "scores": result.get("scores"),
                "total": total,
                "max_total": max_total,
                "normalized": normalized,
                "reason": result.get("reason"),
                "backend": result.get("backend"),
                "prompt_version": result.get("prompt_version"),
            }
        except Exception as exc:
            record["rubric_error"] = str(exc)
    return record


def _evaluate_brief(
    entry: dict[str, Any],
    movies_root: Path,
    *,
    bank,
    judge: Callable[[dict, Path], dict] | None,
    probe_fn: Callable[[dict, Path], dict],
    rubric: bool,
) -> dict[str, Any]:
    brief_file = Path(entry["file"])
    brief: dict[str, Any] | None = None
    plan_ok = False
    plan_error: str | None = None
    deterministic = False
    plan: dict[str, Any] = {}
    try:
        brief = load_brief(brief_file)
        plan = compile_plan(brief, bank)
        second = compile_plan(brief, bank)
        deterministic = plan_yaml(plan) == plan_yaml(second)
        plan_ok = True
    except PlanError as exc:
        plan_error = str(exc)
    except Exception as exc:
        plan_error = f"plan failed: {exc}"
    if brief is not None and plan_error is not None:
        try:
            from minimax_movies.brief import check_brief

            gaps = check_brief(brief, bank)
            if gaps and plan_error.startswith("brief has gaps") is False:
                plan_error = "brief has gaps: " + "; ".join(gaps)
        except Exception:
            pass

    title = str(((brief or {}).get("movie") or {}).get("title") or entry["id"])
    movie_dir = movies_root / entry["workspace"]
    workspace = str(movie_dir) if movie_dir.is_dir() else None
    shots_plan = plan.get("shots") or [] if plan_ok else []
    shots: list[dict[str, Any]] = []
    if plan_ok:
        for shot_plan in shots_plan:
            shots.append(
                _shot_artifact(
                    shot_plan,
                    movie_dir,
                    judge=judge,
                    probe_fn=probe_fn,
                    rubric=rubric,
                )
            )
    rendered_shots = [s for s in shots if s["rendered"]]
    qa_passed = sum(1 for s in rendered_shots if s["qa_verdict"] == "pass")
    gates_passed = sum(1 for s in rendered_shots if s["artifact_gate"])
    retries = sum(int(s["retries"]) for s in rendered_shots)
    scored = [s for s in shots if s["rubric"] is not None]
    rubric_mean = (
        round(sum(float(s["rubric"]["total"]) for s in scored) / len(scored), 2)
        if scored
        else None
    )
    rubric_norm = (
        round(sum(float(s["rubric"]["normalized"]) for s in scored) / len(scored), 1)
        if scored
        else None
    )
    resolution = ""
    if plan_ok and shots_plan:
        first = shots_plan[0]
        resolution = f"{first.get('width')}x{first.get('height')}"
    return {
        "id": entry["id"],
        "title": title,
        "brief_file": str(brief_file),
        "workspace": workspace,
        "plan_ok": plan_ok,
        "plan_error": plan_error,
        "deterministic": deterministic,
        "shots_planned": len(shots_plan),
        "total_duration_seconds": float(plan.get("total_duration_seconds") or 0) if plan_ok else 0.0,
        "resolution": resolution,
        "fps": int((shots_plan[0].get("fps") or 0)) if shots_plan else 0,
        "shots": shots,
        "rendered_shots": len(rendered_shots),
        "qa_passed": qa_passed,
        "qa_pass_rate": round(qa_passed / len(rendered_shots), 3) if rendered_shots else None,
        "retries": retries,
        "gates_passed": gates_passed,
        "gates_total": len(rendered_shots),
        "rubric_scored": len(scored),
        "rubric_mean_total": rubric_mean,
        "rubric_normalized": rubric_norm,
    }


def evaluate_suite(
    suite: dict[str, Any],
    *,
    movies_root: str | Path = "movies",
    judge: Callable[[dict, Path], dict] | None = None,
    probe_fn: Callable[[dict, Path], dict] | None = None,
    rubric: bool = True,
) -> dict[str, Any]:
    """Compile every brief and score any rendered artifacts found under ``movies_root``."""
    bank = load_question_bank()
    root = Path(movies_root)
    active_judge = judge
    if rubric and active_judge is None:
        active_judge = _default_judge
    active_probe = probe_fn or _default_probe

    briefs: list[dict[str, Any]] = []
    for entry in suite["briefs"]:
        try:
            briefs.append(
                _evaluate_brief(
                    entry,
                    root,
                    bank=bank,
                    judge=active_judge,
                    probe_fn=active_probe,
                    rubric=rubric,
                )
            )
        except Exception as exc:
            briefs.append(
                {
                    "id": entry["id"],
                    "title": entry["id"],
                    "brief_file": entry["file"],
                    "workspace": None,
                    "plan_ok": False,
                    "plan_error": f"evaluation failed: {exc}",
                    "deterministic": False,
                    "shots_planned": 0,
                    "total_duration_seconds": 0.0,
                    "resolution": "",
                    "fps": 0,
                    "shots": [],
                    "rendered_shots": 0,
                    "qa_passed": 0,
                    "qa_pass_rate": None,
                    "retries": 0,
                    "gates_passed": 0,
                    "gates_total": 0,
                    "rubric_scored": 0,
                    "rubric_mean_total": None,
                    "rubric_normalized": None,
                }
            )

    shots_planned = sum(int(b["shots_planned"]) for b in briefs)
    shots_rendered = sum(int(b["rendered_shots"]) for b in briefs)
    qa_passed = sum(int(b["qa_passed"]) for b in briefs)
    gates_passed = sum(int(b["gates_passed"]) for b in briefs)
    gates_total = sum(int(b["gates_total"]) for b in briefs)
    retries_total = sum(int(b["retries"]) for b in briefs)
    scored = [b for b in briefs if b["rubric_scored"] > 0]
    scored_shots = sum(int(b["rubric_scored"]) for b in scored)
    rubric_mean_total = (
        round(
            sum(float(b["rubric_mean_total"]) * int(b["rubric_scored"]) for b in scored)
            / scored_shots,
            2,
        )
        if scored_shots
        else None
    )
    rubric_norm = (
        round(
            sum(float(b["rubric_normalized"]) * int(b["rubric_scored"]) for b in scored)
            / scored_shots,
            1,
        )
        if scored_shots
        else None
    )
    backends: dict[str, int] = {}
    for brief in briefs:
        for shot in brief["shots"]:
            if shot.get("rubric") and shot["rubric"].get("backend"):
                name = str(shot["rubric"]["backend"])
                backends[name] = backends.get(name, 0) + 1

    aggregate = {
        "briefs_total": len(briefs),
        "briefs_plan_ok": sum(1 for b in briefs if b["plan_ok"]),
        "briefs_deterministic": sum(1 for b in briefs if b["deterministic"]),
        "shots_planned": shots_planned,
        "shots_rendered": shots_rendered,
        "shots_qa_passed": qa_passed,
        "qa_pass_rate": round(qa_passed / shots_rendered, 3) if shots_rendered else None,
        "retries_total": retries_total,
        "gates_passed": gates_passed,
        "gates_total": gates_total,
        "gate_pass_rate": round(gates_passed / gates_total, 3) if gates_total else None,
        "rubric_scored": scored_shots,
        "rubric_mean_total": rubric_mean_total,
        "rubric_normalized": rubric_norm,
        "backends": backends,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "suite_id": suite["id"],
        "title": suite.get("title") or suite["id"],
        "rubric_version": suite.get("rubric_version") or RUBRIC_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "briefs": briefs,
        "aggregate": aggregate,
    }


def _fmt(value: Any, fallback: str = "-") -> str:
    if value is None:
        return fallback
    return str(value)


def format_summary(report: dict[str, Any]) -> str:
    agg = report["aggregate"]
    lines = [
        f"suite {report['suite_id']} — {report['title']}",
        f"  briefs {agg['briefs_plan_ok']}/{agg['briefs_total']} plan ok",
        f"  shots {agg['shots_rendered']}/{agg['shots_planned']} rendered",
        f"  qa pass {agg['shots_qa_passed']}/{agg['shots_rendered']}",
        f"  retries {agg['retries_total']}",
        f"  gates {agg['gates_passed']}/{agg['gates_total']}",
    ]
    if agg["rubric_scored"]:
        lines.append(
            f"  rubric {agg['rubric_normalized']} (mean {agg['rubric_mean_total']}/20 "
            f"across {agg['rubric_scored']} scored shot(s))"
        )
    else:
        lines.append("  rubric not scored (no rendered contact sheets)")
    return "\n".join(lines)


def write_report(report: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    """Write report.json and report.md into out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "report.json"
    md_path = out / "report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    agg = report["aggregate"]
    lines = [
        f"# Benchmark report: {report['suite_id']}",
        "",
        f"- Title: {report['title']}",
        f"- Generated at: {report['generated_at']}",
        f"- Rubric version: {report['rubric_version']}",
        "",
        "## Summary",
        "",
        f"- Briefs planned: {agg['briefs_plan_ok']}/{agg['briefs_total']} "
        f"(deterministic: {agg['briefs_deterministic']}/{agg['briefs_total']})",
        f"- Shots rendered: {agg['shots_rendered']}/{agg['shots_planned']}",
        f"- QA pass rate: {_fmt(agg['qa_pass_rate'])} ({agg['shots_qa_passed']}/{agg['shots_rendered']})",
        f"- Retries: {agg['retries_total']}",
        f"- Artifact gates (probe + streams): {agg['gates_passed']}/{agg['gates_total']}"
        f" ({_fmt(agg['gate_pass_rate'])})",
        f"- Rubric: {_fmt(agg['rubric_normalized'])}% mean {_fmt(agg['rubric_mean_total'])}/20 "
        f"across {agg['rubric_scored']} scored shot(s)",
        f"- Rubric backends: {json.dumps(agg['backends'], sort_keys=True)}",
        "",
        "## Briefs",
        "",
        "| Brief | Plan | Shots | Rendered | QA pass | Retries | Gates | Rubric (/20) | Rubric % |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for brief in report["briefs"]:
        lines.append(
            f"| {brief['id']} | {'ok' if brief['plan_ok'] else 'FAIL'} | "
            f"{brief['shots_planned']} | {brief['rendered_shots']} | "
            f"{_fmt(brief['qa_pass_rate'])} | {brief['retries']} | "
            f"{brief['gates_passed']}/{brief['gates_total']} | "
            f"{_fmt(brief['rubric_mean_total'])} | {_fmt(brief['rubric_normalized'])} |"
        )
    lines.append("")
    lines.append("## Shot details")
    for brief in report["briefs"]:
        lines.append("")
        lines.append(f"### {brief['id']} — {brief['title']}")
        lines.append("")
        if brief["plan_error"]:
            lines.append(f"- Plan error: {brief['plan_error']}")
        if not brief["shots"]:
            lines.append("- No shots evaluated")
            continue
        lines.append(
            "| Shot | State | Takes | Retries | QA | Probe | Streams | Gate | Rubric | Backend |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for shot in brief["shots"]:
            rubric_text = (
                f"{shot['rubric']['total']}/{shot['rubric']['max_total']}"
                if shot["rubric"]
                else ("err" if shot["rubric_error"] else "-")
            )
            lines.append(
                f"| {shot['id']} | {shot['state']} | {shot['takes']} | {shot['retries']} | "
                f"{_fmt(shot['qa_verdict'])} | {'ok' if shot['probe_ok'] else 'FAIL'} | "
                f"{'ok' if shot['streams_ok'] else 'FAIL'} | "
                f"{'ok' if shot['artifact_gate'] else 'FAIL'} | {rubric_text} | "
                f"{_fmt(shot['rubric']['backend'] if shot['rubric'] else None)} |"
            )
        if brief["workspace"] is None:
            lines.append("")
            lines.append("- Workspace: not rendered yet (no movie workspace with this slug)")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": str(json_path), "md": str(md_path)}
