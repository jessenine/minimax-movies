"""Storyboard continuity-lock preflight and sequence QA integration (e18s01/e18s02)."""

from __future__ import annotations

import hashlib
import json

import pytest

from minimax_movies.brief import load_brief
from minimax_movies.characters.reference import PACKAGE_RELPATH
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import CharacterLockError, QaError
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan
from minimax_movies.qa.sequence import REPORT_RELPATH
from minimax_movies.storyboard.stills import build_still_prompt, run_storyboard
from tests.conftest import tiny_png
from tests.storyboard.conftest import EXAMPLE, image_object_info


def _add_ready_sources(movie_dir):
    sources = movie_dir / "sources"
    sources.mkdir(exist_ok=True)
    entries = []
    for index, view in enumerate(("front", "side"), 1):
        data = tiny_png(32, 18, (index * 60, index * 40, 120))
        rel = f"sources/src-00{index}-pip-{view}.png"
        (movie_dir / rel).write_bytes(data)
        entries.append(
            {
                "id": f"src-00{index}",
                "role": "character_ref",
                "character": "Pip",
                "origin": rel,
                "local": rel,
                "kind": "image",
                "status": "ingested",
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
            }
        )
    (sources / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "movie": "tiny-robot-mars", "sources": entries}),
        encoding="utf-8",
    )


def _judge_pass(images, prompt):
    start = prompt.index("INPUT JSON:\n") + len("INPUT JSON:\n")
    end = prompt.index("\n\nReply with STRICT JSON")
    data = json.loads(prompt[start:end])
    checks = [
        {"requirement": req, "result": "pass", "evidence": "visible"}
        for req in data["requirements"]
    ]
    return json.dumps({"from": data["from"], "to": data["to"], "checks": checks}), "fake"


def _judge_fail(images, prompt):
    start = prompt.index("INPUT JSON:\n") + len("INPUT JSON:\n")
    end = prompt.index("\n\nReply with STRICT JSON")
    data = json.loads(prompt[start:end])
    checks = [
        {
            "requirement": req,
            "result": "fail" if index == 0 else "pass",
            "evidence": "duplicate Pip" if index == 0 else "ok",
        }
        for index, req in enumerate(data["requirements"])
    ]
    return json.dumps({"from": data["from"], "to": data["to"], "checks": checks}), "fake"


def test_continuity_lock_refuses_render_before_package_is_ready(fake_comfy, movie_dir):
    fake_comfy.object_info = image_object_info(with_reference_nodes=False)
    cfg = load_workers_config()
    with pytest.raises(CharacterLockError) as exc:
        run_storyboard(
            movie_dir,
            ComfyClient(fake_comfy.base_url),
            cfg,
            continuity_lock=True,
            force=True,
        )
    assert "character reference lock not ready" in str(exc.value)
    assert "missing reference views" in str(exc.value)
    assert fake_comfy.prompt_graphs == []
    assert not (movie_dir / "storyboard" / "manifest.json").exists()
    assert (movie_dir / PACKAGE_RELPATH).is_file()


def test_continuity_lock_renders_with_ready_package_and_passing_sequence_qa(
    fake_comfy, movie_dir
):
    _add_ready_sources(movie_dir)
    fake_comfy.object_info = image_object_info(with_reference_nodes=True)
    cfg = load_workers_config()
    manifest = run_storyboard(
        movie_dir,
        ComfyClient(fake_comfy.base_url),
        cfg,
        continuity_lock=True,
        sequence_judge=_judge_pass,
        force=True,
    )
    assert manifest["character_lock"] == {
        "file": "references/packages.json",
        "ready": True,
        "characters": ["Pip"],
    }
    assert manifest["sequence_qa"]["status"] == "passed"
    assert manifest["sequence_qa"]["pairs"] == 3
    assert manifest["sequence_qa"]["failures"] == []
    assert (movie_dir / REPORT_RELPATH).is_file()
    survey = json.loads((movie_dir / REPORT_RELPATH).read_text(encoding="utf-8"))
    assert survey["status"] == "passed"
    # prompts include the character lock proportions/forbidden anatomy
    first_graph = fake_comfy.prompt_graphs[0]
    texts = [node["inputs"].get("text", "") for node in first_graph.values()]
    assert any("Character proportions:" in text for text in texts)
    assert any("humanoid arms and legs" in text for text in texts)


def test_continuity_lock_sequence_failure_writes_manifest_and_raises(
    fake_comfy, movie_dir
):
    _add_ready_sources(movie_dir)
    fake_comfy.object_info = image_object_info(with_reference_nodes=True)
    cfg = load_workers_config()
    with pytest.raises(QaError) as exc:
        run_storyboard(
            movie_dir,
            ComfyClient(fake_comfy.base_url),
            cfg,
            continuity_lock=True,
            sequence_judge=_judge_fail,
            force=True,
        )
    assert "storyboard sequence QA failed" in str(exc.value)
    manifest = json.loads(
        (movie_dir / "storyboard" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["sequence_qa"]["status"] == "failed"
    assert manifest["sequence_qa"]["failures"]
    assert (movie_dir / REPORT_RELPATH).is_file()


def test_locked_character_fields_enter_still_prompt_and_negative():
    brief = load_brief(EXAMPLE)
    plan = compile_plan(brief, load_question_bank())
    positive, negative = build_still_prompt(plan["shots"][0], brief)
    assert "Character proportions:" in positive
    assert brief["characters"][0]["proportions"] in positive
    assert "humanoid arms and legs" in negative
    assert "more than one copy of Pip" in negative
