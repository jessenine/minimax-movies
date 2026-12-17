"""Load, validate and evaluate the interview question bank.

The question bank (specs/product/INTERVIEW_QUESTION_BANK.yaml) is the single source of
truth for the interview: each slot is one dotted key in the movie brief, with the question,
its proposed default and the render stage that consumes it (``why``).
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

VALID_TYPES = (
    "string",
    "text",
    "int",
    "bool",
    "choice",
    "list",
    "object",
    "object_list",
)

BANK_RELPATH = Path("specs") / "product" / "INTERVIEW_QUESTION_BANK.yaml"
_DERIVE_PREFIX = "derive:"


class QuestionBankError(Exception):
    """Raised when the question bank is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class Slot:
    id: str
    key: str
    section: str
    label: str
    question: str
    why: str
    required: bool
    type: str
    default: Any = None
    choices: Any = ()
    ask_when: str | None = None
    per_item_of: str | None = None
    item_fields: tuple[str, ...] = ()
    range: tuple[int, int] | None = None


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    pitch: str
    slots: tuple[Slot, ...] = ()


@dataclass(frozen=True)
class ProposedDefault:
    value: Any
    derived: bool = False
    rule: str | None = None

    @property
    def needs_derivation(self) -> bool:
        """True when the bank asks for a creative derivation the engine cannot compute."""
        return self.derived and self.value is None


def resolve_bank_path() -> Path:
    """Locate the question bank from the environment, cwd ancestors or the package tree."""
    env = os.environ.get("MINIMAX_MOVIES_BANK")
    if env:
        return Path(env)
    starts = [Path.cwd(), Path(__file__).resolve().parent]
    for start in starts:
        for parent in (start, *start.parents):
            candidate = parent / BANK_RELPATH
            if candidate.is_file():
                return candidate
    raise QuestionBankError(f"question bank not found (looked for {BANK_RELPATH} from {Path.cwd()})")


@lru_cache(maxsize=1)
def _cached_default_bank() -> "QuestionBank":
    return _load(resolve_bank_path())


def load_question_bank(path: str | Path | None = None) -> "QuestionBank":
    """Load and validate the question bank.

    ``path`` defaults to the repo's specs/product/INTERVIEW_QUESTION_BANK.yaml (cached).
    Raises QuestionBankError for a missing file, invalid YAML, duplicate slot ids,
    missing required slot fields, unknown types or ask_when referencing unknown slots.
    """
    if path is None:
        return _cached_default_bank()
    return _load(Path(path))


def _ask_terms(expr: str) -> list[str]:
    terms: list[str] = []
    for clause in expr.split(" or "):
        for raw in clause.split(" and "):
            term = raw.strip()
            if term.startswith("not "):
                term = term[4:].strip()
            if term:
                terms.append(term)
    return terms


