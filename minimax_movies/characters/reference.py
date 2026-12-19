"""Deterministic character reference packages for locked still generation (e18s01).

A package per character records:
- appearance anchors from the confirmed brief;
- proportions (explicit ``characters[].proportions`` or the description fallback);
- forbidden anatomy (explicit ``characters[].forbidden_anatomy`` plus shot contract forbiddens);
- ingested character reference views classified from source filenames (front/side/back/
  three_quarter/detail), validated against the sources manifest digest;
- gaps, so incomplete packages fail closed before any still render is submitted.

The aggregate package is written to ``movies/<slug>/references/packages.json``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from minimax_movies.brief import load_brief
from minimax_movies.errors import CharacterLockError

SCHEMA_VERSION = 1
PACKAGE_RELPATH = Path("references") / "packages.json"
DEFAULT_REQUIRED_VIEWS = ("front", "side")
KNOWN_VIEWS = ("front", "side", "back", "three_quarter", "detail")

_VIEW_ALIASES = {
    "front": "front",
    "face": "front",
    "portrait": "front",
    "side": "side",
    "profile": "side",
    "left": "side",
    "right": "side",
    "back": "back",
    "rear": "back",
    "three_quarter": "three_quarter",
    "threequarter": "three_quarter",
    "3q": "three_quarter",
    "3 4": "three_quarter",
    "detail": "detail",
    "closeup": "detail",
    "close_up": "detail",
    "close": "detail",
}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_view(value: object) -> str | None:
    """Map a view label or filename token to a canonical view name, or None."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    compact = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    if compact in _VIEW_ALIASES:
        return _VIEW_ALIASES[compact]
    tokens = [tok for tok in re.findall(r"[a-z0-9]+", text) if tok]
    for i in range(len(tokens) - 1):
        pair = f"{tokens[i]}_{tokens[i + 1]}"
        if pair in _VIEW_ALIASES:
            return _VIEW_ALIASES[pair]
    for token in tokens:
        if token in _VIEW_ALIASES:
            return _VIEW_ALIASES[token]
    if "3q" in compact or "3_4" in compact:
        return "three_quarter"
    return None


def classify_view(filename: str) -> str:
    """Classify a reference image filename as a canonical view or 'unclassified'."""
    return canonical_view(filename) or "unclassified"


def _load_sources(movie: Path) -> list[dict[str, Any]]:
    path = movie / "sources" / "manifest.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise CharacterLockError(
            f"cannot read sources manifest {path}: {exc}",
            file=str(path),
        ) from exc
    if not isinstance(data, dict):
        raise CharacterLockError(
            f"sources manifest {path} must be a JSON object",
            file=str(path),
        )
    entries = data.get("sources") or []
    return [entry for entry in entries if isinstance(entry, dict)]


def _contract_forbiddens(brief: dict) -> list[str]:
    forbidden: list[str] = []
    contracts = (brief.get("story") or {}).get("shot_contracts")
    if isinstance(contracts, dict):
        for contract in contracts.values():
            if not isinstance(contract, dict):
                continue
            for item in contract.get("forbidden") or []:
                if isinstance(item, str) and item.strip() and item.strip() not in forbidden:
                    forbidden.append(item.strip())
    return forbidden


def _normalized_required_views(raw: Any, character_name: str, gaps: list[str]) -> list[str]:
    if raw is None:
        return list(DEFAULT_REQUIRED_VIEWS)
    if not isinstance(raw, list) or not raw or not all(isinstance(x, str) and x.strip() for x in raw):
        gaps.append(f"{character_name}: required_views must be a non-empty list of view names")
        return list(DEFAULT_REQUIRED_VIEWS)
    views: list[str] = []
    for item in raw:
        canonical = canonical_view(item)
        if canonical is None or canonical not in KNOWN_VIEWS:
            gaps.append(
                f"{character_name}: unsupported required view {item!r} "
                f"(allowed: {', '.join(KNOWN_VIEWS)})"
            )
            continue
        if canonical not in views:
            views.append(canonical)
    return views


