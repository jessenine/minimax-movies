"""The brief: schema version 1, dotted access, validation and digest.

A brief is the confirmed creative contract in ``movies/<slug>/brief.yaml``. Keys are the
dotted slot keys from the question bank; the checker refuses unknown keys, reports every
missing required slot by dotted key, and gates on ``confirmation.confirmed_by_user``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from minimax_movies.interview.question_bank import QuestionBank, Slot, load_question_bank

SCHEMA_VERSION = 1

PROVENANCE_SOURCES = ("user", "default", "derived-from-reference")
SOURCE_STATUSES = ("ingested", "unresolved", "dropped")
SOURCE_FIELDS = (
    "id",
    "role",
    "character",
    "origin",
    "local",
    "kind",
    "sha256",
    "size_bytes",
    "status",
    "reason",
    "note",
)

_INDEX_RE = re.compile(r"\[\d+\]")
_PATH_PART_RE = re.compile(r"^([A-Za-z0-9_]+)(?:\[(\d+)\])?$")


class BriefError(Exception):
    """A brief operation failed; ``slot`` names the dotted key when there is one."""

    def __init__(self, message: str, slot: str | None = None) -> None:
        super().__init__(message)
        self.slot = slot


def new_brief(bank: QuestionBank | None = None) -> dict:
    """A fresh, empty brief skeleton."""
    return {
        "schema_version": SCHEMA_VERSION,
        "movie": {},
        "format": {},
        "story": {"beats": {}},
        "look": {},
        "characters": [],
        "words": {"dialogue": [], "on_screen_text": []},
        "sound": {"music": {}},
        "deliverable": {},
        "render": {},
        "confirmation": {
            "confirmed_by_user": False,
            "confirmed_at": None,
            "answered_by_default": [],
        },
        "provenance": {},
    }


def allowed_paths(bank: QuestionBank) -> set[str]:
    """Every dotted path the brief schema accepts, derived from the bank plus fixed keys."""
    allowed = {
        "schema_version",
        "provenance",
        "sources",
        "movie.slug",
        "confirmation.confirmed_by_user",
        "confirmation.confirmed_at",
        "confirmation.answered_by_default",
        "story.shot_contracts",
        "story.motion_contracts",
        "story.emotional_curve",
        "render.finishing",
        "render.qa_gates",
        "characters[].proportions",
        "characters[].forbidden_anatomy",
        "characters[].required_views",
    }
    for slot in bank.slots:
        allowed.add(slot.key)
        if slot.type == "object_list" and slot.item_fields:
            for field in slot.item_fields:
                allowed.add(f"{slot.key}[].{field}")
        elif slot.type == "object" and slot.item_fields:
            for field in slot.item_fields:
                allowed.add(f"{slot.key}.{field}")
    for field in SOURCE_FIELDS:
        allowed.add(f"sources[].{field}")
    return allowed


def _prefixes(path: str) -> set[str]:
    out: set[str] = set()
    cur = ""
    for part in path.split("."):
        cur = part if not cur else f"{cur}.{part}"
        out.add(cur)
        if part.endswith("[]"):
            out.add(part[:-2])
    return out


def structural_paths(bank: QuestionBank) -> set[str]:
    """Allowed leaf paths plus every ancestor container path."""
    out: set[str] = set()
    for path in allowed_paths(bank):
        out |= _prefixes(path)
    return out


def normalize_path(path: str) -> str:
    return _INDEX_RE.sub("[]", str(path))


def _parse_path(path: str) -> list[tuple[str, int | None]]:
    tokens: list[tuple[str, int | None]] = []
    for part in str(path).split("."):
        match = _PATH_PART_RE.match(part)
        if not match:
            raise BriefError(f"invalid dotted path: {path}", path)
        name, idx = match.group(1), match.group(2)
        tokens.append((name, int(idx) if idx is not None else None))
    return tokens


def get_path(brief: dict, path: str) -> Any:
    """Return the value at a dotted path (``characters[0].name`` supported) or None."""
    cur: Any = brief
    for name, idx in _parse_path(path):
        if isinstance(cur, dict):
            cur = cur.get(name)
        elif isinstance(cur, list) and name.isdigit():
            pos = int(name)
            cur = cur[pos] if pos < len(cur) else None
        else:
            return None
        if cur is None:
            return None
        if idx is not None:
            if not isinstance(cur, list) or idx >= len(cur):
                return None
            cur = cur[idx]
    return cur


def set_path(brief: dict, path: str, value: Any, bank: QuestionBank | None = None) -> None:
    """Set a dotted path; refuses unknown keys and out-of-range list indices."""
    if bank is None:
        bank = load_question_bank()
    if normalize_path(path) not in allowed_paths(bank):
        raise BriefError(f"unknown key: {path}", path)
    tokens = _parse_path(path)
    cur: Any = brief
    for i, (name, idx) in enumerate(tokens):
        last = i == len(tokens) - 1
        if not isinstance(cur, dict):
            raise BriefError(f"cannot set {path}: parent is not a mapping", path)
        if idx is None:
            if last:
                cur[name] = value
                return
            nxt = cur.get(name)
            if nxt is None:
                nxt = {}
                cur[name] = nxt
            cur = nxt
        else:
            lst = cur.get(name)
            if lst is None:
                lst = []
                cur[name] = lst
            if not isinstance(lst, list):
                raise BriefError(f"cannot set {path}: {name} is not a list", path)
            if idx > len(lst):
                raise BriefError(f"index {idx} out of range for {name} in {path}", path)
            if last:
                if idx == len(lst):
                    lst.append(value)
                else:
                    lst[idx] = value
                return
            if idx == len(lst):
                lst.append({})
            nxt = lst[idx]
            if not isinstance(nxt, dict):
                raise BriefError(f"cannot set {path}: {name}[{idx}] is not a mapping", path)
            cur = nxt
    raise BriefError(f"cannot set empty path: {path}", path)


def parse_slot_value(slot: Slot, raw: Any) -> Any:
    """Coerce a CLI string to the slot's type and validate choices/ranges."""
    if not isinstance(raw, str):
        value = raw
    else:
        text = raw.strip()
        if slot.type in ("string", "text"):
            if not text:
                raise BriefError(f"slot {slot.id}: value must not be empty", slot.id)
            value = text
        elif slot.type == "int":
            try:
                value = int(text)
            except ValueError as exc:
                raise BriefError(f"slot {slot.id}: expected an integer, got {raw!r}", slot.id) from exc
        elif slot.type == "bool":
            low = text.lower()
            if low in ("true", "1", "yes", "y", "on"):
                value = True
            elif low in ("false", "0", "no", "n", "off"):
                value = False
            else:
                raise BriefError(f"slot {slot.id}: expected true or false, got {raw!r}", slot.id)
        elif slot.type == "choice":
            if not text:
                raise BriefError(f"slot {slot.id}: value must not be empty", slot.id)
            value = text
        elif slot.type == "list":
            if text.startswith("[") or text.startswith("{"):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise BriefError(f"slot {slot.id}: invalid JSON list: {raw!r}", slot.id) from exc
                if not isinstance(parsed, list):
                    raise BriefError(f"slot {slot.id}: expected a JSON list, got {raw!r}", slot.id)
                value = parsed
            elif text == "":
                value = []
            else:
                value = [part.strip() for part in text.split(",") if part.strip()]
        elif slot.type in ("object", "object_list"):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                raise BriefError(f"slot {slot.id}: expected JSON, got {raw!r}", slot.id) from exc
            if slot.type == "object":
                if not isinstance(parsed, dict):
                    raise BriefError(f"slot {slot.id}: expected a JSON object, got {raw!r}", slot.id)
                value = parsed
            else:
                if isinstance(parsed, dict):
                    value = [parsed]
                elif isinstance(parsed, list) and all(isinstance(i, dict) for i in parsed):
                    value = parsed
                else:
                    raise BriefError(
                        f"slot {slot.id}: expected a JSON object or list of objects, got {raw!r}",
                        slot.id,
                    )
        else:  # pragma: no cover - VALID_TYPES guarantees this
            value = text

    validate_value(slot, value, slot.id)
    return value


