"""MiniMax Music 3 graph and music generation round trip (e06s02 t01)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from minimax_movies.audio.music import build_music_graph, run_music
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CapabilityError
from tests.audio.conftest import FakeAudioFfmpeg, make_movie, music_capability, write_sources


def _by_class(graph):
    grouped = {}
    for node in graph.values():
        grouped.setdefault(node["class_type"], []).append(node)
    return grouped


def test_build_music_graph_encodes_caption_lyrics_seed_duration(tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=True, duration_seconds=20)
    graph = build_music_graph(brief, music_capability())
    grouped = _by_class(graph)
    assert set(grouped) == {
        "UNETLoader",
        "CLIPLoader",
        "VAELoader",
        "MiniMaxMusic3TextEncode",
        "ConditioningZeroOut",
        "EmptyMiniMaxMusic3LatentAudio",
        "KSampler",
        "VAEDecodeAudio",
        "SaveAudio",
    }
    unet = grouped["UNETLoader"][0]["inputs"]
    assert unet["unet_name"] == "minimax_music3_dit_fp16.safetensors"
    clip = grouped["CLIPLoader"][0]["inputs"]
    assert clip["clip_name"] == "minimax_music3_text_encoder_pruned_int8_convrot.safetensors"
    assert clip["type"] == "minimax"
    vae = grouped["VAELoader"][0]["inputs"]
    assert vae["vae_name"] == "minimax_music3_dav.safetensors"

    encode = grouped["MiniMaxMusic3TextEncode"][0]["inputs"]
    music = brief["sound"]["music"]
    assert music["genre"] in encode["caption"] and music["mood"] in encode["caption"]
    assert encode["lyrics"] == ""
    assert encode["seed"] == brief["render"]["seed"]
    assert encode["max_duration"] == pytest.approx(20.0)
    assert encode["cfg_scale"] == pytest.approx(1.7)
    assert encode["top_k"] == 50
    assert encode["clip"] == ["2", 0]

    zero = grouped["ConditioningZeroOut"][0]["inputs"]
    assert zero["conditioning"] == ["4", 0]
    latent = grouped["EmptyMiniMaxMusic3LatentAudio"][0]["inputs"]
    assert latent["seconds"] == pytest.approx(20.0)
    assert latent["batch_size"] == 1

    sampler = grouped["KSampler"][0]["inputs"]
    assert sampler["model"] == ["1", 0]
    assert sampler["positive"] == ["4", 0]
    assert sampler["negative"] == ["5", 0]
    assert sampler["latent_image"] == ["6", 0]
    assert sampler["seed"] == brief["render"]["seed"]
    assert sampler["steps"] == 30
    assert sampler["cfg"] == pytest.approx(1.7)
    assert sampler["sampler_name"] == "euler"
    assert sampler["scheduler"] == "simple"
    assert sampler["denoise"] == 1.0

    decode = grouped["VAEDecodeAudio"][0]["inputs"]
    assert decode["samples"] == ["7", 0]
    assert decode["vae"] == ["3", 0]
    save = grouped["SaveAudio"][0]["inputs"]
    assert save["audio"] == ["8", 0]
    assert save["filename_prefix"] == "audio/music"


def test_build_music_graph_missing_music_node_raises(tmp_path):
    movie, plan, brief = make_movie(tmp_path, capabilities=None)
    cap = music_capability()
    cap["nodes_present"]["MiniMaxMusic3TextEncode"] = False
    with pytest.raises(CapabilityError) as exc:
        build_music_graph(brief, cap)
    assert exc.value.node == "MiniMaxMusic3TextEncode"
    assert "MiniMaxMusic3TextEncode" in str(exc.value)

    cap2 = music_capability()
    cap2["nodes_present"]["EmptyMiniMaxMusic3LatentAudio"] = False
    with pytest.raises(CapabilityError) as exc2:
        build_music_graph(brief, cap2)
    assert exc2.value.node == "EmptyMiniMaxMusic3LatentAudio"


def test_build_music_graph_missing_music_models_fails_loudly(tmp_path):
    movie, plan, brief = make_movie(tmp_path, capabilities=None)
    cap = music_capability(music_models=False)  # nodes present but model files absent
    with pytest.raises(CapabilityError) as exc:
        build_music_graph(brief, cap)
    err = exc.value
    assert err.field == "unet_name"
    message = str(err)
    assert "music 3" in message.lower() or "music3" in message.lower()
    assert "unet_name" in message


def test_run_music_fake_worker_writes_wav_and_manifest(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=True, duration_seconds=30, capabilities=music_capability())
    fake_comfy.object_info = {}
    ff = FakeAudioFfmpeg(b"RIFF-live-like-wav-bytes")
    cfg = load_workers_config()
    manifest = run_music(
        movie, ComfyClient(fake_comfy.base_url), cfg, run_ffmpeg=ff
    )
    wav = movie / "audio" / "music.wav"
    assert wav.is_file() and wav.read_bytes() == b"RIFF-live-like-wav-bytes"
    assert fake_comfy.prompt_graphs
    encode = [
        n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "MiniMaxMusic3TextEncode"
    ][0]["inputs"]
    music = brief["sound"]["music"]
    assert music["genre"] in encode["caption"] and music["mood"] in encode["caption"]
    assert encode["lyrics"] == ""
    assert encode["seed"] == brief["render"]["seed"]
    assert encode["max_duration"] == pytest.approx(30.0)
    assert ff.calls and "-c:a" in ff.calls[0] and "pcm_s16le" in ff.calls[0]
    assert str(wav) == ff.calls[0][-1]

    saved = json.loads((movie / "audio" / "music.json").read_text(encoding="utf-8"))
    assert saved["schema_version"] == 1
    assert saved["enabled"] is True
    assert saved["status"] == "done"
    assert saved["worker"] == "cruisah"
    assert saved["prompt_id"] == "pid-audio-1"
    assert saved["seed"] == brief["render"]["seed"]
    assert saved["duration_seconds"] == pytest.approx(30.0)
    assert music["genre"] in saved["caption"] and music["mood"] in saved["caption"]
    assert saved["lyrics"] == ""
    assert saved["lyrics_derived"] is False
    assert saved["lyrics_source"] == "instrumental"
    assert saved["file"] == "audio/music.wav"
    assert saved["digest"] == hashlib.sha256(wav.read_bytes()).hexdigest()
    assert saved["reference_sources"] == []
    assert saved["ffmpeg_args"] and isinstance(saved["ffmpeg_args"][0], list)
    assert saved["ffmpeg_args"][0][0] == "ffmpeg"


def test_music_disabled_is_clean_noop(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(tmp_path, music_enabled=False)
    cfg = load_workers_config()
    manifest = run_music(movie, ComfyClient(fake_comfy.base_url), cfg)
    assert fake_comfy.prompt_attempts == 0
    assert fake_comfy.prompt_graphs == []
    assert not (movie / "audio" / "music.wav").exists()
    saved = json.loads((movie / "audio" / "music.json").read_text(encoding="utf-8"))
    assert saved["enabled"] is False
    assert saved["status"] == "disabled"
    assert saved["submitted"] is False
    assert manifest["status"] == "disabled"


def test_music_reference_audio_added_to_caption_and_source_id_recorded(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=True, capabilities=music_capability())
    write_sources(
        movie,
        [{"id": "src-001", "name": "chamber_ref.wav", "role": "music_ref", "origin": "refs/chamber_ref.wav"}],
    )
    brief_path = movie / "brief.yaml"
    brief["sound"]["music"]["reference_audio"] = "refs/chamber_ref.wav"
    from minimax_movies.brief import write_brief

    write_brief(brief_path, brief)
    ff = FakeAudioFfmpeg()
    cfg = load_workers_config()
    manifest = run_music(movie, ComfyClient(fake_comfy.base_url), cfg, run_ffmpeg=ff)
    encode = [
        n for n in fake_comfy.prompt_graphs[0].values() if n["class_type"] == "MiniMaxMusic3TextEncode"
    ][0]["inputs"]
    assert "refs/chamber_ref.wav" in encode["caption"]
    assert manifest["reference_sources"] == [
        {
            "id": "src-001",
            "role": "music_ref",
            "local": "sources/src-001-chamber_ref.wav",
            "origin": "refs/chamber_ref.wav",
        }
    ]
    assert manifest["reference_audio_description"] == "refs/chamber_ref.wav"


def test_run_music_skips_unchanged_and_force_rerenders(fake_comfy, tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=True, capabilities=music_capability())
    ff = FakeAudioFfmpeg()
    cfg = load_workers_config()
    client = ComfyClient(fake_comfy.base_url)
    run_music(movie, client, cfg, run_ffmpeg=ff)
    assert fake_comfy.prompt_attempts == 1
    run_music(movie, client, cfg, run_ffmpeg=ff)
    assert fake_comfy.prompt_attempts == 1  # unchanged → skipped
    run_music(movie, client, cfg, run_ffmpeg=ff, force=True)
    assert fake_comfy.prompt_attempts == 2


def test_build_music_graph_supports_60_second_bed(tmp_path):
    movie, plan, brief = make_movie(tmp_path, instrumental=True, duration_seconds=60)
    graph = build_music_graph(brief, music_capability())
    grouped = _by_class(graph)
    latent = grouped["EmptyMiniMaxMusic3LatentAudio"][0]["inputs"]
    assert latent["seconds"] == pytest.approx(60.0)
