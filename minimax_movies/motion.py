"""Physical character and region motion contracts (e21).

A motion contract describes how a puppet/character is physically constructed and what is
allowed to move in a shot. The plan compiler attaches it to a shot and adds it to generation
prompts; motion QA uses it to reject takes that violate the physical constraints.
"""

from __future__ import annotations

import copy
from typing import Any

from minimax_movies.errors import ContractError

MOTION_CONTRACT_KEYS = {"character_type", "motion_constraints", "ending", "regions"}
MOTION_CONSTRAINT_KEYS = {
    "mouth_articulation",
    "independent_eye_movement",
    "facial_expression_changes",
    "blinking",
    "whole_body_pivot",
    "head_rotation",
    "soft_fabric_deformation",
}
ENDING_KEYS = {"motion_stop_seconds", "hold_seconds"}
REGION_KEYS = {"name", "allowed_motion", "deformation", "preserve_text", "preserve_geometry"}
DEFORMATION_VALUES = {"forbidden", "minimal", "allowed"}


def _nonempty_string(value: Any, where: str, shot_id: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(
            f"shot {shot_id}: motion_contract {where} must be a non-empty string", shot_id
        )
    return value.strip()


def _number(value: Any, where: str, shot_id: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(
            f"shot {shot_id}: motion_contract {where} must be a number", shot_id
        )
    value = float(value)
    if value < 0 or (not allow_zero and value <= 0):
        bound = ">= 0" if allow_zero else "> 0"
        raise ContractError(
            f"shot {shot_id}: motion_contract {where} must be {bound}", shot_id
        )
    return value


def validate_motion_contract(contract: Any, shot_id: str) -> dict[str, Any]:
    """Validate and normalize a motion contract; raise ContractError on malformed input."""
    if not isinstance(contract, dict):
        raise ContractError(f"shot {shot_id}: motion_contract must be a mapping", shot_id)
    unknown = sorted(set(contract) - MOTION_CONTRACT_KEYS)
    if unknown:
        raise ContractError(
            f"shot {shot_id}: motion_contract has unknown key(s): "
            f"{', '.join(str(k) for k in unknown)}",
            shot_id,
        )
    normalized: dict[str, Any] = {}
    if "character_type" in contract:
        normalized["character_type"] = _nonempty_string(
            contract.get("character_type"), "character_type", shot_id
        )
    if "motion_constraints" in contract:
        raw = contract.get("motion_constraints")
        if not isinstance(raw, dict):
            raise ContractError(
                f"shot {shot_id}: motion_contract motion_constraints must be a mapping", shot_id
            )
        bad = sorted(set(raw) - MOTION_CONSTRAINT_KEYS)
        if bad:
            raise ContractError(
                f"shot {shot_id}: motion_contract motion_constraints has unknown key(s): "
                f"{', '.join(str(k) for k in bad)}",
                shot_id,
            )
        constraints: dict[str, bool] = {}
        for key, value in raw.items():
            if not isinstance(value, bool):
                raise ContractError(
                    f"shot {shot_id}: motion_contract motion_constraints.{key} must be true or false",
                    shot_id,
                )
            constraints[key] = value
        normalized["motion_constraints"] = constraints
    if "ending" in contract:
        raw = contract.get("ending")
        if not isinstance(raw, dict):
            raise ContractError(
                f"shot {shot_id}: motion_contract ending must be a mapping", shot_id
            )
        bad = sorted(set(raw) - ENDING_KEYS)
        if bad:
            raise ContractError(
                f"shot {shot_id}: motion_contract ending has unknown key(s): "
                f"{', '.join(str(k) for k in bad)}",
                shot_id,
            )
        ending: dict[str, float] = {}
        if "motion_stop_seconds" in raw:
            ending["motion_stop_seconds"] = _number(
                raw.get("motion_stop_seconds"), "ending.motion_stop_seconds", shot_id
            )
        if "hold_seconds" in raw:
            ending["hold_seconds"] = _number(
                raw.get("hold_seconds"), "ending.hold_seconds", shot_id, allow_zero=True
            )
        normalized["ending"] = ending
    if "regions" in contract:
        raw = contract.get("regions")
        if not isinstance(raw, list):
            raise ContractError(
                f"shot {shot_id}: motion_contract regions must be a list", shot_id
            )
        regions: list[dict[str, Any]] = []
        for index, item in enumerate(raw):
            where = f"regions[{index}]"
            if not isinstance(item, dict):
                raise ContractError(
                    f"shot {shot_id}: motion_contract {where} must be a mapping", shot_id
                )
            bad = sorted(set(item) - REGION_KEYS)
            if bad:
                raise ContractError(
                    f"shot {shot_id}: motion_contract {where} has unknown key(s): "
                    f"{', '.join(str(k) for k in bad)}",
                    shot_id,
                )
            region: dict[str, Any] = {
                "name": _nonempty_string(item.get("name"), f"{where}.name", shot_id)
            }
            motions = item.get("allowed_motion") or []
            if not isinstance(motions, list):
                raise ContractError(
                    f"shot {shot_id}: motion_contract {where}.allowed_motion must be a list",
                    shot_id,
                )
            region["allowed_motion"] = [
                _nonempty_string(m, f"{where}.allowed_motion[{m_i}]", shot_id)
                for m_i, m in enumerate(motions)
            ]
            if "deformation" in item:
                deformation = item.get("deformation")
                if deformation not in DEFORMATION_VALUES:
                    raise ContractError(
                        f"shot {shot_id}: motion_contract {where}.deformation must be one of "
                        f"{', '.join(sorted(DEFORMATION_VALUES))}",
                        shot_id,
                    )
                region["deformation"] = deformation
            for flag in ("preserve_text", "preserve_geometry"):
                if flag in item:
                    if not isinstance(item[flag], bool):
                        raise ContractError(
                            f"shot {shot_id}: motion_contract {where}.{flag} must be true or false",
                            shot_id,
                        )
                    region[flag] = item[flag]
            regions.append(region)
        normalized["regions"] = regions
    if not normalized:
        raise ContractError(
            f"shot {shot_id}: motion_contract must define character_type, motion_constraints, "
            "ending or regions",
            shot_id,
        )
    return copy.deepcopy(normalized)


def motion_contract_clause(contract: dict[str, Any]) -> str:
    """Turn a validated motion contract into deterministic prompt/QA language."""
    parts: list[str] = []
    character_type = str(contract.get("character_type") or "").strip()
    if character_type:
        parts.append(f"Character type: {character_type}.")
    constraints = contract.get("motion_constraints") or {}
    if constraints:
        phrases: list[str] = []
        for key in sorted(constraints):
            value = constraints[key]
            negative = {
                "mouth_articulation": "the mouth is a rigid painted closed-lip surface",
                "independent_eye_movement": "the eyes are fixed painted eyes",
                "facial_expression_changes": "the facial expression is painted and static",
                "blinking": "the eyes remain fixed and open",
            }
            positive = {
                "whole_body_pivot": "whole-body pivot is allowed",
                "head_rotation": "rigid head rotation is allowed",
                "soft_fabric_deformation": "soft fabric deformation is allowed",
                "mouth_articulation": "the puppet mouth opens and moves while speaking",
                "blinking": "the puppet eyes may blink",
                "facial_expression_changes": "the painted face may shift subtly as the mouth moves",
            }
            if value is False and key in negative:
                phrases.append(negative[key])
            elif value is True and key in positive:
                phrases.append(positive[key])
            elif value is True and key in negative:
                phrases.append(f"{key.replace('_', ' ')} is allowed")
            elif value is False and key in positive:
                phrases.append(f"{key.replace('_', ' ')} is forbidden")
            else:
                phrases.append(f"{key.replace('_', ' ')}: {str(value).lower()}")
        parts.append("Motion constraints: " + "; ".join(phrases) + ".")
    ending = contract.get("ending") or {}
    if ending:
        stop = ending.get("motion_stop_seconds")
        hold = ending.get("hold_seconds")
        if stop is not None and hold is not None:
            parts.append(
                f"Ending: motion stops at {float(stop):g} seconds and holds motionless for "
                f"{float(hold):g} seconds."
            )
        elif stop is not None:
            parts.append(f"Ending: motion stops at {float(stop):g} seconds.")
    regions = contract.get("regions") or []
    if regions:
        region_clauses: list[str] = []
        for region in regions:
            name = region["name"]
            allowed = ", ".join(region.get("allowed_motion") or []) or "none"
            clause = f"{name}: allowed {allowed}"
            if region.get("deformation"):
                clause += f", deformation {region['deformation']}"
            if region.get("preserve_text"):
                clause += ", preserve text"
            if region.get("preserve_geometry"):
                clause += ", preserve geometry"
            region_clauses.append(clause)
        parts.append("Region constraints: " + "; ".join(region_clauses) + ".")
    return " ".join(parts)
