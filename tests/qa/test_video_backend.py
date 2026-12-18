"""Pluggable video-capable QA backend interface stays disabled until configured (e14s02)."""

from __future__ import annotations

from pathlib import Path

import pytest

from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import QaUnavailable
from minimax_movies.qa.video_backend import load_video_qa_backends, review_video


def test_default_workers_config_has_video_qa_disabled():
    cfg = load_workers_config()
    assert cfg.video_qa.get("enabled") is False
    assert load_video_qa_backends(cfg) == []


def test_video_qa_validation_and_enabled_backend():
    config = {
        "video_qa": {
            "enabled": True,
            "backends": [
                {
                    "name": "remote-video",
                    "kind": "openai-compatible-video",
                    "url": "https://video.example/v1/",
                    "model": "video-reviewer",
                    "api_key_env": "VIDEO_QA_KEY",
                    "timeout_seconds": 120,
                }
            ],
        }
    }
    backends = load_video_qa_backends(config)
    assert len(backends) == 1
    assert backends[0]["url"] == "https://video.example/v1"
    assert backends[0]["timeout_seconds"] == 120.0

    bad = {
        "video_qa": {
            "enabled": True,
            "backends": [{"name": "x", "kind": "openai-compatible-video", "url": "http://x", "model": "m"}],
        }
    }
    with pytest.raises(ValueError) as exc:
        load_video_qa_backends(bad)
    assert "api_key_env" in str(exc.value)

    bad_kind = {
        "video_qa": {
            "enabled": True,
            "backends": [{"name": "x", "kind": "comfyui", "url": "http://x", "model": "m", "api_key_env": "K"}],
        }
    }
    with pytest.raises(ValueError) as exc:
        load_video_qa_backends(bad_kind)
    assert "kind" in str(exc.value)


def test_review_video_disabled_raises_and_configured_backend_sends_video_url(tmp_path, monkeypatch):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"fake-mp4")
    with pytest.raises(QaUnavailable) as exc:
        review_video(video, "prompt", backends=[])
    assert "no video-capable" in str(exc.value).lower()

    config = {
        "video_qa": {
            "enabled": True,
            "backends": [
                {
                    "name": "remote-video",
                    "kind": "openai-compatible-video",
                    "url": "https://video.example/v1",
                    "model": "video-reviewer",
                    "api_key_env": "VIDEO_QA_KEY",
                    "timeout_seconds": 30,
                }
            ],
        }
    }
    backends = load_video_qa_backends(config)
    calls = []

    def transport(url, payload, headers, timeout):
        calls.append((url, payload, headers, timeout))
        return {"choices": [{"message": {"content": "video looks right"}}]}

    monkeypatch.setenv("VIDEO_QA_KEY", "test-key")
    content, name = review_video(video, "review this", backends=backends, transport=transport)
    assert content == "video looks right"
    assert name == "remote-video"
    assert calls[0][0] == "https://video.example/v1/chat/completions"
    assert calls[0][2]["Authorization"] == "Bearer test-key"
    content_parts = calls[0][1]["messages"][0]["content"]
    assert content_parts[0] == {"type": "text", "text": "review this"}
    assert content_parts[1]["type"] == "video_url"
    assert content_parts[1]["video_url"]["url"].startswith("data:video/mp4;base64,")

    monkeypatch.delenv("VIDEO_QA_KEY")
    with pytest.raises(QaUnavailable) as exc:
        review_video(video, "review this", backends=backends, transport=transport)
    assert "VIDEO_QA_KEY" in str(exc.value)
