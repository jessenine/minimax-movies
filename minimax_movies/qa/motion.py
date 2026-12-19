"""Physical motion-constraint QA (motion-qa-v1) against a shot motion contract."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from minimax_movies.errors import ContractError, QaError, QaUnavailable
from minimax_movies.motion import motion_contract_clause, validate_motion_contract
from minimax_movies.qa.frames import sample_labeled_frames
from minimax_movies.qa.util import ask_json

MOTION_QA_VERSION = "motion-qa-v1"
MOTION_FRAME_TIMES = (0.2, 2.0, 4.0, 5.5, 6.5, 7.8)


def motion_requirements(contract: dict[str, Any]) -> list[str]:
    normalized = validate_motion_contract(contract, "motion")
    requirements: list[str] = []
    character_type = normalized.get("character_type")
    if character_type:
        requirements.append(
            f"The character is physically a {character_type}; it must not become a smoother "
            "or more articulated puppet/human anatomy"
        )
    constraints = normalized.get("motion_constraints") or {}
    labels = {
        "mouth_articulation": "mouth articulation",
        "independent_eye_movement": "independent eye movement",
        "facial_expression_changes": "facial expression changes",
        "blinking": "blinking",
    }
    for key in sorted(constraints):
        value = constraints[key]
        if key in labels:
            if value is False:
                requirements.append(f"{labels[key]} must be absent throughout the clip")
            else:
                requirements.append(f"{labels[key]} is permitted by the contract")
        else:
            readable = key.replace("_", " ")
            if value is True:
                requirements.append(f"{readable} is permitted (not a failure)")
            else:
                requirements.append(f"{readable} must be absent throughout the clip")
    ending = normalized.get("ending") or {}
    if "motion_stop_seconds" in ending:
        stop = float(ending["motion_stop_seconds"])
        hold = ending.get("hold_seconds")
        if hold is not None:
            requirements.append(
                f"The puppet is motionless from {stop:g}s through the end "
                f"(at least {float(hold):g}s hold)"
            )
        else:
            requirements.append(f"The puppet is motionless from {stop:g}s through the end")
    for region in normalized.get("regions") or []:
        name = region["name"]
        deformation = region.get("deformation") or "allowed"
        preserve_text = region.get("preserve_text")
        preserve_geometry = region.get("preserve_geometry")
        clauses = [f"Region {name} must respect deformation={deformation}"]
        if preserve_text:
            clauses.append("preserve its text exactly")
        if preserve_geometry:
            clauses.append("preserve its geometry")
        requirements.append("; ".join(clauses))
    return requirements


def build_motion_qa_prompt(
    shot: dict[str, Any],
    contract: dict[str, Any],
    *,
    output_times: tuple[float, ...] = MOTION_FRAME_TIMES,
    prompt_version: str = MOTION_QA_VERSION,
) -> tuple[str, list[str]]:
    shot_id = str(shot.get("id") or "?")
    requirements = motion_requirements(contract)
    times = ", ".join(f"{t:.1f}s" for t in output_times)
    prompt = (
        f"Physical motion-constraint QA ({prompt_version}) for shot {shot_id}.\n"
        f"The attached contact sheet contains frames sampled at {times} in order.\n"
        f"Contract summary: {motion_contract_clause(validate_motion_contract(contract, shot_id))}\n"
        "Evaluate observable physical puppet motion only against these requirements. "
        "Do not penalize permitted motions. Reject if facial articulation, blinking, "
        "independent eye motion, expression changes, or unpermitted deformation are visible.\n"
        "Reply with STRICT JSON only, no prose and no code fences:\n"
        '{"verdict":"pass|fail|uncertain","checks":[{"requirement":"exact requirement text",'
        '"result":"pass|fail|uncertain","timestamp":"4.0-7.8s","evidence":"what is visible"}],'
        '"reason":"..."}\n'
        "Requirement texts to copy exactly:\n"
        + "\n".join(f"- {req}" for req in requirements)
    )
    return prompt, requirements


def parse_motion_result(
    content: str, shot_id: str, requirements: list[str]
) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("motion QA content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"motion QA is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("motion QA JSON must be an object")
    verdict = data.get("verdict")
    if verdict not in ("pass", "fail", "uncertain"):
        raise ValueError("motion QA verdict must be pass, fail or uncertain")
    checks_raw = data.get("checks")
    if not isinstance(checks_raw, list):
        raise ValueError("motion QA checks must be a list")
    by_req: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(checks_raw):
        if not isinstance(item, dict):
            raise ValueError(f"motion QA checks[{index}] must be an object")
        req = str(item.get("requirement") or "").strip()
        result = item.get("result")
        if result not in ("pass", "fail", "uncertain"):
            raise ValueError(f"motion QA checks[{index}] result must be pass, fail or uncertain")
        timestamp = str(item.get("timestamp") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        if not timestamp or not evidence:
            raise ValueError(f"motion QA checks[{index}] needs timestamp and evidence")
        if req not in requirements:
            raise ValueError(f"motion QA checks[{index}] has unknown requirement: {req!r}")
        if req in by_req:
            raise ValueError(f"motion QA checks has duplicate requirement: {req!r}")
        by_req[req] = {"requirement": req, "result": result, "timestamp": timestamp, "evidence": evidence}
    missing = [req for req in requirements if req not in by_req]
    if missing:
        raise ValueError(f"motion QA checks missing requirements: {missing}")
    checks = [by_req[req] for req in requirements]
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("motion QA reason must be non-empty")
    effective_verdict = verdict
    if any(check["result"] != "pass" for check in checks):
        effective_verdict = "fail" if verdict == "pass" else verdict
    return {
        "shot_id": shot_id,
        "verdict": effective_verdict,
        "checks": checks,
        "reason": reason.strip(),
    }


def run_motion_qa(
    movie_dir: str | Path,
    shot: dict[str, Any],
    clip_path: str | Path,
    *,
    backends: list[dict[str, Any]] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
    ffmpeg_bin: str = "ffmpeg",
    output_times: tuple[float, ...] = MOTION_FRAME_TIMES,
    extract_fn: Callable[..., Path] | None = None,
    write_report: bool = True,
) -> dict[str, Any]:
    movie = Path(movie_dir)
    shot_id = str(shot.get("id") or "?")
    contract = shot.get("motion_contract")
    if not isinstance(contract, dict):
        raise QaError(f"shot {shot_id} has no motion_contract to verify")
    try:
        validate_motion_contract(contract, shot_id)
    except ContractError as exc:
        raise QaError(str(exc)) from exc
    shot_dir = movie / "shots" / shot_id
    work_dir = shot_dir / "qa-motion"
    _entries, sheet = sample_labeled_frames(
        clip_path,
        list(output_times),
        work_dir,
        prefix="motion",
        ffmpeg_bin=ffmpeg_bin,
        extract_fn=extract_fn,
    )
    prompt, requirements = build_motion_qa_prompt(shot, contract, output_times=output_times)
    try:
        result = ask_json(
            [sheet],
            prompt,
            parser=lambda content: parse_motion_result(content, shot_id, requirements),
            backends=backends,
            transport=transport,
        )
    except QaUnavailable as exc:
        report = {
            "schema_version": 1,
            "shot": shot_id,
            "provider": "motion-qa-v1",
            "status": "qa_unavailable",
            "prompt_version": MOTION_QA_VERSION,
            "reason": str(exc),
            "errors": list(getattr(exc, "errors", [])),
            "attempted_backends": list(getattr(exc, "backends", [])),
            "contact_sheet": str(sheet.relative_to(movie)).replace("\\", "/"),
        }
        if write_report:
            report_path = shot_dir / "motion_qa.json"
            report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise
    parsed = result["parsed"]
    status = "passed" if parsed["verdict"] == "pass" else "failed"
    report = {
        "schema_version": 1,
        "shot": shot_id,
        "provider": "motion-qa-v1",
        "prompt_version": MOTION_QA_VERSION,
        "backend": result["backend"],
        "status": status,
        "verdict": parsed["verdict"],
        "checks": parsed["checks"],
        "reason": parsed["reason"],
        "contract": contract,
        "attempted_backends": result["attempted_backends"],
        "errors": result["errors"],
        "contact_sheet": str(sheet.relative_to(movie)).replace("\\", "/"),
    }
    if write_report:
        report_path = shot_dir / "motion_qa.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if status != "passed":
        raise QaError(f"motion QA failed for shot {shot_id}: {parsed['reason']}")
    return report
