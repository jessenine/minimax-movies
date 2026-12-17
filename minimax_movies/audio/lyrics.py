"""Deterministic lyric drafting for songs when words.music.instrumental is false."""

from __future__ import annotations

import re
from typing import Any


def draft_chorus(title: str, logline: str) -> str:
    """Short deterministic chorus derived from movie.title and movie.logline."""
    clean_title = " ".join(str(title or "Untitled").split()) or "Untitled"
    clean_logline = " ".join(str(logline or "").split())
    first_sentence = re.split(r"(?<=[.!?])\s+", clean_logline)[0] if clean_logline else ""
    clause_words = first_sentence.rstrip(".!?").split()[:10]
    clause = " ".join(clause_words) or "we hold the light and carry on"
    return (
        "[Chorus]\n"
        f"{clean_title}, {clean_title}, the long night through\n"
        f"{clause}\n"
        f"{clean_title}, {clean_title}, I'm here with you\n"
        "(hold on, hold on, the morning comes)"
    )


def derive_lyrics(brief: dict[str, Any]) -> dict[str, Any]:
    """Return {text, derived, source} for sound.music lyrics."""
    music = (brief.get("sound") or {}).get("music") or {}
    lyrics = music.get("lyrics")
    if lyrics is not None and str(lyrics).strip():
        return {"text": str(lyrics), "derived": False, "source": "provided"}
    if bool(music.get("instrumental", True)):
        return {"text": "", "derived": False, "source": "instrumental"}
    movie = brief.get("movie") or {}
    text = draft_chorus(movie.get("title"), movie.get("logline"))
    return {"text": text, "derived": True, "source": "derived"}
