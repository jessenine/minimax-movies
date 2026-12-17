"""Deterministic lyric drafting when a song is requested (e06s02 t02)."""

from __future__ import annotations

import json

from minimax_movies.audio.lyrics import derive_lyrics, draft_chorus
from minimax_movies.audio.music import run_music
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from tests.audio.conftest import FakeAudioFfmpeg, make_movie, music_capability


def test_draft_chorus_is_deterministic_from_title_and_logline():
    title = "The Last Garden"
    logline = "A tiny robot waters one last sprout on Mars and a leaf opens toward the sun."
    first = draft_chorus(title, logline)
    second = draft_chorus(title, logline)
    assert first == second
    assert first.startswith("[Chorus]")
    assert "The Last Garden" in first
    assert "A tiny robot waters" in first
    assert len(first) < 500
    other = draft_chorus(title, "A different story about a lighthouse keeper.")
    assert other != first
    assert "lighthouse keeper" in other


def test_derive_lyrics_uses_provided_lyrics():
    brief = {
        "movie": {"title": "The Last Garden", "logline": "logline"},
        "sound": {"music": {"instrumental": False, "lyrics": "La la, one more seed"}},
    }
    result = derive_lyrics(brief)
    assert result["text"] == "La la, one more seed"
    assert result["derived"] is False
    assert result["source"] == "provided"


def test_instrumental_true_with_null_lyrics_is_empty():
    brief = {
        "movie": {"title": "The Last Garden", "logline": "logline"},
        "sound": {"music": {"instrumental": True, "lyrics": None}},
    }
    result = derive_lyrics(brief)
    assert result["text"] == ""
    assert result["derived"] is False
    assert result["source"] == "instrumental"


def test_instrumental_false_null_lyrics_drafts_chorus_in_manifest(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=False, lyrics=None, capabilities=music_capability())
    ff = FakeAudioFfmpeg()
    cfg = load_workers_config()
    manifest = run_music(movie, ComfyClient(fake_comfy.base_url), cfg, run_ffmpeg=ff)
    assert manifest["lyrics_derived"] is True
    assert manifest["lyrics_source"] == "derived"
    assert manifest["lyrics"].startswith("[Chorus]")
    assert "The Last Garden" in manifest["lyrics"]
    encode = [
        n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "MiniMaxMusic3TextEncode"
    ][0]["inputs"]
    assert encode["lyrics"] == manifest["lyrics"]
    saved = json.loads((movie / "audio" / "music.json").read_text(encoding="utf-8"))
    assert saved["lyrics_derived"] is True
    assert saved["lyrics_source"] == "derived"
    assert saved["lyrics"] == manifest["lyrics"]


def test_instrumental_false_with_provided_lyrics_not_derived(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(
        tmp_path, instrumental=False, lyrics="[Verse]\nOne more seed, one more dawn",
        capabilities=music_capability(),
    )
    ff = FakeAudioFfmpeg()
    cfg = load_workers_config()
    manifest = run_music(movie, ComfyClient(fake_comfy.base_url), cfg, run_ffmpeg=ff)
    assert manifest["lyrics_derived"] is False
    assert manifest["lyrics_source"] == "provided"
    assert manifest["lyrics"].startswith("[Verse]")
    encode = [
        n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "MiniMaxMusic3TextEncode"
    ][0]["inputs"]
    assert encode["lyrics"] == "[Verse]\nOne more seed, one more dawn"
