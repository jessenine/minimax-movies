"""Overflow router policy and storyboard overflow/fallback wiring (e07s01 t02)."""

from __future__ import annotations

import copy
import json

import pytest

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.router import queue_depth, route, route_for_config
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml
from minimax_movies.storyboard.stills import run_storyboard
from tests.conftest import FakeComfyServer
from tests.storyboard.conftest import EXAMPLE, image_object_info


def _movie(tmp_path, name="movie"):
    movie = tmp_path / name
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    return movie


def _manifest(movie):
    return json.loads((movie / "storyboard" / "manifest.json").read_text(encoding="utf-8"))


def _prompt_text_and_seed(graph: dict) -> tuple[str, int]:
    prompt = None
    seed = None
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs") or {}
        if node.get("class_type") == "CLIPTextEncode" and "text" in inputs:
            prompt = inputs["text"]
        if "noise_seed" in inputs:
            seed = inputs["noise_seed"]
        if "seed" in inputs and seed is None:
            seed = inputs["seed"]
    return prompt, seed


def test_still_stays_on_primary_when_queue_is_not_deeper_than_threshold():
    assert route("keyframe_still", 0, True) == "cruisah"
    assert route("keyframe_still", 1, True) == "cruisah"
    assert route("keyframe_still", 2, True) == "cruisah"


def test_still_overflows_only_when_queue_deeper_than_threshold_and_jix_reachable():
    assert route("keyframe_still", 3, True) == "jix-omen"
    assert route("keyframe_still", 5, False) == "cruisah"


def test_never_overflow_for_video_music_or_qa_jobs():
    for kind in ("h3_shot", "video_shot", "image_to_video", "music", "qa"):
        assert route(kind, 10, True) == "cruisah", kind


def test_sleeping_jix_omen_is_never_required_for_overflow():
    assert route("keyframe_still", 100, False) == "cruisah"


def test_route_for_config_uses_policy_threshold_and_names():
    cfg = load_workers_config()
    assert route_for_config(cfg, "keyframe_still", 2, True) == "cruisah"
    assert route_for_config(cfg, "keyframe_still", 3, True) == "jix-omen"
    policy = dict(cfg.worker_policy)
    policy["overflow_queue_depth"] = 7
    from dataclasses import replace

    slow = replace(cfg, worker_policy=policy)
    assert route_for_config(slow, "keyframe_still", 7, True) == "cruisah"
    assert route_for_config(slow, "keyframe_still", 8, True) == "jix-omen"


def test_queue_depth_counts_running_and_pending():
    class _Client:
        def __init__(self, payload):
            self.payload = payload

        def queue(self):
            return self.payload

    assert queue_depth(_Client({"queue_running": [], "queue_pending": []})) == 0
    assert queue_depth(_Client({"queue_running": [1, 2], "queue_pending": [1, 2, 3]})) == 5
    assert queue_depth(_Client({})) == 0


def _start_fake(object_info=None):
    server = FakeComfyServer()
    if object_info is not None:
        server.object_info = object_info
    server.start()
    return server


def test_storyboard_overflows_stills_to_jix_omen_and_records_worker(tmp_path):
    cfg = load_workers_config()
    primary = _start_fake(image_object_info())
    overflow = _start_fake(image_object_info())
    try:
        primary.queue_running_count = 2
        primary.queue_pending_count = 1  # depth 3 > threshold 2
        primary_client = ComfyClient(primary.base_url, timeout=5, retry=0)
        overflow_client = ComfyClient(overflow.base_url, timeout=5, retry=0)
        movie = _movie(tmp_path)
        manifest = run_storyboard(movie, primary_client, cfg, overflow_client=overflow_client)
        assert manifest["workflow_worker"] == "cruisah"
        for entry in manifest["shots"]:
            assert entry["status"] == "complete"
            assert entry["worker"] == "jix-omen"
            assert not entry.get("fallback")
        assert len(overflow.prompt_graphs) == 4
        assert primary.prompt_graphs == []
    finally:
        primary.stop()
        overflow.stop()


def test_overflow_does_not_change_prompt_or_seed(tmp_path):
    cfg = load_workers_config()
    primary_only = _start_fake(image_object_info())
    overflow_primary = _start_fake(image_object_info())
    overflow_worker = _start_fake(image_object_info())
    try:
        base_movie = _movie(tmp_path, "base")
        run_storyboard(
            base_movie, ComfyClient(primary_only.base_url, timeout=5, retry=0), cfg
        )
        base_manifest = _manifest(base_movie)
        base_graphs = [_prompt_text_and_seed(g) for g in primary_only.prompt_graphs]

        overflow_primary.queue_running_count = 3
        overflow_movie = _movie(tmp_path, "overflow")
        manifest = run_storyboard(
            overflow_movie,
            ComfyClient(overflow_primary.base_url, timeout=5, retry=0),
            cfg,
            overflow_client=ComfyClient(overflow_worker.base_url, timeout=5, retry=0),
        )
        assert [e["worker"] for e in manifest["shots"]] == ["jix-omen"] * 4
        overflow_graphs = [_prompt_text_and_seed(g) for g in overflow_worker.prompt_graphs]
        assert overflow_graphs == base_graphs
        assert [e["seed"] for e in manifest["shots"]] == [e["seed"] for e in base_manifest["shots"]]
    finally:
        primary_only.stop()
        overflow_primary.stop()
        overflow_worker.stop()


def test_jix_omen_submit_failure_falls_back_to_cruisah_and_records_it(tmp_path):
    cfg = load_workers_config()
    primary = _start_fake(image_object_info())
    overflow = _start_fake(image_object_info())
    try:
        primary.queue_running_count = 3
        overflow.prompt_error_status = 500
        movie = _movie(tmp_path)
        manifest = run_storyboard(
            movie,
            ComfyClient(primary.base_url, timeout=5, retry=0),
            cfg,
            overflow_client=ComfyClient(overflow.base_url, timeout=5, retry=0),
        )
        for entry in manifest["shots"]:
            assert entry["status"] == "complete"
            assert entry["worker"] == "cruisah"
            fallback = entry.get("fallback")
            assert fallback is not None
            assert fallback["from"] == "jix-omen"
            assert fallback["to"] == "cruisah"
            assert fallback["reason"]
        assert len(primary.prompt_graphs) == 4
        assert all(e.get("requested_worker") == "jix-omen" for e in manifest["shots"])
    finally:
        primary.stop()
        overflow.stop()


def test_storyboard_cli_accepts_overflow_url(tmp_path, capsys):
    from minimax_movies.cli import main

    primary = _start_fake(image_object_info())
    overflow = _start_fake(image_object_info())
    try:
        primary.queue_running_count = 3
        movie = _movie(tmp_path)
        code = main(
            [
                "storyboard",
                str(movie),
                "--url",
                primary.base_url,
                "--overflow-url",
                overflow.base_url,
            ]
        )
        out, err = capsys.readouterr()
        assert code == 0, out + err
        manifest = _manifest(movie)
        assert [e["worker"] for e in manifest["shots"]] == ["jix-omen"] * 4
    finally:
        primary.stop()
        overflow.stop()
