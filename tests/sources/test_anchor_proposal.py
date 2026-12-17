"""Propose and record character appearance anchors from reference images (e01s03 t04)."""

import copy
import json
from pathlib import Path

import pytest

from minimax_movies.brief import load_brief, set_path, write_brief
from minimax_movies.errors import QaUnavailable, SourceError
from minimax_movies.sources.anchors import apply_anchors, propose_anchors
from minimax_movies.sources.intake import ingest
from minimax_movies import vision

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload"


def _movie_with_ref(tmp_path):
    refs = tmp_path / "refs"
    refs.mkdir()
    pip = refs / "pip.png"
    pip.write_bytes(PNG_BYTES)
    movie_dir = tmp_path / "movie"
    movie_dir.mkdir()
    b = copy.deepcopy(load_brief(EXAMPLE))
    set_path(b, "characters[0].reference_files", [str(pip)])
    set_path(b, "characters[0].appearance_anchors", [])
    write_brief(movie_dir / "brief.yaml", b)
    ingest(movie_dir)
    return movie_dir


def test_propose_anchors_uses_ingested_reference_images(tmp_path):
    movie = _movie_with_ref(tmp_path)
    seen = {}

    def judge(images, prompt):
        seen["images"] = images
        seen["prompt"] = prompt
        return json.dumps({
            "anchors": ["chipped cream-white shell", "round amber eye lens", "squeaky red wheel"]
        })

    proposal = propose_anchors(movie, "Pip", judge=judge)
    assert proposal.anchors == [
        "chipped cream-white shell",
        "round amber eye lens",
        "squeaky red wheel",
    ]
    assert proposal.backend == "custom"
    assert len(seen["images"]) == 1
    assert Path(seen["images"][0]).is_file()
    assert "Pip" in seen["prompt"]


def test_propose_anchors_parses_bullet_lines(tmp_path):
    movie = _movie_with_ref(tmp_path)

    def judge(images, prompt):
        return "- amber eye lens\n- red wheel\n- cream shell\n"

    proposal = propose_anchors(movie, "Pip", judge=judge)
    assert proposal.anchors == ["amber eye lens", "red wheel", "cream shell"]


def test_apply_anchors_writes_brief_provenance_and_backend_log(tmp_path):
    movie = _movie_with_ref(tmp_path)
    anchors = ["amber eye lens", "red wheel", "cream shell"]

    def judge(images, prompt):
        return json.dumps({"anchors": anchors})

    proposal = propose_anchors(movie, "Pip", judge=judge)
    apply_anchors(movie, "Pip", proposal.anchors, proposal.backend)

    brief = load_brief(movie / "brief.yaml")
    assert brief["characters"][0]["appearance_anchors"] == anchors
    assert brief["provenance"]["characters[0].appearance_anchors"] == "derived-from-reference"
    proposals = json.loads((movie / "sources" / "anchor-proposals.json").read_text(encoding="utf-8"))
    assert proposals["Pip"]["anchors"] == anchors
    assert proposals["Pip"]["backend"] == "custom"


def test_unparseable_judge_reply_raises_qa_unavailable(tmp_path):
    movie = _movie_with_ref(tmp_path)

    def judge(images, prompt):
        return "I am not sure."

    with pytest.raises(QaUnavailable) as exc:
        propose_anchors(movie, "Pip", judge=judge)
    assert exc.value.backends == ["custom"]
    brief = load_brief(movie / "brief.yaml")
    assert brief["characters"][0].get("appearance_anchors") == []


def test_no_reference_images_raises_source_error(tmp_path):
    movie_dir = tmp_path / "movie"
    movie_dir.mkdir()
    write_brief(movie_dir / "brief.yaml", copy.deepcopy(load_brief(EXAMPLE)))
    with pytest.raises(SourceError):
        propose_anchors(movie_dir, "Pip", judge=lambda images, prompt: "[]")


def test_unknown_character_raises_source_error(tmp_path):
    movie = _movie_with_ref(tmp_path)
    with pytest.raises(SourceError):
        propose_anchors(movie, "Nobody", judge=lambda images, prompt: "[]")


# --- vision chain (used by anchors and later QA) ---------------------------------------


def _images(tmp_path, n):
    out = []
    for i in range(n):
        p = tmp_path / f"img{i}.png"
        p.write_bytes(PNG_BYTES)
        out.append(p)
    return out


def test_vision_ask_uses_first_backend_with_at_most_four_images(tmp_path):
    captured = {}

    def transport(url, payload, timeout):
        captured["url"] = url
        captured["payload"] = payload
        return {"choices": [{"message": {"content": "{\"anchors\": [\"a\", \"b\", \"c\"]}", "reasoning_content": "long thoughts"}}]}

    images = _images(tmp_path, 5)
    text, backend = vision.ask(images, "describe", transport=transport)
    assert backend == "local-deepseek-1214"
    assert captured["url"] == "http://192.168.1.200:8000/v1/chat/completions"
    content = captured["payload"]["messages"][0]["content"]
    image_parts = [p for p in content if p.get("type") == "image_url"]
    assert len(image_parts) <= 4
    assert captured["payload"]["max_tokens"] >= 1500
    assert "reasoning_content" not in text


def test_vision_ask_falls_through_to_qwen4_then_raises(tmp_path):
    calls = []

    def transport(url, payload, timeout):
        calls.append(url)
        if "192.168.1.200" in url:
            raise OSError("deepseek lane down")
        return {"choices": [{"message": {"content": "ok"}}], }

    images = _images(tmp_path, 1)
    text, backend = vision.ask(images, "describe", transport=transport)
    assert backend == "local-qwen4"
    assert text == "ok"

    def dead(url, payload, timeout):
        calls.append(url)
        raise OSError("down")

    with pytest.raises(QaUnavailable) as exc:
        vision.ask(images, "describe", transport=dead)
    assert exc.value.backends == ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"]


def test_vision_backends_loaded_from_config_in_order():
    backends = vision.load_vision_backends()
    assert [b["name"] for b in backends] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert backends[0]["model"] == "DeepSeek-V4.1-Flash-1214-EXL3-Spark-TP2"
    assert backends[1]["model"] == "Qwen4-35B-A3B"
    assert backends[2]["model"] == "qwen2.5vl:7b"
    assert all(b.get("max_images_per_request", 4) <= 4 for b in backends)
