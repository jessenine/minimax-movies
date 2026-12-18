"""Per-shot scene contracts: machine-readable acceptance criteria for semantic QA.

A contract describes what must be visible in a rendered shot:
characters (name/count/appearance), start_state, required_events, end_state, forbidden.
The plan compiler attaches a validated contract to its shot; contract QA turns it into
explicit critical requirements and fails closed unless every requirement passes.
"""

from __future__ import annotations

import copy
from typing import Any

from minimax_movies.errors import ContractError

CONTRACT_KEYS = {"characters", "start_state", "required_events", "end_state", "forbidden"}
CHARACTER_KEYS = {"name", "count", "appearance"}
STATE_VALUE_TYPES = (str, int, float, bool)


def _require_string(value: Any, where: str, shot_id: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"shot {shot_id}: contract {where} must be a non-empty string", shot_id)
    return value.strip()


def _require_string_list(value: Any, where: str, shot_id: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ContractError(f"shot {shot_id}: contract {where} must be a list", shot_id)
    return [_require_string(item, f"{where}[{i}]", shot_id) for i, item in enumerate(value)]


def _require_state(value: Any, where: str, shot_id: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ContractError(f"shot {shot_id}: contract {where} must be a mapping", shot_id)
    normalized: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key.strip():
            raise ContractError(f"shot {shot_id}: contract {where} keys must be strings", shot_id)
        if not isinstance(item, STATE_VALUE_TYPES):
            raise ContractError(
                f"shot {shot_id}: contract {where}.{key} must be a scalar value", shot_id
            )
        normalized[key.strip()] = item
    return normalized


def validate_shot_contract(contract: Any, shot_id: str) -> dict[str, Any]:
    """Validate and normalize a shot contract; raise ContractError on malformed input."""
    if not isinstance(contract, dict):
        raise ContractError(f"shot {shot_id}: contract must be a mapping", shot_id)
    unknown = sorted(set(contract) - CONTRACT_KEYS)
    if unknown:
        raise ContractError(
            f"shot {shot_id}: contract has unknown key(s): {', '.join(str(k) for k in unknown)}",
            shot_id,
        )
    characters_raw = contract.get("characters") or []
    if not isinstance(characters_raw, list):
        raise ContractError(f"shot {shot_id}: contract characters must be a list", shot_id)
    characters: list[dict[str, Any]] = []
    for index, item in enumerate(characters_raw):
        if not isinstance(item, dict):
            raise ContractError(
                f"shot {shot_id}: contract characters[{index}] must be a mapping", shot_id
            )
        bad = sorted(set(item) - CHARACTER_KEYS)
        if bad:
            raise ContractError(
                f"shot {shot_id}: contract characters[{index}] has unknown key(s): "
                f"{', '.join(str(k) for k in bad)}",
                shot_id,
            )
        name = _require_string(item.get("name"), f"characters[{index}].name", shot_id)
        count = item.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ContractError(
                f"shot {shot_id}: contract characters[{index}].count must be an integer >= 0",
                shot_id,
            )
        entry: dict[str, Any] = {"name": name, "count": count}
        if item.get("appearance") is not None:
            entry["appearance"] = _require_string(
                item.get("appearance"), f"characters[{index}].appearance", shot_id
            )
        characters.append(entry)

    normalized: dict[str, Any] = {
        "characters": characters,
        "start_state": _require_state(contract.get("start_state"), "start_state", shot_id),
        "required_events": _require_string_list(
            contract.get("required_events"), "required_events", shot_id
        ),
        "end_state": _require_state(contract.get("end_state"), "end_state", shot_id),
        "forbidden": _require_string_list(contract.get("forbidden"), "forbidden", shot_id),
    }
    if not contract_requirements(normalized):
        raise ContractError(
            f"shot {shot_id}: contract must define at least one character, state, event or forbidden item",
            shot_id,
        )
    return copy.deepcopy(normalized)


def contract_requirements(contract: dict[str, Any], shot_id: str | None = None) -> list[str]:
    """Turn a validated contract into deterministic, auditable requirement strings."""
    if shot_id is not None:
        contract = validate_shot_contract(contract, shot_id)
    requirements: list[str] = []
    for character in contract.get("characters") or []:
        text = f"Exactly {character['count']} {character['name']} visible"
        if character.get("appearance"):
            text += f" ({character['appearance']})"
        requirements.append(text)
    for key in sorted((contract.get("start_state") or {})):
        requirements.append(f"Start state: {key} = {contract['start_state'][key]}")
    for event in contract.get("required_events") or []:
        requirements.append(f"Required event: {event}")
    for key in sorted((contract.get("end_state") or {})):
        requirements.append(f"End state: {key} = {contract['end_state'][key]}")
    for item in contract.get("forbidden") or []:
        requirements.append(f"Forbidden: {item} must not appear")
    return requirements
