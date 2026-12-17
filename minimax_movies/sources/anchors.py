"""Propose character appearance anchors from ingested reference images (vision judge chain)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from minimax_movies import vision
from minimax_movies.brief import load_brief, write_brief
from minimax_movies.errors import QaUnavailable, SourceError
from minimax_movies.sources.intake import PROPOSALS_RELPATH

ANCHOR_PROMPT = (
    "You are a casting and continuity assistant for a film. Look at the reference image(s) of "
    "the character {character}. List 3 to 4 fixed visual details that must never change between "
    "shots (build, wardrobe, colours, distinguishing features). Answer with ONLY a JSON object: "
    '{{"anchors": ["detail 1", "detail 2", "detail 3"]}}'
)


@dataclass(frozen=True)
class AnchorProposal:
    character: str
    anchors: list[str]
    backend: str
    images: list[str]


def _find_character(brief: dict, character: str) -> tuple[int, dict]:
    characters = brief.get("characters") or []
    if not isinstance(characters, list):
        raise SourceError(character, "brief characters must be a list")
    for idx, item in enumerate(characters):
        if isinstance(item, dict) and str(item.get("name")) == character:
            return idx, item
    for idx, item in enumerate(characters):
        if isinstance(item, dict) and str(item.get("name", "")).lower() == character.lower():
            return idx, item
    raise SourceError(character, f"unknown character: {character}")


def _ingested_reference_images(brief: dict, movie: Path, character: str) -> list[Path]:
    images: list[Path] = []
    for entry in brief.get("sources") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("status") != "ingested":
            continue
        if entry.get("role") != "character_ref":
            continue
        if entry.get("character") != character:
            continue
        if entry.get("kind") != "image":
            continue
        local = entry.get("local")
        if not local:
            continue
        path = movie / str(local)
        if path.is_file():
            images.append(path)
    return images


def parse_anchor_reply(text: str) -> list[str]:
    """Parse a judge reply into 3-4 anchors: JSON {"anchors": [...]} or bullet/numbered lines."""
    raw = (text or "").strip()
    anchors: list[str] = []
    # 1) JSON object anywhere in the reply
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict) and isinstance(data.get("anchors"), list):
                anchors = [str(a).strip() for a in data["anchors"] if str(a).strip()]
        except json.JSONDecodeError:
            anchors = []
    if not anchors:
        # 2) bullet or numbered lines
        for line in raw.splitlines():
            candidate = line.strip()
            if not candidate:
                continue
            candidate = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", candidate).strip()
            if candidate and candidate.endswith(":"):
                continue
            if candidate:
                anchors.append(candidate)
    anchors = [a for a in anchors if 0 < len(a) <= 200]
    if len(anchors) < 3:
        raise ValueError(f"judge reply did not contain 3-4 anchors: {raw[:200]!r}")
    return anchors[:4]


def propose_anchors(
    movie_dir: str | Path,
    character: str,
    judge: Callable[[list[Path], str], str] | None = None,
) -> AnchorProposal:
    movie = Path(movie_dir)
    brief = load_brief(movie / "brief.yaml")
    _find_character(brief, character)
    images = _ingested_reference_images(brief, movie, character)
    if not images:
        raise SourceError(
            character,
            f"no ingested reference images for character {character} (add "
            "characters[].reference_files and run sources ingest)",
        )
    prompt = ANCHOR_PROMPT.format(character=character)

    if judge is not None:
        tried = "custom"
        try:
            reply = judge(images, prompt)
        except Exception as exc:
            raise QaUnavailable([tried], f"vision judge failed ({tried}): {exc}") from exc
        try:
            anchors = parse_anchor_reply(reply)
        except ValueError as exc:
            raise QaUnavailable([tried], str(exc)) from exc
        backend = tried
    else:
        try:
            reply, backend = vision.ask(images, prompt)
        except QaUnavailable:
            raise
        try:
            anchors = parse_anchor_reply(reply)
        except ValueError as exc:
            raise QaUnavailable([backend], str(exc)) from exc

    return AnchorProposal(
        character=character, anchors=anchors, backend=backend, images=[str(p) for p in images]
    )


def apply_anchors(movie_dir: str | Path, character: str, anchors: list[str], backend: str) -> None:
    """Write confirmed anchors to the brief with provenance and log the backend used."""
    movie = Path(movie_dir)
    brief_path = movie / "brief.yaml"
    brief = load_brief(brief_path)
    idx, item = _find_character(brief, character)
    item["appearance_anchors"] = list(anchors)
    provenance = brief.setdefault("provenance", {})
    provenance[f"characters[{idx}].appearance_anchors"] = "derived-from-reference"
    write_brief(brief_path, brief)

    proposals_path = movie / PROPOSALS_RELPATH
    existing: dict = {}
    if proposals_path.is_file():
        try:
            loaded = json.loads(proposals_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}
    existing[item.get("name", character)] = {
        "character_index": idx,
        "anchors": list(anchors),
        "backend": backend,
        "images": [
            e.get("local")
            for e in (brief.get("sources") or [])
            if isinstance(e, dict)
            and e.get("role") == "character_ref"
            and e.get("character") == item.get("name", character)
            and e.get("status") == "ingested"
        ],
    }
    proposals_path.parent.mkdir(parents=True, exist_ok=True)
    proposals_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
