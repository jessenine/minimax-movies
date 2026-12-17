"""Interview session logic: next questions, answers with provenance, contract echo."""

from __future__ import annotations

import json
from dataclasses import dataclass

from minimax_movies.brief import (
    BriefError,
    _is_answered,
    get_path,
    normalize_path,
    parse_slot_value,
    set_path,
)
from minimax_movies.interview.question_bank import ProposedDefault, QuestionBank, Slot


def fmt_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


@dataclass(frozen=True)
class QuestionInstance:
    slot: Slot
    instance_id: str
    question: str
    proposed_default: ProposedDefault
    character: str | None = None
    index: int | None = None

    def display_default(self) -> str:
        pd = self.proposed_default
        if pd.derived:
            if pd.value is not None:
                return fmt_value(pd.value)
            return f"(derive from {pd.rule})"
        if pd.value is None:
            if self.slot.id == "movie.logline":
                return "(your description - the seed)"
            return "(none)"
        return fmt_value(pd.value)


def next_questions(brief: dict, bank: QuestionBank, limit: int | None = None) -> list[QuestionInstance]:
    """Unanswered active slots, required first, at most ``limit`` (default ask_rules.batch_size)."""
    if limit is None:
        limit = int(bank.ask_rules.get("batch_size", 3))

    required: list[QuestionInstance] = []
    optional: list[QuestionInstance] = []

    for section in bank.sections:
        for slot in section.slots:
            if not bank.is_active(slot, brief):
                continue
            pd = bank.default_for(slot, brief)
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
                    if _is_answered(value, slot):
                        continue
                    question = slot.question.format(
                        character=item.get("name") or f"character {idx}"
                    )
                    instance = QuestionInstance(
                        slot=slot,
                        instance_id=where,
                        question=question,
                        proposed_default=pd,
                        character=item.get("name"),
                        index=idx,
                    )
                    if slot.required:
                        required.append(instance)
                    elif pd.value is not None or pd.derived:
                        optional.append(instance)
                continue

            value = get_path(brief, slot.key)
            if slot.required:
                if _is_answered(value, slot):
                    continue
                required.append(
                    QuestionInstance(
                        slot=slot,
                        instance_id=slot.key,
                        question=slot.question,
                        proposed_default=pd,
                    )
                )
            else:
                if value is not None:
                    continue  # explicitly answered (empty string counts as answered)
                if pd.value is None and not pd.derived:
                    continue  # null default: already defaulted to none
                optional.append(
                    QuestionInstance(
                        slot=slot,
                        instance_id=slot.key,
                        question=slot.question,
                        proposed_default=pd,
                    )
                )

    return (required + optional)[:limit]


def _resolve_slot(bank: QuestionBank, slot_id: str) -> tuple[Slot, str]:
    slot_id = str(slot_id)
    if slot_id in bank.by_id:
        slot = bank.by_id[slot_id]
        if "[]" in slot.id:
            raise BriefError(
                f"slot {slot.id} is a per-item slot; address it by index "
                f"(e.g. {slot.id.replace('[]', '[0]')})",
                slot.id,
            )
        return slot, slot.key
    norm = normalize_path(slot_id)
    if norm in bank.by_id:
        slot = bank.by_id[norm]
        if "[]" not in slot.key:
            raise BriefError(f"slot {slot.id} is not indexed: {slot_id}", slot_id)
        return slot, slot_id
    raise BriefError(f"unknown slot: {slot_id}", slot_id)


def answer(
    brief: dict,
    bank: QuestionBank,
    slot_id: str,
    raw_value: object | None = None,
    use_default: bool = False,
) -> tuple[str, object, str]:
    """Record an answer; returns (concrete path, value, source)."""
    slot, concrete = _resolve_slot(bank, slot_id)
    if use_default:
        pd = bank.default_for(slot, brief)
        if pd.value is None or pd.needs_derivation:
            rule = pd.rule or "the brief"
            raise BriefError(
                f"slot {slot.id} has no computable default (needs a value derived from {rule}); "
                "answer it explicitly",
                slot.id,
            )
        value = pd.value
        source = "default"
    else:
        if raw_value is None:
            raise BriefError(f"slot {slot.id} needs a value (or --default)", slot.id)
        value = parse_slot_value(slot, raw_value)
        source = "user"

    set_path(brief, concrete, value, bank)
    provenance = brief.setdefault("provenance", {})
    provenance[concrete] = source
    if source == "default":
        confirmation = brief.setdefault("confirmation", {})
        answered = confirmation.setdefault("answered_by_default", [])
        if slot.id not in answered:
            answered.append(slot.id)
    return concrete, value, source


def summary(brief: dict, bank: QuestionBank) -> str:
    """The creative-contract echo: present values, defaulted slots labelled, open slots listed."""
    movie = brief.get("movie") or {}
    title = movie.get("title") or "(untitled)"
    slug = movie.get("slug") or "no-slug"
    lines = [f"Creative contract - {title} ({slug})"]
    logline = movie.get("logline")
    if logline:
        lines.append(f"logline: {fmt_value(logline)}")

    provenance = brief.get("provenance") or {}
    confirmation = brief.get("confirmation") or {}
    defaulted = set(confirmation.get("answered_by_default") or [])

    open_required: list[str] = []
    for section in bank.sections:
        section_lines: list[str] = []
        for slot in section.slots:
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
                    if value is None or (slot.required and not _is_answered(value, slot)):
                        if slot.required:
                            name = item.get("name") or f"#{idx}"
                            open_required.append(
                                f"{slot.id} (character {name!r}, index {idx})"
                            )
                        continue
                    label = (
                        " (default)"
                        if provenance.get(where) == "default" or slot.id in defaulted
                        else ""
                    )
                    section_lines.append(f"  {where}: {fmt_value(value)}{label}")
                continue

            value = get_path(brief, slot.key)
            if value is None or (slot.required and not _is_answered(value, slot)):
                if slot.required:
                    open_required.append(slot.key)
                continue
            label = (
                " (default)"
                if provenance.get(slot.key) == "default" or slot.key in defaulted
                else ""
            )
            section_lines.append(f"  {slot.key}: {fmt_value(value)}{label}")
        if section_lines:
            lines.append("")
            lines.append(section.title)
            lines.extend(section_lines)

    lines.append("")
    if open_required:
        lines.append("Open")
        for key in open_required:
            lines.append(f"  - {key} (required)")
    else:
        lines.append("Open: none")

    if confirmation.get("confirmed_by_user") is True:
        lines.append(
            f"Confirmation: confirmed"
            + (f" on {confirmation.get('confirmed_at')}" if confirmation.get("confirmed_at") else "")
        )
    else:
        lines.append("Confirmation: NOT confirmed - confirmation.confirmed_by_user is false")

    unresolved = [
        source
        for source in (brief.get("sources") or [])
        if isinstance(source, dict) and source.get("status") == "unresolved"
    ]
    if unresolved:
        lines.append("")
        lines.append("Unresolved sources")
        for source in unresolved:
            lines.append(
                f"  - {source.get('id')} ({source.get('origin')}): {source.get('reason')}"
            )
    return "\n".join(lines)
