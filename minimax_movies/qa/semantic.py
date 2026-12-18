"""Evidence-based contract QA: blind observation then contract comparison (qa-contract-v1).

The local vision chain sees a contact sheet of frames. Pass 1 asks for a blind observation
without the prompt or expected action. Pass 2 compares that observation against the shot's
machine-readable scene contract and returns one pass/fail/uncertain check per requirement.
Any fail or uncertain check rejects the shot; only strict JSON ``content`` is read.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from minimax_movies import vision as base_vision
from minimax_movies.contracts import contract_requirements, validate_shot_contract
from minimax_movies.errors import QaUnavailable

OBSERVATION_PROMPT_VERSION = "qa-obs-v1"
CONTRACT_PROMPT_VERSION = "qa-contract-v1"


def build_observation_prompt(prompt_version: str = OBSERVATION_PROMPT_VERSION) -> str:
    """Blind observation prompt: deliberately contains no shot prompt, action or contract."""
    return (
        f"Blind clip observation ({prompt_version}).\n"
        "You are shown a contact sheet of frames sampled from a rendered clip. Do not assume "
        "any intended story; report only what is visible.\n"
        "Reply with STRICT JSON only, with no prose and no code fences, using exactly this shape:\n"
        '{"characters":[{"description":"...","count":1}],"objects":["..."],"actions":["..."],'
        '"start_state":"...","end_state":"...","anomalies":["..."]}\n'
        "Each action string must include an approximate timestamp/range. List every visible "
        "character and count duplicates, transformations, disappearing props and visual artifacts."
    )


def parse_observation(content: str) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("observation content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"observation is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("observation JSON must be an object")
    required = ["characters", "objects", "actions", "start_state", "end_state", "anomalies"]
    for key in required:
        if key not in data:
            raise ValueError(f"observation missing key {key!r}")
    characters = data["characters"]
    if not isinstance(characters, list):
        raise ValueError("observation characters must be a list")
    norm_chars: list[dict[str, Any]] = []
    for index, item in enumerate(characters):
        if not isinstance(item, dict):
            raise ValueError(f"observation characters[{index}] must be an object")
        desc = item.get("description")
        count = item.get("count")
        if not isinstance(desc, str) or not desc.strip():
            raise ValueError(f"observation characters[{index}].description must be non-empty")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"observation characters[{index}].count must be an integer >= 0")
        norm_chars.append({"description": desc.strip(), "count": count})
    norm: dict[str, Any] = {"characters": norm_chars}
    for key in ("objects", "actions", "anomalies"):
        value = data[key]
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError(f"observation {key} must be a list of strings")
        norm[key] = [x.strip() for x in value]
    for key in ("start_state", "end_state"):
        value = data[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"observation {key} must be a non-empty string")
        norm[key] = value.strip()
    return norm


def build_contract_prompt(
    shot_id: str,
    contract: dict[str, Any],
    observation: dict[str, Any],
    prompt_version: str = CONTRACT_PROMPT_VERSION,
) -> tuple[str, list[str]]:
    requirements = contract_requirements(contract)
    payload = {
        "shot_id": shot_id,
        "contract": contract,
        "blind_observation": observation,
        "requirements": requirements,
    }
    prompt = (
        f"Semantic shot contract comparison ({prompt_version}) for shot {shot_id}.\n"
        "Compare the blind observation with the contract and evaluate EACH requirement below. "
        "Use only evidence visible in the observation; do not invent events. Each check result is "
        '"pass", "fail" or "uncertain" and evidence must include a timestamp/range when possible.\n\n'
        f"INPUT JSON:\n{json.dumps(payload, indent=2, sort_keys=True)}\n\n"
        "Reply with STRICT JSON only, with no prose and no code fences, exactly this shape:\n"
        '{"shot_id":"' + shot_id + '","checks":[{"requirement":"...","result":"pass|fail|uncertain",'
        '"evidence":"..."}],"reason":"..."}\n'
        "Every requirement listed in INPUT JSON must appear exactly once in checks. "
        "A critical requirement fails if its result is fail or uncertain."
    )
    return prompt, requirements


def parse_contract_result(content: str, shot_id: str, requirements: list[str]) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("contract comparison content is empty")
    try:
        data = json.loads(content.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"contract comparison is not parseable JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("contract comparison JSON must be an object")
    checks_raw = data.get("checks")
    if not isinstance(checks_raw, list):
        raise ValueError("contract comparison checks must be a list")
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
        raise ValueError(f"contract comparison missing checks: {missing}")
    checks = [seen[req] for req in requirements]
    failed = [check for check in checks if check["result"] != "pass"]
    verdict = "pass" if not failed else "fail"
    model_reason = data.get("reason")
    if verdict == "pass":
        reason = (
            model_reason.strip()
            if isinstance(model_reason, str) and model_reason.strip()
            else "all contract requirements passed"
        )
    else:
        details = "; ".join(
            f"{check['requirement']}: {check['result']} ({check['evidence']})" for check in failed
        )
        if isinstance(model_reason, str) and model_reason.strip():
            reason = f"{model_reason.strip()} Failed: {details}"
        else:
            reason = f"Failed: {details}"
    return {"shot_id": shot_id, "verdict": verdict, "reason": reason, "checks": checks}


def _ask_json(
    images: list[Path],
    prompt: str,
    backends: list[dict[str, Any]],
    transport: Callable[[str, dict, float], dict] | None,
    parser: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    post = transport or base_vision._http_post
    attempted: list[str] = []
    errors: list[dict[str, str]] = []
    for backend in backends:
        name = str(backend.get("name") or backend.get("model") or "backend")
        attempted.append(name)
        try:
            url, payload = base_vision._build_request(backend, images, prompt)
            timeout = float(backend.get("timeout_seconds", 180))
            response = post(url, payload, timeout)
            content = base_vision._extract_content(backend, response)
            parsed = parser(content)
            return {
                "parsed": parsed,
                "backend": name,
                "raw": content,
                "errors": errors,
                "attempted_backends": attempted,
            }
        except Exception as exc:  # backend or parse failure -> next backend
            errors.append({"backend": name, "error": str(exc)})
    raise QaUnavailable(
        attempted,
        f"all vision backends failed or returned invalid JSON: {errors}",
        errors=errors,
    )


def judge_shot_contract(
    shot: dict[str, Any],
    contact_sheet: str | Path,
    *,
    backends: list[dict[str, Any]] | None = None,
    transport: Callable[[str, dict, float], dict] | None = None,
) -> dict[str, Any]:
    """Two-pass contract QA: blind observation, then evidence-based contract comparison."""
    shot_id = str(shot.get("id") or "?")
    contract = validate_shot_contract(shot.get("contract"), shot_id)
    if backends is None:
        backends = base_vision.load_vision_backends()
    else:
        backends = base_vision.validate_vision_backends(list(backends))
    sheet = Path(contact_sheet)
    obs_prompt = build_observation_prompt()
    obs_result = _ask_json([sheet], obs_prompt, backends, transport, parse_observation)
    observation = obs_result["parsed"]
    contract_prompt, requirements = build_contract_prompt(shot_id, contract, observation)
    check_result = _ask_json(
        [sheet],
        contract_prompt,
        backends,
        transport,
        lambda content: parse_contract_result(content, shot_id, requirements),
    )
    parsed = check_result["parsed"]
    combined_errors = list(obs_result["errors"]) + list(check_result["errors"])
    combined_attempted: list[str] = []
    for name in list(obs_result["attempted_backends"]) + list(check_result["attempted_backends"]):
        if name not in combined_attempted:
            combined_attempted.append(name)
    return {
        "verdict": parsed["verdict"],
        "reason": parsed["reason"],
        "backend": check_result["backend"],
        "observation_backend": obs_result["backend"],
        "prompt_version": CONTRACT_PROMPT_VERSION,
        "checks": parsed["checks"],
        "observation": observation,
        "errors": combined_errors,
        "attempted_backends": combined_attempted,
    }