def validate_value(slot: Slot, value: Any, where: str) -> None:
    """Raise BriefError when a value does not satisfy the slot's type, choices or range."""
    gaps: list[str] = []
    _collect_value_gaps(slot, value, where, gaps)
    if gaps:
        raise BriefError(gaps[0], slot.id)


def _collect_value_gaps(slot: Slot, value: Any, where: str, gaps: list[str]) -> None:
    t = slot.type
    if t == "choice":
        if not isinstance(value, str) or value not in slot.choices:
            gaps.append(
                f"invalid choice for {where}: {value!r} (allowed: {', '.join(slot.choices)})"
            )
    elif t == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            gaps.append(f"invalid value for {where}: expected int, got {value!r}")
        elif slot.range is not None and not (slot.range[0] <= value <= slot.range[1]):
            gaps.append(
                f"invalid value for {where}: {value} is outside {slot.range[0]}..{slot.range[1]}"
            )
    elif t == "bool":
        if not isinstance(value, bool):
            gaps.append(f"invalid value for {where}: expected true or false, got {value!r}")
    elif t == "list":
        if not isinstance(value, list):
            gaps.append(f"invalid value for {where}: expected a list, got {value!r}")
    elif t == "object":
        if not isinstance(value, dict):
            gaps.append(f"invalid value for {where}: expected an object, got {value!r}")
    elif t == "object_list":
        if not isinstance(value, list) or any(not isinstance(i, dict) for i in value):
            gaps.append(f"invalid value for {where}: expected a list of objects, got {value!r}")
    elif t in ("string", "text"):
        if not isinstance(value, str):
            gaps.append(f"invalid value for {where}: expected text, got {value!r}")


