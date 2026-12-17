"""Bounded retry policy, seed derivation and shot.json QA records (e05s02 t03)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.cli import main
from minimax_movies.comfy.client import ComfyClient
from minimax_movies.comfy.workers import load_workers_config
from minimax_movies.errors import QaError, QaUnavailable
from minimax_movies.qa import vision as qa_vision
from minimax_movies.qa.retry import (
    max_takes,
    record_retry_result,
    run_with_retries,
    seed_for_take,
)
from minimax_movies.shoot import clip_probe as clip_probe_mod
from minimax_movies.shoot.runner import run_shots
from tests.conftest import tiny_png
from tests.shoot.conftest import capability_snapshot


def test_quality_mode_budgets():
    assert max_takes("draft") == 1
    assert max_takes("polished") == 3
    with pytest.raises(QaError):
        max_takes("cinematic")


def test_seed_for_take_moves_by_thousand_on_retry():
    assert seed_for_take(1234, 1) == 1234
    assert seed_for_take(1234, 2) == 2234
    assert seed_for_take(1234, 3) == 3234


def _take_result(verdict: str, prompt_id: str = "p", reason: str = "r", backend: str | None = "local-deepseek-1214", attempted=None, errors=None):
    return {
        "prompt_id": prompt_id,
        "verdict": verdict,
        "reason": reason,
        "backend": backend,
        "errors": errors or [],
        "attempted_backends": attempted or ([backend] if backend else []),
        "contact_sheet": "shots/s01/qa-contact-sheet.png",
        "frames": ["shots/s01/qa-contact-sheet.png"],
    }


def test_draft_pass_takes_one_take():
    calls = []

    def run_take(take, seed):
        calls.append((take, seed))
        return _take_result("pass", prompt_id="p1")

    result = run_with_retries(quality_mode="draft", base_seed=1234, run_take=run_take)
    assert result["status"] == "passed"
    assert calls == [(1, 1234)]
    assert len(result["takes"]) == 1
    assert result["takes"][0]["seed"] == 1234
    assert result["takes"][0]["verdict"] == "pass"


def test_draft_fail_does_not_retry():
    calls = []

    def run_take(take, seed):
        calls.append((take, seed))
        return _take_result("fail", prompt_id="p1")

    result = run_with_retries(quality_mode="draft", base_seed=1234, run_take=run_take)
    assert result["status"] == "qa_failed"
    assert calls == [(1, 1234)]
    assert len(result["takes"]) == 1
    assert result["takes"][0]["verdict"] == "fail"


def test_polished_retries_with_next_seed_until_pass():
    calls = []
    verdicts = ["fail", "pass"]

    def run_take(take, seed):
        calls.append((take, seed))
        return _take_result(verdicts[take - 1], prompt_id=f"p{take}")

    result = run_with_retries(quality_mode="polished", base_seed=1234, run_take=run_take)
    assert result["status"] == "passed"
    assert calls == [(1, 1234), (2, 2234)]
    takes = result["takes"]
    assert [t["take"] for t in takes] == [1, 2]
    assert [t["seed"] for t in takes] == [1234, 2234]
    assert [t["verdict"] for t in takes] == ["fail", "pass"]
    assert [t["prompt_id"] for t in takes] == ["p1", "p2"]


def test_polished_exhausts_three_takes():
    calls = []

    def run_take(take, seed):
        calls.append((take, seed))
        return _take_result("fail", prompt_id=f"p{take}")

    result = run_with_retries(quality_mode="polished", base_seed=1234, run_take=run_take)
    assert result["status"] == "qa_failed"
    assert calls == [(1, 1234), (2, 2234), (3, 3234)]
    assert len(result["takes"]) == 3
    assert [t["seed"] for t in result["takes"]] == [1234, 2234, 3234]
    assert all(t["verdict"] == "fail" for t in result["takes"])


def test_qa_unavailable_is_terminal_and_never_pass():
    calls = []

    def run_take(take, seed):
        calls.append((take, seed))
        if take == 1:
            return _take_result(
                "qa_unavailable",
                prompt_id="p1",
                reason="all vision backends failed",
                backend=None,
                attempted=["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"],
                errors=[{"backend": "local-deepseek-1214", "error": "down"}],
            )
        return _take_result("pass", prompt_id="p2")

    result = run_with_retries(quality_mode="polished", base_seed=1234, run_take=run_take)
    assert result["status"] == "qa_unavailable"
    assert calls == [(1, 1234)]  # terminal: no retry even in polished mode
    assert result["takes"][0]["verdict"] == "qa_unavailable"
    assert result["takes"][0]["attempted_backends"] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert result["takes"][0]["errors"] == [{"backend": "local-deepseek-1214", "error": "down"}]


def test_record_retry_result_updates_meta_for_pass_fail_and_unavailable():
    passed = run_with_retries(
        quality_mode="draft",
        base_seed=1234,
        run_take=lambda take, seed: _take_result("pass", prompt_id="p1", reason="good"),
    )
    meta = {"shot": "s01", "status": "done"}
    record_retry_result(meta, passed)
    assert meta["status"] == "done"
    assert meta["qa"]["status"] == "passed"
    assert meta["qa"]["quality_mode"] == "draft"
    assert meta["qa"]["attempts"] == passed["takes"]
    assert meta["qa"]["frames"] == ["shots/s01/qa-contact-sheet.png"]
    assert meta["qa"]["max_takes"] == 1

    failed = run_with_retries(
        quality_mode="draft",
        base_seed=1234,
        run_take=lambda take, seed: _take_result("fail", prompt_id="p1", reason="bad"),
    )
    meta2 = {"shot": "s01", "status": "done"}
    record_retry_result(meta2, failed)
    assert meta2["status"] == "qa_failed"
    assert meta2["qa"]["status"] == "qa_failed"

    unavailable = run_with_retries(
        quality_mode="draft",
        base_seed=1234,
        run_take=lambda take, seed: _take_result(
            "qa_unavailable",
            prompt_id="p1",
            reason="all down",
            backend=None,
            attempted=["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"],
            errors=[{"backend": "local-deepseek-1214", "error": "down"}],
        ),
    )
    meta3 = {"shot": "s01", "status": "done"}
    record_retry_result(meta3, unavailable)
    assert meta3["status"] == "qa_unavailable"
    assert meta3["qa"]["status"] == "qa_unavailable"
    assert meta3["qa"]["attempted_backends"] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert meta3["status"] != "done"


# --- runner integration (fake worker, stubbed QA frames/judge) -------------------------


def _movie(tmp_path, quality_mode="draft") -> Path:
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = load_brief(Path(__file__).resolve().parents[2] / "examples" / "briefs" / "tiny-robot.yaml")
    brief["deliverable"]["quality_mode"] = quality_mode
    write_brief(movie / "brief.yaml", brief)
    from minimax_movies.interview.question_bank import load_question_bank
    from minimax_movies.plan.compiler import compile_plan, plan_yaml

    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    story = movie / "storyboard"
    story.mkdir()
    for shot in plan["shots"]:
        (story / f"{shot['id']}.png").write_bytes(tiny_png(32, 18))
    (movie / "capabilities.json").write_text(
        json.dumps(capability_snapshot(), indent=2), encoding="utf-8"
    )
    return movie


def _stub_probe(path: Path, shot: dict) -> dict:
    return {"width": shot["width"], "height": shot["height"], "fps": shot["fps"], "duration": shot["duration_seconds"]}


def _fake_ffmpeg_frame_run(cmd):
    out = Path(cmd[-1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(tiny_png(1600, 180))
    return 0, "", ""


def _judge_record(verdict, reason="r", backend="local-deepseek-1214"):
    return {
        "verdict": verdict,
        "reason": reason,
        "backend": backend,
        "errors": [],
        "attempted_backends": [backend] if backend else [],
        "prompt_version": qa_vision.JUDGE_PROMPT_VERSION,
    }


def _meta(movie: Path, shot_id: str = "s01") -> dict:
    return json.loads((movie / "shots" / shot_id / "shot.json").read_text(encoding="utf-8"))


def test_runner_qa_draft_pass_records_frames_verdict_and_backend(fake_comfy, tmp_path):
    movie = _movie(tmp_path, "draft")
    cfg = load_workers_config()
    result = run_shots(
        movie,
        ComfyClient(fake_comfy.base_url),
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_stub_probe,
        qa_frame_run=_fake_ffmpeg_frame_run,
        qa_judge=lambda shot, sheet: _judge_record("pass", "matches plan"),
    )
    assert result["shots"][0]["status"] == "done"
    meta = _meta(movie)
    assert meta["status"] == "done"
    qa = meta["qa"]
    assert qa["status"] == "passed"
    assert qa["frames"] == ["shots/s01/qa-contact-sheet.png"]
    assert (movie / "shots" / "s01" / "qa-contact-sheet.png").is_file()
    assert len(qa["attempts"]) == 1
    attempt = qa["attempts"][0]
    assert attempt["take"] == 1
    assert attempt["seed"] == 1234
    assert attempt["prompt_id"] == "pid-shot-1"
    assert attempt["verdict"] == "pass"
    assert attempt["reason"] == "matches plan"
    assert attempt["backend"] == "local-deepseek-1214"
    assert attempt["contact_sheet"] == "shots/s01/qa-contact-sheet.png"
    assert attempt["frames"] == ["shots/s01/qa-contact-sheet.png"]


def test_runner_qa_polished_retries_with_next_seed_and_records_all_attempts(fake_comfy, tmp_path):
    movie = _movie(tmp_path, "polished")
    cfg = load_workers_config()
    verdicts = ["fail", "pass"]

    def judge(shot, sheet):
        verdict = verdicts.pop(0)
        return _judge_record(verdict, reason=f"take verdict {verdict}")

    result = run_shots(
        movie,
        ComfyClient(fake_comfy.base_url),
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_stub_probe,
        qa_frame_run=_fake_ffmpeg_frame_run,
        qa_judge=judge,
    )
    assert result["shots"][0]["status"] == "done"
    assert fake_comfy.prompt_attempts == 2
    assert len(fake_comfy.prompt_graphs) == 2
    seeds = [
        [n["inputs"]["noise_seed"] for n in graph.values() if n["class_type"] == "RandomNoise"][0]
        for graph in fake_comfy.prompt_graphs
    ]
    assert seeds == [1234, 2234]
    meta = _meta(movie)
    assert meta["status"] == "done"
    assert meta["qa"]["status"] == "passed"
    assert meta["qa"]["quality_mode"] == "polished"
    attempts = meta["qa"]["attempts"]
    assert len(attempts) == 2
    assert [a["take"] for a in attempts] == [1, 2]
    assert [a["seed"] for a in attempts] == [1234, 2234]
    assert [a["verdict"] for a in attempts] == ["fail", "pass"]
    assert [a["prompt_id"] for a in attempts] == ["pid-shot-1", "pid-shot-2"]
    assert all(a["frames"] == ["shots/s01/qa-contact-sheet.png"] for a in attempts)
    assert meta["seed"] == 1234  # plan base seed stays recorded


def test_runner_qa_draft_fail_exhausts_budget(fake_comfy, tmp_path):
    movie = _movie(tmp_path, "draft")
    cfg = load_workers_config()
    result = run_shots(
        movie,
        ComfyClient(fake_comfy.base_url),
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_stub_probe,
        qa_frame_run=_fake_ffmpeg_frame_run,
        qa_judge=lambda shot, sheet: _judge_record("fail", "wrong look"),
    )
    assert result["shots"][0]["status"] == "qa_failed"
    assert fake_comfy.prompt_attempts == 1
    meta = _meta(movie)
    assert meta["status"] == "qa_failed"
    assert meta["qa"]["status"] == "qa_failed"
    assert len(meta["qa"]["attempts"]) == 1
    assert meta["qa"]["attempts"][0]["verdict"] == "fail"


def test_runner_qa_unavailable_records_attempted_backends_never_pass(fake_comfy, tmp_path):
    movie = _movie(tmp_path, "polished")
    cfg = load_workers_config()

    def unavailable_judge(shot, sheet):
        raise QaUnavailable(
            ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"],
            "all vision backends failed: down",
            errors=[
                {"backend": "local-deepseek-1214", "error": "connection refused"},
                {"backend": "local-qwen4", "error": "connection refused"},
                {"backend": "jix-omen-ollama", "error": "connection refused"},
            ],
        )

    result = run_shots(
        movie,
        ComfyClient(fake_comfy.base_url),
        cfg,
        only="s01",
        qa=True,
        clip_probe_fn=_stub_probe,
        qa_frame_run=_fake_ffmpeg_frame_run,
        qa_judge=unavailable_judge,
    )
    assert result["shots"][0]["status"] == "qa_unavailable"
    assert fake_comfy.prompt_attempts == 1  # terminal even in polished mode
    meta = _meta(movie)
    assert meta["status"] == "qa_unavailable"
    assert meta["qa"]["status"] == "qa_unavailable"
    assert meta["qa"]["attempted_backends"] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    attempt = meta["qa"]["attempts"][0]
    assert attempt["verdict"] == "qa_unavailable"
    assert attempt["attempted_backends"] == meta["qa"]["attempted_backends"]
    assert len(attempt["errors"]) == 3
    assert meta["status"] != "done"


def _cli_qa_setup(monkeypatch):
    monkeypatch.setattr(clip_probe_mod, "probe_clip", _stub_probe)

    def fake_prepare(movie, shot, clip_path, *, frame_count=5, thumb_width=320, thumb_height=180, run=None):
        shot_dir = Path(movie) / "shots" / shot["id"]
        shot_dir.mkdir(parents=True, exist_ok=True)
        rel = f"shots/{shot['id']}/qa-contact-sheet.png"
        (Path(movie) / rel).write_bytes(tiny_png(1600, 180))
        meta_path = shot_dir / "shot.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {"shot": shot["id"]}
        qa = meta.setdefault("qa", {})
        qa["frames"] = [rel]
        qa["contact_sheet"] = rel
        qa["frame_count"] = frame_count
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return {"contact_sheet": rel, "frames": [rel], "frame_count": frame_count}

    monkeypatch.setattr(qa_vision, "prepare_qa_frames", fake_prepare)


def test_cli_shoot_qa_passes_with_stubbed_judge(fake_comfy, tmp_path, capsys, monkeypatch):
    movie = _movie(tmp_path, "draft")
    _cli_qa_setup(monkeypatch)
    monkeypatch.setattr(
        qa_vision, "judge_shot", lambda shot, sheet, **kwargs: _judge_record("pass", "good")
    )
    code = main(["shoot", str(movie), "--qa", "--only", "s01", "--url", fake_comfy.base_url])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    meta = _meta(movie)
    assert meta["status"] == "done"
    assert meta["qa"]["status"] == "passed"


def test_cli_shoot_qa_unavailable_exit_only_with_strict(fake_comfy, tmp_path, capsys, monkeypatch):
    movie = _movie(tmp_path, "draft")
    _cli_qa_setup(monkeypatch)

    def unavailable(shot, sheet, **kwargs):
        raise QaUnavailable(
            ["local-deepseek-1214", "local-qwen4", "jix-omen-ollama"],
            "all vision backends failed: down",
            errors=[{"backend": "local-deepseek-1214", "error": "down"}],
        )

    monkeypatch.setattr(qa_vision, "judge_shot", unavailable)
    code = main(["shoot", str(movie), "--qa", "--only", "s01", "--url", fake_comfy.base_url])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert "qa_unavailable" in (out + err).lower() or "unavailable" in (out + err).lower()
    meta = _meta(movie)
    assert meta["status"] == "qa_unavailable"
    assert meta["qa"]["status"] == "qa_unavailable"

    code = main(
        ["shoot", str(movie), "--qa", "--qa-strict", "--only", "s01", "--url", fake_comfy.base_url]
    )
    out, err = capsys.readouterr()
    assert code == 1
    assert "s01" in (out + err)
    meta = _meta(movie)
    assert meta["status"] == "qa_unavailable"
    assert meta["status"] != "done"