def build_character_packages(movie_dir: str | Path, *, write: bool = True) -> dict[str, Any]:
    """Build and validate character reference packages for a movie workspace."""
    movie = Path(movie_dir)
    brief_path = movie / "brief.yaml"
    if not brief_path.is_file():
        raise CharacterLockError(
            f"brief.yaml not found in {movie}",
            file=str(brief_path),
        )
    brief = load_brief(brief_path)
    sources = _load_sources(movie)
    contract_forbidden = _contract_forbiddens(brief)

    characters_out: dict[str, Any] = {}
    aggregate_gaps: list[str] = []
    characters = brief.get("characters") or []
    if not isinstance(characters, list) or not characters:
        raise CharacterLockError("brief has no characters for a reference package")

    for raw in characters:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            aggregate_gaps.append("character without a name")
            continue
        gaps: list[str] = []
        anchors = [
            str(a).strip()
            for a in (raw.get("appearance_anchors") or [])
            if isinstance(a, str) and str(a).strip()
        ]
        if not anchors:
            gaps.append(f"{name}: appearance_anchors is empty")

        proportions = str(raw.get("proportions") or "").strip()
        proportions_source = "explicit"
        if not proportions:
            proportions = str(raw.get("description") or "").strip()
            proportions_source = "description"
        if not proportions:
            gaps.append(f"{name}: missing proportions (set characters[].proportions)")

        forbidden: list[str] = []
        explicit = raw.get("forbidden_anatomy")
        if explicit is not None:
            if not isinstance(explicit, list) or not all(
                isinstance(x, str) and x.strip() for x in explicit
            ):
                gaps.append(f"{name}: forbidden_anatomy must be a list of strings")
            else:
                for item in explicit:
                    item = item.strip()
                    if item and item not in forbidden:
                        forbidden.append(item)
        for item in contract_forbidden:
            if item not in forbidden:
                forbidden.append(item)
        if not forbidden:
            gaps.append(
                f"{name}: missing forbidden_anatomy (set characters[].forbidden_anatomy "
                "or add shot contract forbiddens)"
            )

        required_views = _normalized_required_views(raw.get("required_views"), name, gaps)
        images: list[dict[str, Any]] = []
        for entry in sources:
            if entry.get("role") != "character_ref" or entry.get("character") != name:
                continue
            if entry.get("status") != "ingested":
                gaps.append(f"{name}: unresolved character reference {entry.get('origin')}")
                continue
            local_rel = str(entry.get("local") or "")
            if not local_rel:
                gaps.append(f"{name}: reference {entry.get('id')} has no local file")
                continue
            local_path = movie / local_rel
            if not local_path.is_file() or local_path.stat().st_size <= 0:
                gaps.append(f"{name}: reference file missing or empty: {local_rel}")
                continue
            if entry.get("kind") != "image":
                gaps.append(f"{name}: reference {local_rel} is not an image")
                continue
            expected_sha = str(entry.get("sha256") or "").strip()
            actual_sha = _sha256_file(local_path)
            if not expected_sha:
                gaps.append(f"{name}: reference {local_rel} has no manifest sha256")
            elif expected_sha != actual_sha:
                gaps.append(f"{name}: reference digest mismatch: {local_rel}")
            view = classify_view(local_rel)
            if view == "unclassified":
                gaps.append(
                    f"{name}: reference {local_rel} has no view token "
                    "(front/side/back/three_quarter/detail)"
                )
            images.append(
                {
                    "file": local_rel.replace("\\", "/"),
                    "origin": entry.get("origin"),
                    "view": view,
                    "sha256": actual_sha,
                    "size_bytes": local_path.stat().st_size,
                }
            )
        images.sort(key=lambda item: item["file"])
        views_present = sorted(
            {img["view"] for img in images if img["view"] in KNOWN_VIEWS}
        )
        missing_views = [view for view in required_views if view not in views_present]
        if missing_views:
            gaps.append(f"{name}: missing reference views: {', '.join(missing_views)}")

        characters_out[name] = {
            "description": str(raw.get("description") or "").strip(),
            "appearance_anchors": anchors,
            "proportions": proportions,
            "proportions_source": proportions_source,
            "forbidden_anatomy": forbidden,
            "required_views": required_views,
            "views_present": views_present,
            "missing_views": missing_views,
            "reference_images": images,
            "ready": not gaps,
            "gaps": gaps,
        }
        aggregate_gaps.extend(gaps)

    package = {
        "schema_version": SCHEMA_VERSION,
        "movie": str((brief.get("movie") or {}).get("slug") or movie.name),
        "ready": not aggregate_gaps,
        "characters": characters_out,
        "gaps": aggregate_gaps,
    }
    if write:
        out = movie / PACKAGE_RELPATH
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(out)
        package["file"] = PACKAGE_RELPATH.as_posix()
    return package


def require_ready_packages(movie_dir: str | Path) -> dict[str, Any]:
    """Build packages and fail closed when any character package has gaps."""
    package = build_character_packages(movie_dir, write=True)
    if not package["ready"]:
        gaps = package["gaps"]
        raise CharacterLockError(
            "character reference lock not ready: " + "; ".join(gaps),
            gaps=gaps,
            file=PACKAGE_RELPATH.as_posix(),
        )
    return package