def _is_answered(value: Any, slot: Slot) -> bool:
    if value is None:
        return False
    if slot.required:
        if isinstance(value, str):
            return bool(value.strip())
        if isinstance(value, (list, dict)):
            return len(value) > 0
    return True


def check_brief(brief: dict, bank: QuestionBank) -> list[str]:
    """Return every gap blocking the brief (empty list means the brief is valid and confirmed)."""
    gaps: list[str] = []
    if not isinstance(brief, dict):
        return ["brief is not a mapping"]

    if brief.get("schema_version") != SCHEMA_VERSION:
        gaps.append(
            f"schema_version must be {SCHEMA_VERSION} (got {brief.get('schema_version')!r})"
        )

    structural = structural_paths(bank)
    _walk_unknown(brief, "", structural, gaps)

    characters = brief.get("characters")
    if isinstance(characters, list):
        for index, character in enumerate(characters):
            if not isinstance(character, dict):
                continue
            label = f"characters[{index}]"
            name = str(character.get("name") or label)
            if "proportions" in character:
                props = character.get("proportions")
                if not isinstance(props, str) or not props.strip():
                    gaps.append(f"characters.{name}.proportions must be a non-empty string")
            if "forbidden_anatomy" in character:
                forbidden = character.get("forbidden_anatomy")
                if (
                    not isinstance(forbidden, list)
                    or not forbidden
                    or not all(isinstance(x, str) and x.strip() for x in forbidden)
                ):
                    gaps.append(
                        f"characters.{name}.forbidden_anatomy must be a non-empty list of strings"
                    )
            if "required_views" in character:
                views = character.get("required_views")
                if (
                    not isinstance(views, list)
                    or not views
                    or not all(isinstance(x, str) and x.strip() for x in views)
                ):
                    gaps.append(
                        f"characters.{name}.required_views must be a non-empty list of strings"
                    )

    for slot in bank.slots:
        if not bank.is_active(slot, brief):
            continue
        if slot.per_item_of:
            items = get_path(brief, slot.per_item_of)
            if not isinstance(items, list):
                continue
            field = slot.key.split("[].")[1]
            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                where = f"{slot.per_item_of}[{idx}].{field}"
                value = item.get(field)
                if value is not None:
                    _collect_value_gaps(slot, value, where, gaps)
                if slot.required and not _is_answered(value, slot):
                    name = item.get("name") or f"#{idx}"
                    gaps.append(
                        f"missing required slot: {slot.id} (character {name!r}, index {idx})"
                    )
        else:
            value = get_path(brief, slot.key)
            if value is not None:
                _collect_value_gaps(slot, value, slot.key, gaps)
            if slot.required and not _is_answered(value, slot):
                gaps.append(f"missing required slot: {slot.key}")

    confirmation = brief.get("confirmation")
    if not isinstance(confirmation, dict):
        gaps.append("confirmation must be a mapping")
    else:
        if confirmation.get("confirmed_by_user") is not True:
            gaps.append(
                "confirmation.confirmed_by_user must be true "
                "(the creative contract has not been confirmed)"
            )
        elif not confirmation.get("confirmed_at"):
            gaps.append("confirmation.confirmed_at is required when confirmed_by_user is true")

    story = brief.get("story") or {}
    contracts = story.get("shot_contracts")
    if contracts is not None:
        if not isinstance(contracts, dict):
            gaps.append("story.shot_contracts must be a mapping of shot id to contract")
        else:
            from minimax_movies.contracts import validate_shot_contract
            from minimax_movies.errors import ContractError

            for shot_key, contract in contracts.items():
                if not re.match(r"^s\d{2,}$", str(shot_key)):
                    gaps.append(f"story.shot_contracts key must look like s01 (got {shot_key!r})")
                    continue
                try:
                    validate_shot_contract(contract, str(shot_key))
                except ContractError as exc:
                    gaps.append(str(exc))
    motion_contracts = story.get("motion_contracts")
    if motion_contracts is not None:
        if not isinstance(motion_contracts, dict):
            gaps.append("story.motion_contracts must be a mapping of shot id to motion contract")
        else:
            from minimax_movies.errors import ContractError
            from minimax_movies.motion import validate_motion_contract

            for shot_key, contract in motion_contracts.items():
                if not re.match(r"^s\d{2,}$", str(shot_key)):
                    gaps.append(f"story.motion_contracts key must look like s01 (got {shot_key!r})")
                    continue
                try:
                    validate_motion_contract(contract, str(shot_key))
                except ContractError as exc:
                    gaps.append(str(exc))
    emotional_curve = story.get("emotional_curve")
    if emotional_curve is not None:
        from minimax_movies.emotion import validate_emotion_curve
        from minimax_movies.errors import ContractError

        try:
            points = validate_emotion_curve(emotional_curve)
            runtime = (brief.get("format") or {}).get("target_runtime_seconds")
            if isinstance(runtime, (int, float)) and not isinstance(runtime, bool):
                if points[-1]["seconds"] > float(runtime) + 1e-6:
                    gaps.append(
                        "story.emotional_curve cannot extend past format.target_runtime_seconds"
                    )
        except ContractError as exc:
            gaps.append(str(exc))
    render = brief.get("render") or {}
    if "finishing" in render:
        from minimax_movies.errors import FinishingError
        from minimax_movies.finishing import validate_finishing_config

        try:
            validate_finishing_config(render.get("finishing"))
        except FinishingError as exc:
            gaps.append(str(exc))
    if "qa_gates" in render:
        gates = render.get("qa_gates")
        allowed_gates = {"reference", "motion", "emotion", "voice"}
        if not isinstance(gates, list) or not all(isinstance(g, str) for g in gates):
            gaps.append("render.qa_gates must be a list of strings")
        else:
            unknown = sorted(set(gates) - allowed_gates)
            if unknown:
                gaps.append(
                    f"render.qa_gates has unknown value(s): {', '.join(unknown)} "
                    f"(allowed: {', '.join(sorted(allowed_gates))})"
                )
            if len(gates) != len(set(gates)):
                gaps.append("render.qa_gates must not contain duplicates")

    for source in brief.get("sources") or []:
        if not isinstance(source, dict):
            continue
        for field in ("id", "origin", "status"):
            if not source.get(field):
                gaps.append(f"source entry missing required field '{field}': {source!r}")
        status = source.get("status")
        if status not in SOURCE_STATUSES:
            gaps.append(f"invalid source status for {source.get('id')}: {status!r}")
        if status == "unresolved":
            gaps.append(
                f"unresolved source: {source.get('id')} ({source.get('origin')}): "
                f"{source.get('reason')}"
            )
    return gaps


