"""Storyboard sequence continuity QA across adjacent stills (sequence-qa-v1, e18s02).

Compares each consecutive storyboard still pair with a strict-JSON vision check list:
- characters present in both shots keep consistent design/proportions/anchors;
- forbidden anatomy is absent for every locked character;
- shot contracts chain end_state -> next start_state without an unexplained reset;
- setting, palette and lighting stay consistent across the cut.

Any fail, uncertain, malformed reply or missing check fails the sequence; the report is written
to ``storyboard/sequence_report.json`` so a failed gate leaves inspectable evidence.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies import vision as base_vision
from minimax_movies.brief import load_brief
from minimax_movies.errors import QaError, QaUnavailable, StoryboardError

SEQUENCE_PROMPT_VERSION = "sequence-qa-v1"
REPORT_RELPATH = Path("storyboard") / "sequence_report.json"

Judge = Callable[[list[Path], str], tuple[str, str] | str]


def _shot_characters(shot: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for name in shot.get("references") or []:
        key = str(name)
        if key and key not in names:
            names.append(key)
    contract = shot.get("contract")
    if isinstance(contract, dict):
        for item in contract.get("characters") or []:
            if isinstance(item, dict):
                key = str(item.get("name") or "")
                if key and key not in names:
                    names.append(key)
    return names


def _character_lock(brief: dict[str, Any], name: str) -> dict[str, Any]:
    for raw in brief.get("characters") or []:
        if isinstance(raw, dict) and str(raw.get("name") or "") == name:
            anchors = [
                str(a).strip()
                for a in (raw.get("appearance_anchors") or [])
                if isinstance(a, str) and a.strip()
            ]
            proportions = str(raw.get("proportions") or raw.get("description") or "").strip()
            forbidden = [
                str(x).strip()
                for x in (raw.get("forbidden_anatomy") or [])
                if isinstance(x, str) and x.strip()
            ]
            return {
                "name": name,
                "appearance_anchors": anchors,
                "proportions": proportions,
                "forbidden_anatomy": forbidden,
            }
    return {
        "name": name,
        "appearance_anchors": [],
        "proportions": "",
        "forbidden_anatomy": [],
    }


def pair_requirements(
    shot_a: dict[str, Any], shot_b: dict[str, Any], brief: dict[str, Any]
) -> list[str]:
    """Deterministic checklist for one adjacent still pair."""
    a_id = str(shot_a.get("id"))
    b_id = str(shot_b.get("id"))
    chars_a = _shot_characters(shot_a)
    chars_b = _shot_characters(shot_b)
    requirements: list[str] = []

    for name in chars_a:
        if name not in chars_b:
            continue
        lock = _character_lock(brief, name)
        anchors = ", ".join(lock["appearance_anchors"]) or "as described in the brief"
        proportions = lock["proportions"] or "as described in the brief"
        requirements.append(
            f"Character {name} appears visually consistent between shots {a_id} and {b_id}: "
            f"same design, proportions ({proportions}) and appearance anchors ({anchors})"
        )

    forbidden_seen: set[str] = set()
    for name in chars_a + chars_b:
        if name in forbidden_seen:
            continue
        forbidden_seen.add(name)
        lock = _character_lock(brief, name)
        for item in lock["forbidden_anatomy"]:
            requirement = (
                f"Forbidden anatomy for {name} is absent in shots {a_id} and {b_id}: {item}"
            )
            if requirement not in requirements:
                requirements.append(requirement)

    contract_a = shot_a.get("contract") if isinstance(shot_a.get("contract"), dict) else {}
    contract_b = shot_b.get("contract") if isinstance(shot_b.get("contract"), dict) else {}
    end_state = contract_a.get("end_state") if isinstance(contract_a.get("end_state"), dict) else {}
    start_state = (
        contract_b.get("start_state") if isinstance(contract_b.get("start_state"), dict) else {}
    )
    overlapping = sorted(set(end_state) & set(start_state))
    for key in overlapping:
        requirements.append(
            f"State continuity for '{key}' from {a_id} end ({end_state[key]}) "
            f"to {b_id} start ({start_state[key]})"
        )
    if (contract_a or contract_b) and not overlapping:
        requirements.append(
            f"No unexplained state reset between shots {a_id} and {b_id}: "
            f"{b_id} starts consistently with {a_id}'s end state"
        )

    requirements.append(
        f"Setting, palette and lighting remain visually consistent between shots {a_id} and {b_id}"
    )
    return requirements


def build_pair_prompt(
    shot_a: dict[str, Any],
    shot_b: dict[str, Any],
    brief: dict[str, Any],
    prompt_version: str = SEQUENCE_PROMPT_VERSION,
) -> tuple[str, list[str]]:
    requirements = pair_requirements(shot_a, shot_b, brief)
    a_id = str(shot_a.get("id"))
    b_id = str(shot_b.get("id"))
    chars = sorted(set(_shot_characters(shot_a)) | set(_shot_characters(shot_b)))
    character_locks = {name: _character_lock(brief, name) for name in chars}
    payload = {
        "from": a_id,
        "to": b_id,
        "shot_a_action": str(shot_a.get("action") or ""),
        "shot_b_action": str(shot_b.get("action") or ""),
        "shot_a_contract": shot_a.get("contract") or {},
        "shot_b_contract": shot_b.get("contract") or {},
        "character_locks": character_locks,
        "requirements": requirements,
    }
    prompt = (
        f"Storyboard sequence continuity comparison ({prompt_version}) from shot {a_id} to {b_id}.\n"
        "Image 1 is the storyboard still for shot A; image 2 is the storyboard still for shot B. "
        "Judge only what is visibly shown in the two stills; do not invent unseen events. "
        "Evaluate EACH requirement below with result pass, fail or uncertain and concrete visible "
        "evidence. A fail or uncertain result rejects the sequence.\n\n"
        f"INPUT JSON:\n{json.dumps(payload, indent=2, sort_keys=True)}\n\n"
        "Reply with STRICT JSON only, with no prose and no code fences, exactly this shape:\n"
        '{"from":"' + a_id + '","to":"' + b_id + '","checks":[{"requirement":"...",'
        '"result":"pass|fail|uncertain","evidence":"..."}],"reason":"..."}\n'
        "Every requirement listed in INPUT JSON must appear exactly once in checks."
    )
    return prompt, requirements


def parse_pair_result(content: str, a_id: str, b_id: str, requirements: list[str]) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("sequence comparison content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"sequence comparison is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("sequence comparison JSON must be an object")
    if data.get("from") not in (None, a_id) or data.get("to") not in (None, b_id):
        raise ValueError(
            f"sequence comparison pair mismatch: expected {a_id}->{b_id}, "
            f"got {data.get('from')}->{data.get('to')}"
        )
    checks_raw = data.get("checks")
    if not isinstance(checks_raw, list):
        raise ValueError("sequence comparison checks must be a list")
    required = set(requirements)
    seen: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(checks_raw):
        if not isinstance(item, dict):
            raise ValueError(f"check[{index}] must be an object")
        requirement = item.get("requirement")
        result = item.get("result")
        evidence = item.get("evidence")
        if not isinstance(requirement, str) or requirement not in required:
            raise ValueError(f"check[{index}] has unknown requirement {requirement!r}")
        if requirement in seen:
            raise ValueError(f"duplicate check for requirement {requirement!r}")
        if result not in ("pass", "fail", "uncertain"):
            raise ValueError(f"check[{index}] result must be pass/fail/uncertain")
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError(f"check[{index}] evidence must be non-empty")
        seen[requirement] = {
            "requirement": requirement,
            "result": result,
            "critical": True,
            "evidence": evidence.strip(),
        }
    missing = [req for req in requirements if req not in seen]
    if missing:
        raise ValueError(f"sequence comparison missing checks: {missing}")
    checks = [seen[req] for req in requirements]
    failed = [check for check in checks if check["result"] != "pass"]
    verdict = "pass" if not failed else "fail"
    model_reason = data.get("reason")
    if verdict == "pass":
        reason = (
            model_reason.strip()
            if isinstance(model_reason, str) and model_reason.strip()
            else "all sequence requirements passed"
        )
    else:
        details = "; ".join(
            f"{check['requirement']}: {check['result']} ({check['evidence']})"
            for check in failed
        )
        if isinstance(model_reason, str) and model_reason.strip():
            reason = f"{model_reason.strip()} Failed: {details}"
        else:
            reason = f"Failed: {details}"
    return {"from": a_id, "to": b_id, "verdict": verdict, "reason": reason, "checks": checks}


def _default_judge(images: list[Path], prompt: str) -> tuple[str, str]:
    return base_vision.ask(images, prompt)


def run_sequence_qa(
    movie_dir: str | Path,
    *,
    judge: Judge | None = None,
    raise_on_fail: bool = True,
) -> dict[str, Any]:
    """Run adjacent-still continuity QA, write storyboard/sequence_report.json and return it."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file():
        raise StoryboardError(f"plan.yaml not found in {movie}; run `minimax_movies plan` first")
    if not brief_path.is_file():
        raise StoryboardError(f"brief.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise StoryboardError(f"plan.yaml in {movie} must be a mapping")
    brief = load_brief(brief_path)
    shots = [shot for shot in (plan.get("shots") or []) if isinstance(shot, dict)]
    shots.sort(key=lambda shot: int(shot.get("order") or 0))

    still_paths: dict[str, Path] = {}
    for shot in shots:
        shot_id = str(shot.get("id"))
        path = movie / "storyboard" / f"{shot_id}.png"
        if not path.is_file() or path.stat().st_size <= 0:
            raise StoryboardError(
                f"shot {shot_id}: storyboard still missing or empty: {path}", shot_id
            )
        still_paths[shot_id] = path

    run_judge = judge or _default_judge
    pairs: list[dict[str, Any]] = []
    failures: list[str] = []
    backends: list[str] = []
    attempted_backends: list[str] = []

    for shot_a, shot_b in zip(shots, shots[1:]):
        a_id = str(shot_a.get("id"))
        b_id = str(shot_b.get("id"))
        prompt, requirements = build_pair_prompt(shot_a, shot_b, brief)
        try:
            reply = run_judge([still_paths[a_id], still_paths[b_id]], prompt)
        except QaUnavailable as exc:
            attempted_backends.extend(exc.backends)
            raise QaError(
                f"storyboard sequence QA unavailable for {a_id}->{b_id}: {exc}",
                shot=b_id,
            ) from exc
        if isinstance(reply, tuple):
            content, backend = str(reply[0]), str(reply[1])
        else:
            content, backend = str(reply), "injected"
        if backend and backend not in backends:
            backends.append(backend)
        if backend and backend not in attempted_backends:
            attempted_backends.append(backend)
        try:
            parsed = parse_pair_result(content, a_id, b_id, requirements)
        except ValueError as exc:
            reason = f"invalid sequence judge response for {a_id}->{b_id}: {exc}"
            pair = {
                "from": a_id,
                "to": b_id,
                "verdict": "fail",
                "reason": reason,
                "backend": backend,
                "checks": [],
                "requirements": requirements,
            }
            pairs.append(pair)
            failures.append(reason)
            continue
        pair = {
            "from": a_id,
            "to": b_id,
            "verdict": parsed["verdict"],
            "reason": parsed["reason"],
            "backend": backend,
            "checks": parsed["checks"],
        }
        pairs.append(pair)
        if parsed["verdict"] != "pass":
            failed_checks = [
                f"{check['requirement']}: {check['result']}"
                for check in parsed["checks"]
                if check["result"] != "pass"
            ]
            failures.append(f"{a_id}->{b_id}: {parsed['reason']} ({'; '.join(failed_checks)})")

    report = {
        "schema_version": 1,
        "movie": str((brief.get("movie") or {}).get("slug") or movie.name),
        "prompt_version": SEQUENCE_PROMPT_VERSION,
        "status": "passed" if not failures else "failed",
        "pairs": pairs,
        "failures": failures,
        "backends": backends,
        "attempted_backends": attempted_backends,
    }
    out = movie / REPORT_RELPATH
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(out)
    report["file"] = REPORT_RELPATH.as_posix()
    if raise_on_fail and report["status"] != "passed":
        raise QaError("storyboard sequence QA failed: " + "; ".join(failures))
    return report
