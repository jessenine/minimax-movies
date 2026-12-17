"""Ingest user-supplied source references (local paths or http(s) links) into sources/.

Each brief slot that accepts source material (style references, character images, voice samples,
narration voice, reference music) is collected in deterministic slot order, copied or downloaded
into ``movies/<slug>/sources/<id>-<name>.<ext>`` and recorded in ``sources/manifest.json`` with
sha256, size, kind, role, character and status. A source that cannot be resolved is recorded
``unresolved`` with a reason and blocks ``brief check`` until fixed or explicitly dropped.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.errors import SourceError

LARGE_THRESHOLD_BYTES = 50 * 1024 * 1024

IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif", "bmp"}
AUDIO_EXTS = {"wav", "mp3", "ogg", "flac", "m4a", "aac"}
VIDEO_EXTS = {"mp4", "mov", "webm", "mkv", "avi"}
TEXT_EXTS = {"txt", "md", "json", "yaml", "yml"}
KIND_BY_EXT = (
    {ext: "image" for ext in IMAGE_EXTS}
    | {ext: "audio" for ext in AUDIO_EXTS}
    | {ext: "video" for ext in VIDEO_EXTS}
    | {ext: "text" for ext in TEXT_EXTS}
)

# Source-bearing brief slots, in the order ids are assigned.
SOURCE_SLOTS = (
    ("look.reference_files", "style_ref"),
    ("characters[].reference_files", "character_ref"),
    ("characters[].voice_sample", "character_voice"),
    ("words.narration.voice_sample", "narration_voice"),
    ("sound.music.reference_audio", "music_ref"),
)

MANIFEST_RELPATH = Path("sources") / "manifest.json"
PROPOSALS_RELPATH = Path("sources") / "anchor-proposals.json"

_SAFE_STEM_RE = re.compile(r"[^a-z0-9._-]+")


@dataclass(frozen=True)
class SourceRef:
    slot: str
    role: str
    character: str | None
    origin: str


def validate_origin(origin: object) -> str:
    """Return 'url' or 'local'; raise SourceError for unsupported links or empty values."""
    text = str(origin).strip() if origin is not None else ""
    if not text:
        raise SourceError(str(origin), "empty source origin")
    if "://" in text:
        scheme = text.split("://", 1)[0].lower()
        if scheme in ("http", "https"):
            return "url"
        raise SourceError(text, f"unsupported link scheme: {scheme}")
    return "local"


def collect_source_refs(brief: dict) -> list[SourceRef]:
    """Every source reference in the brief, in deterministic slot order."""
    refs: list[SourceRef] = []

    def add_list(slot: str, role: str, character: str | None, value: object) -> None:
        if value is None:
            return
        if not isinstance(value, list):
            raise SourceError(str(value), f"{slot} must be a list of paths or links")
        for item in value:
            if item is None or str(item).strip() == "":
                continue
            refs.append(SourceRef(slot=slot, role=role, character=character, origin=str(item)))

    def add_single(slot: str, role: str, character: str | None, value: object) -> None:
        if value is None or str(value).strip() == "":
            return
        refs.append(SourceRef(slot=slot, role=role, character=character, origin=str(value)))

    look = brief.get("look") or {}
    add_list("look.reference_files", "style_ref", None, look.get("reference_files"))

    characters = brief.get("characters") or []
    if isinstance(characters, list):
        for character in characters:
            if not isinstance(character, dict):
                continue
            name = character.get("name")
            add_list(
                "characters[].reference_files", "character_ref", name, character.get("reference_files")
            )
            add_single(
                "characters[].voice_sample", "character_voice", name, character.get("voice_sample")
            )

    narration = brief.get("words", {}).get("narration") if isinstance(brief.get("words"), dict) else None
    if isinstance(narration, dict):
        add_single(
            "words.narration.voice_sample",
            "narration_voice",
            None,
            narration.get("voice_sample"),
        )

    music = brief.get("sound", {}).get("music") if isinstance(brief.get("sound"), dict) else None
    if isinstance(music, dict):
        add_single(
            "sound.music.reference_audio", "music_ref", None, music.get("reference_audio")
        )

    return refs


def _sniff_magic(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image"
    if data.startswith(b"\xff\xd8\xff"):
        return "image"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image"
    if data[:2] == b"BM":
        return "image"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio"
    if data[:4] == b"RIFF" and data[8:12] == b"AVI ":
        return "video"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio"
    if data.startswith(b"OggS") or data.startswith(b"fLaC"):
        return "audio"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video"
    return None


def detect_kind(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower().lstrip(".")
    kind = KIND_BY_EXT.get(suffix)
    if kind is not None:
        return kind
    sniffed = _sniff_magic(data)
    if sniffed is not None:
        return sniffed
    raise SourceError(filename, f"unsupported type: {('.' + suffix) if suffix else 'no extension'}")


def _safe_stem(name: str) -> str:
    stem = Path(name).stem.lower()
    stem = _SAFE_STEM_RE.sub("-", stem).strip("-._")
    return stem or "source"


def default_fetch(url: str, timeout: float = 30) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "minimax-movies/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _load_origin_bytes(
    origin: str,
    movie_dir: Path,
    fetch: Callable[[str, float], bytes],
) -> tuple[bytes, str, str]:
    """Return (data, filename_hint, ext) for a local path or http(s) URL."""
    kind = validate_origin(origin)
    if kind == "url":
        try:
            data = fetch(origin, 30)
        except Exception as exc:
            raise SourceError(origin, f"download failed: {exc}") from exc
        name = Path(urllib.parse.urlparse(origin).path).name or "download"
        if not Path(name).suffix:
            name = name + ".bin"
        return data, name, Path(name).suffix.lower()
    path = Path(origin)
    if not path.is_file():
        alt = movie_dir / origin
        if alt.is_file():
            path = alt
        else:
            raise SourceError(origin, f"local file not found: {origin}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SourceError(origin, f"local file unreadable: {exc}") from exc
    return data, path.name, path.suffix.lower()


def _read_manifest(path: Path) -> dict:
    if not path.is_file():
        return {"schema_version": 1, "movie": None, "sources": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 1, "movie": None, "sources": []}
    if not isinstance(data, dict):
        return {"schema_version": 1, "movie": None, "sources": []}
    data.setdefault("sources", [])
    return data


def _write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


def _next_id(existing_ids: set[str]) -> str:
    highest = 0
    for sid in existing_ids:
        match = re.match(r"^src-(\d+)$", str(sid))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"src-{highest + 1:03d}"


def ingest(movie_dir: str | Path, fetch: Callable[[str, float], bytes] | None = None) -> list[dict]:
    """Ingest every source reference in ``movie_dir/brief.yaml``; return manifest entries."""
    movie = Path(movie_dir)
    brief_path = movie / "brief.yaml"
    brief = load_brief(brief_path)
    fetch = fetch or default_fetch

    refs = collect_source_refs(brief)
    manifest_path = movie / MANIFEST_RELPATH
    manifest = _read_manifest(manifest_path)
    previous = {str(e.get("origin")): e for e in manifest["sources"] if isinstance(e, dict)}
    known_ids = {str(e.get("id")) for e in manifest["sources"] if isinstance(e, dict)}

    entries: list[dict] = []
    seen_origins: set[str] = set()
    for ref in refs:
        origin = ref.origin
        if origin in seen_origins:
            # duplicate origin referenced twice: keep one entry with the first role
            continue
        seen_origins.add(origin)
        prev = previous.get(origin)

        # keep dropped sources dropped on re-run
        if prev is not None and prev.get("status") == "dropped":
            entries.append(prev)
            continue

        entry_id = prev.get("id") if prev is not None and prev.get("id") else _next_id(known_ids)
        known_ids.add(entry_id)

        # already ingested and unchanged: keep without re-copying / re-downloading
        if prev is not None and prev.get("status") == "ingested":
            local_rel = prev.get("local")
            local_file = movie / local_rel if local_rel else None
            if local_file is not None and local_file.is_file():
                try:
                    origin_kind = validate_origin(origin)
                except SourceError:
                    origin_kind = "local"
                if origin_kind == "url":
                    if local_file.read_bytes():
                        entries.append(prev)
                        continue
                else:
                    src_path = Path(origin)
                    if not src_path.is_file():
                        alt = movie / origin
                        src_path = alt if alt.is_file() else None
                    if src_path is not None:
                        try:
                            current = src_path.read_bytes()
                        except OSError:
                            current = b""
                        if hashlib.sha256(current).hexdigest() == prev.get("sha256"):
                            entries.append(prev)
                            continue

        try:
            validate_origin(origin)  # surface scheme errors as unresolved before loading
            data, filename_hint, _ext = _load_origin_bytes(origin, movie, fetch)
            kind_of = detect_kind(filename_hint, data)
            sha = hashlib.sha256(data).hexdigest()
            suffix = Path(filename_hint).suffix.lower() or ".bin"
            local_rel = f"sources/{entry_id}-{_safe_stem(filename_hint)}{suffix}"
            local_path = movie / local_rel
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(data)
            note = None
            if len(data) > LARGE_THRESHOLD_BYTES:
                note = "large: over 50 MB"
            entry = {
                "id": entry_id,
                "role": ref.role,
                "character": ref.character,
                "origin": origin,
                "local": local_rel,
                "kind": kind_of,
                "sha256": sha,
                "size_bytes": len(data),
                "status": "ingested",
                "reason": None,
                "note": note,
            }
        except SourceError as exc:
            entry = {
                "id": entry_id,
                "role": ref.role,
                "character": ref.character,
                "origin": origin,
                "local": None,
                "kind": None,
                "sha256": None,
                "size_bytes": None,
                "status": "unresolved",
                "reason": exc.reason,
                "note": None,
            }
        entries.append(entry)

    manifest["schema_version"] = 1
    manifest["movie"] = (brief.get("movie") or {}).get("slug")
    manifest["sources"] = entries
    _write_manifest(manifest_path, manifest)

    brief["sources"] = entries
    write_brief(brief_path, brief)
    return entries


def drop_source(movie_dir: str | Path, source_id: str) -> dict:
    """Mark a source explicitly dropped so it no longer blocks the brief gate."""
    movie = Path(movie_dir)
    brief_path = movie / "brief.yaml"
    brief = load_brief(brief_path)
    entries = brief.get("sources") or []
    target = None
    for entry in entries:
        if isinstance(entry, dict) and str(entry.get("id")) == str(source_id):
            target = entry
            break
    if target is None:
        raise SourceError(source_id, "unknown source id")
    target["status"] = "dropped"
    target["reason"] = "dropped by user"
    brief["sources"] = entries
    write_brief(brief_path, brief)

    manifest_path = movie / MANIFEST_RELPATH
    if manifest_path.is_file():
        manifest = _read_manifest(manifest_path)
        for entry in manifest.get("sources", []):
            if isinstance(entry, dict) and str(entry.get("id")) == str(source_id):
                entry["status"] = "dropped"
                entry["reason"] = "dropped by user"
        _write_manifest(manifest_path, manifest)
    return target