def _load(raw_path: Path) -> "QuestionBank":
    if not raw_path.is_file():
        raise QuestionBankError(f"question bank not found: {raw_path}")
    try:
        data = yaml.safe_load(raw_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise QuestionBankError(f"invalid YAML in question bank {raw_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise QuestionBankError(f"question bank must be a mapping: {raw_path}")

    version = data.get("version")
    if not isinstance(version, int):
        raise QuestionBankError("question bank: 'version' must be an integer")

    ask_rules = data.get("ask_rules") or {}
    if not isinstance(ask_rules, dict):
        raise QuestionBankError("question bank: 'ask_rules' must be a mapping")

    sections_raw = data.get("sections")
    if not isinstance(sections_raw, list) or not sections_raw:
        raise QuestionBankError("question bank: 'sections' must be a non-empty list")

    sections: list[Section] = []
    slots: list[Slot] = []
    by_id: dict[str, Slot] = {}
    by_key: dict[str, Slot] = {}

    for section_raw in sections_raw:
        if not isinstance(section_raw, dict) or not section_raw.get("id"):
            raise QuestionBankError("question bank: every section needs an 'id'")
        section_id = str(section_raw["id"])
        section_slots_raw = section_raw.get("slots")
        if not isinstance(section_slots_raw, list):
            raise QuestionBankError(f"question bank: section '{section_id}' needs a 'slots' list")
        section_slots: list[Slot] = []
        for slot_raw in section_slots_raw:
            if not isinstance(slot_raw, dict):
                raise QuestionBankError(f"question bank: section '{section_id}' has a non-mapping slot")
            slot_id = slot_raw.get("id")
            if not slot_id:
                raise QuestionBankError(f"question bank: section '{section_id}' has a slot without 'id'")
            slot_id = str(slot_id)
            for field in ("key", "why", "required", "type"):
                if field not in slot_raw:
                    raise QuestionBankError(f"slot {slot_id}: missing required field '{field}'")
            if slot_id in by_id:
                raise QuestionBankError(f"duplicate slot id: {slot_id}")
            required = slot_raw["required"]
            if not isinstance(required, bool):
                raise QuestionBankError(f"slot {slot_id}: 'required' must be true or false")
            slot_type = slot_raw["type"]
            if slot_type not in VALID_TYPES:
                raise QuestionBankError(f"slot {slot_id}: unknown type '{slot_type}'")
            choices_raw = slot_raw.get("choices") or ()
            if not isinstance(choices_raw, (list, tuple)):
                raise QuestionBankError(f"slot {slot_id}: 'choices' must be a list")
            choices = [str(c) for c in choices_raw]
            if slot_type == "choice" and not choices:
                raise QuestionBankError(f"slot {slot_id}: choice slots need 'choices'")
            range_raw = slot_raw.get("range")
            range_pair: tuple[int, int] | None = None
            if range_raw is not None:
                if (
                    not isinstance(range_raw, (list, tuple))
                    or len(range_raw) != 2
                    or any(isinstance(v, bool) or not isinstance(v, int) for v in range_raw)
                ):
                    raise QuestionBankError(f"slot {slot_id}: 'range' must be [min, max] integers")
                range_pair = (int(range_raw[0]), int(range_raw[1]))
            item_fields_raw = slot_raw.get("item_fields") or ()
            if not isinstance(item_fields_raw, (list, tuple)):
                raise QuestionBankError(f"slot {slot_id}: 'item_fields' must be a list")
            ask_when = slot_raw.get("ask_when")
            if ask_when is not None and not isinstance(ask_when, str):
                raise QuestionBankError(f"slot {slot_id}: 'ask_when' must be a string")
            slot = Slot(
                id=slot_id,
                key=str(slot_raw["key"]),
                section=section_id,
                label=str(slot_raw.get("label") or slot_id),
                question=str(slot_raw.get("question") or ""),
                why=str(slot_raw["why"]),
                required=required,
                type=slot_type,
                default=slot_raw.get("default"),
                choices=choices,
                ask_when=ask_when,
                per_item_of=slot_raw.get("per_item_of"),
                item_fields=tuple(str(f) for f in item_fields_raw),
                range=range_pair,
            )
            section_slots.append(slot)
            slots.append(slot)
            by_id[slot.id] = slot
            if slot.key in by_key:
                raise QuestionBankError(f"duplicate slot key: {slot.key}")
            by_key[slot.key] = slot

        sections.append(
            Section(
                id=section_id,
                title=str(section_raw.get("title") or section_id),
                pitch=str(section_raw.get("pitch") or ""),
                slots=tuple(section_slots),
            )
        )

    for slot in slots:
        if slot.ask_when:
            for term in _ask_terms(slot.ask_when):
                if term not in by_key:
                    raise QuestionBankError(
                        f"slot {slot.id}: ask_when references unknown slot '{term}'"
                    )

    return QuestionBank(
        version=version,
        ask_rules=ask_rules,
        sections=sections,
        slots=slots,
        by_id=by_id,
        by_key=by_key,
        path=raw_path,
    )


def _plain_get(brief: dict, dotted: str) -> Any:
    cur: Any = brief
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur and cur[part] is not None:
            cur = cur[part]
        else:
            return None
    return cur


class QuestionBank:
    def __init__(
        self,
        version: int,
        ask_rules: dict,
        sections: list[Section],
        slots: list[Slot],
        by_id: dict[str, Slot],
        by_key: dict[str, Slot],
        path: Path | None = None,
    ) -> None:
        self.version = version
        self.ask_rules = ask_rules
        self.sections = sections
        self.slots = slots
        self.by_id = by_id
        self.by_key = by_key
        self.path = path

    def effective(self, key: str, brief: dict) -> Any:
        """Brief value for a slot key, falling back to the slot's literal bank default."""
        value = _plain_get(brief, key)
        if value is not None:
            return value
        slot = self.by_key.get(key)
        if slot is not None and slot.default is not None:
            if isinstance(slot.default, str) and slot.default.startswith(_DERIVE_PREFIX):
                return None
            return slot.default
        return None

    def _eval_term(self, term: str, brief: dict) -> bool:
        negate = False
        if term.startswith("not "):
            negate = True
            term = term[4:].strip()
        truthy = bool(self.effective(term, brief))
        return (not truthy) if negate else truthy

    def is_active(self, slot: Slot, brief: dict) -> bool:
        """True when the slot's ask_when condition holds (no ask_when means always active)."""
        if not slot.ask_when:
            return True
        for clause in slot.ask_when.split(" or "):
            parts = [p.strip() for p in clause.split(" and ") if p.strip()]
            if parts and all(self._eval_term(p, brief) for p in parts):
                return True
        return False

    def default_for(self, slot: Slot, brief: dict) -> ProposedDefault:
        """The default proposed for a slot, computed where the rule allows it."""
        raw = slot.default
        if isinstance(raw, str) and raw.startswith(_DERIVE_PREFIX):
            rule = raw[len(_DERIVE_PREFIX) :].strip()
            if rule == "runtime-over-shot-length":
                runtime = self.effective("format.target_runtime_seconds", brief)
                cap = self.effective("render.max_shot_seconds", brief)
                try:
                    runtime = int(runtime if runtime is not None else 30)
                    cap = int(cap if cap is not None else 8)
                except (TypeError, ValueError):
                    runtime, cap = 30, 8
                value = max(1, math.ceil(runtime / max(1, cap)))
                return ProposedDefault(value=value, derived=True, rule=rule)
            if rule in self.by_key:
                target = self.effective(rule, brief)
                if target is None:
                    other = self.by_key[rule].default
                    if not (isinstance(other, str) and other.startswith(_DERIVE_PREFIX)):
                        target = other
                return ProposedDefault(value=target, derived=True, rule=rule)
            return ProposedDefault(value=None, derived=True, rule=rule)
        if raw is None:
            return ProposedDefault(value=None, derived=False, rule=None)
        return ProposedDefault(value=raw, derived=False, rule=None)