def _walk_unknown(node: Any, path: str, structural: set[str], gaps: list[str]) -> None:
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        child = f"{path}.{key}" if path else str(key)
        if child == "provenance":
            _check_provenance(value, structural, gaps)
            continue
        if child == "confirmation":
            _check_confirmation(value, child, structural, gaps)
            continue
        if child in (
            "story.shot_contracts",
            "story.motion_contracts",
            "story.emotional_curve",
            "render.finishing",
        ):
            continue
        if child not in structural:
            gaps.append(f"unknown key: {child}")
            continue
        if isinstance(value, dict):
            _walk_unknown(value, child, structural, gaps)
        elif isinstance(value, list) and any(isinstance(item, dict) for item in value):
            for item in value:
                if isinstance(item, dict):
                    _walk_unknown(item, f"{child}[]", structural, gaps)


def _check_provenance(value: Any, structural: set[str], gaps: list[str]) -> None:
    if not isinstance(value, dict):
        gaps.append("provenance must be a mapping of slot path to source")
        return
    for key, source in value.items():
        norm = normalize_path(str(key))
        if norm not in structural:
            gaps.append(f"unknown key: provenance.{key}")
        if source not in PROVENANCE_SOURCES:
            gaps.append(
                f"invalid provenance source for {key}: {source!r} "
                f"(allowed: {', '.join(PROVENANCE_SOURCES)})"
            )


def _check_confirmation(value: Any, path: str, structural: set[str], gaps: list[str]) -> None:
    if not isinstance(value, dict):
        gaps.append("confirmation must be a mapping")
        return
    for key, field_value in value.items():
        child = f"{path}.{key}"
        if child not in structural:
            gaps.append(f"unknown key: {child}")
            continue
        if key == "answered_by_default":
            if not isinstance(field_value, list):
                gaps.append("confirmation.answered_by_default must be a list")
                continue
            for entry in field_value:
                norm = normalize_path(str(entry))
                if norm not in structural:
                    gaps.append(f"unknown key in confirmation.answered_by_default: {entry}")


def brief_digest(brief: dict) -> str:
    """sha256 over the canonical (sorted-key) YAML serialisation of the brief."""
    canonical = yaml.safe_dump(
        brief, sort_keys=True, default_flow_style=False, allow_unicode=True
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_brief(path: str | Path) -> dict:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"brief not found: {p}")
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise BriefError(f"brief must be a YAML mapping: {p}")
    return data


def write_brief(path: str | Path, brief: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        brief, sort_keys=False, default_flow_style=False, allow_unicode=True
    )
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)
