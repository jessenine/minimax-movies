"""Status report: per-shot pipeline state derived from workspace artifacts (e08s01 t01)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.cli import main
from minimax_movies.status.report import STATES, build_status, format_status


def _plan(shots=("s01", "s02", "s03")):
    return {
        "schema_version": 1,
        "title": "The Last Garden",
        "format": {"aspect_ratio": "16:9", "resolution": "1280x704", "fps": 24},
        "engine": "minimax-h3-image-to-video",
        "total_duration_seconds": sum(8 if i < 2 else 7 for i in range(len(shots))),
        "shots": [
            {
                "id": sid,
                "order": index + 1,
                "scene": 1,
                "duration_seconds": 8 if index < 2 else 7,
                "prompt": "painterly Mars dome",
                "motion": "slow push-in",
                "camera": "locked-off",
                "references": [],
                "audio": {"dialogue": [], "sfx": []},
                "music_cue": "main-theme",
                "engine": "minimax-h3-image-to-video",
                "width": 1280,
                "height": 704,
                "fps": 24,
                "seed": 1234 + index,
            }
            for index, sid in enumerate(shots)
        ],
    }


def _workspace(tmp_path, shots=("s01", "s02", "s03")):
    movie = tmp_path / "tiny-robot-mars"
    movie.mkdir()
    (movie / "plan.yaml").write_text(yaml.safe_dump(_plan(shots), sort_keys=False), encoding="utf-8")
    return movie


def _still(movie: Path, shot_id: str):
    story = movie / "storyboard"
    story.mkdir(exist_ok=True)
    (story / f"{shot_id}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)


def _shot_meta(movie: Path, shot_id: str, payload: dict, clip: bytes | None = b"clip-bytes"):
    shot_dir = movie / "shots" / shot_id
    shot_dir.mkdir(parents=True, exist_ok=True)
    if clip is not None:
        (shot_dir / "clip.mp4").write_bytes(clip)
    (shot_dir / "shot.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _final_manifest(movie: Path, shot_ids, slug="tiny-robot-mars"):
    final = movie / "final"
    final.mkdir(exist_ok=True)
    (final / f"{slug}.mp4").write_bytes(b"mp4-bytes")
    manifest = {
        "schema_version": 1,
        "movie": slug,
        "output": {"file": f"final/{slug}.mp4", "sha256": "0" * 64},
        "shots": [{"shot": sid} for sid in shot_ids],
        "expected_duration_seconds": 10.0,
        "probe": {"duration": 10.0, "has_video": True, "has_audio": True},
        "allow_partial": len(shot_ids) < 3,
    }
    (final / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _states(report):
    return {entry["shot"]: entry["state"] for entry in report["shots"]}


def test_planned_shots_report_planned(tmp_path):
    movie = _workspace(tmp_path)
    report = build_status(movie)
    assert report["movie"] == "tiny-robot-mars"
    assert [entry["shot"] for entry in report["shots"]] == ["s01", "s02", "s03"]
    assert [entry["order"] for entry in report["shots"]] == [1, 2, 3]
    assert _states(report) == {"s01": "planned", "s02": "planned", "s03": "planned"}
    assert report["counts"]["planned"] == 3
    assert report["final"] is None
    assert all(entry["still"] is None and entry["clip"] is None for entry in report["shots"])
    assert set(STATES) == {"planned", "stilled", "rendered", "qa_passed", "assembled"}


def test_still_advances_state_to_stilled(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    report = build_status(movie)
    states = _states(report)
    assert states["s01"] == "stilled"
    assert states["s02"] == "planned"
    entry = report["shots"][0]
    assert entry["still"] == "storyboard/s01.png"
    assert entry["duration_seconds"] == 8


def test_zero_byte_still_does_not_count(tmp_path):
    movie = _workspace(tmp_path)
    story = movie / "storyboard"
    story.mkdir()
    (story / "s01.png").write_bytes(b"")
    assert _states(build_status(movie))["s01"] == "planned"


def test_storyboard_manifest_complete_entry_counts_as_stilled(tmp_path):
    movie = _workspace(tmp_path)
    story = movie / "storyboard"
    story.mkdir()
    # image lives elsewhere in the manifest fixture; manifest status complete is enough evidence
    (story / "s01.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 8)
    manifest = {
        "schema_version": 1,
        "movie": "tiny-robot-mars",
        "shots": [{"shot": "s01", "status": "complete", "file": "storyboard/s01.png"}],
    }
    (story / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert _states(build_status(movie))["s01"] == "stilled"


def test_rendered_clip_without_qa_is_rendered(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(movie, "s01", {"shot": "s01", "status": "done", "worker": "cruisah", "seed": 1234})
    report = build_status(movie)
    assert _states(report)["s01"] == "rendered"
    entry = report["shots"][0]
    assert entry["clip"] == "shots/s01/clip.mp4"
    assert entry["worker"] == "cruisah"
    assert entry["qa"] is None or entry["qa"].get("status") is None


def test_qa_passed_advances_to_qa_passed(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "done",
            "worker": "cruisah",
            "qa": {
                "status": "passed",
                "attempts": [
                    {"take": 1, "seed": 1234, "verdict": "pass", "backend": "local-deepseek-1214"}
                ],
            },
        },
    )
    report = build_status(movie)
    assert _states(report)["s01"] == "qa_passed"
    entry = report["shots"][0]
    assert entry["qa"]["status"] == "passed"
    assert entry["qa"]["backend"] == "local-deepseek-1214"


def test_qa_failed_is_rendered_and_never_passed(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "qa_failed",
            "worker": "cruisah",
            "qa": {
                "status": "failed",
                "attempts": [
                    {
                        "take": 1,
                        "seed": 1234,
                        "verdict": "fail",
                        "backend": "local-deepseek-1214",
                        "reason": "sprout never moves",
                    }
                ],
            },
        },
    )
    report = build_status(movie)
    assert _states(report)["s01"] == "rendered"
    entry = report["shots"][0]
    assert entry["qa"]["status"] == "failed"
    assert entry["qa"]["backend"] == "local-deepseek-1214"
    assert any("sprout never moves" in note for note in entry["notes"])


def test_qa_unavailable_is_rendered_with_reason(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "qa_unavailable",
            "worker": "cruisah",
            "qa": {
                "status": "qa_unavailable",
                "attempted_backends": ["local-deepseek-1214"],
                "attempts": [{"take": 1, "seed": 1234, "verdict": "qa_unavailable"}],
            },
        },
    )
    report = build_status(movie)
    assert _states(report)["s01"] == "rendered"
    assert report["shots"][0]["qa"]["status"] == "qa_unavailable"
    assert report["shots"][0]["notes"]


def test_failed_render_records_error_and_leaves_shot_stilled(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "failed",
            "worker": "cruisah",
            "error": "job failed: shape invalid",
        },
        clip=None,
    )
    report = build_status(movie)
    assert _states(report)["s01"] == "stilled"
    assert any("shape invalid" in note for note in report["shots"][0]["notes"])


def test_assembled_marks_shots_in_final_manifest(tmp_path):
    movie = _workspace(tmp_path)
    for sid in ("s01", "s02", "s03"):
        _still(movie, sid)
        _shot_meta(
            movie,
            sid,
            {
                "shot": sid,
                "status": "done",
                "worker": "cruisah",
                "qa": {"status": "passed", "attempts": [{"verdict": "pass"}]},
            },
        )
    _final_manifest(movie, ["s01", "s02", "s03"])
    report = build_status(movie)
    assert _states(report) == {"s01": "assembled", "s02": "assembled", "s03": "assembled"}
    assert report["counts"]["assembled"] == 3
    assert report["final"]["file"] == "final/tiny-robot-mars.mp4"
    assert report["final"]["present"] is True


def test_partial_assemble_marks_only_included_shots_assembled(tmp_path):
    movie = _workspace(tmp_path)
    for sid in ("s01", "s02", "s03"):
        _still(movie, sid)
        _shot_meta(
            movie,
            sid,
            {
                "shot": sid,
                "status": "done",
                "worker": "cruisah",
                "qa": {"status": "passed", "attempts": [{"verdict": "pass"}]},
            },
        )
    _final_manifest(movie, ["s01", "s03"])
    report = build_status(movie)
    states = _states(report)
    assert states["s01"] == "assembled"
    assert states["s03"] == "assembled"
    assert states["s02"] == "qa_passed"
    assert report["final"]["allow_partial"] is True


def test_final_manifest_without_output_file_does_not_mark_assembled(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(movie, "s01", {"shot": "s01", "status": "done", "worker": "cruisah"})
    _final_manifest(movie, ["s01"])
    (movie / "final" / "tiny-robot-mars.mp4").unlink()
    report = build_status(movie)
    assert _states(report)["s01"] == "rendered"
    assert report["final"]["present"] is False


def test_format_status_lists_every_shot_in_plan_order(tmp_path):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "done",
            "worker": "cruisah",
            "qa": {
                "status": "passed",
                "attempts": [{"verdict": "pass", "backend": "local-deepseek-1214"}],
            },
        },
    )
    report = build_status(movie)
    text = format_status(report)
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines[0].startswith("status: tiny-robot-mars")
    shot_lines = [line for line in lines if line.startswith(("s01", "s02", "s03"))]
    assert len(shot_lines) == 3
    assert shot_lines[0].startswith("s01") and "qa_passed" in shot_lines[0]
    assert "planned" in shot_lines[1]
    assert "planned" in shot_lines[2]


def test_cli_status_prints_report_and_json(tmp_path, capsys):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    code = main(["status", str(movie)])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert "tiny-robot-mars" in out
    assert "s01" in out and "stilled" in out
    assert "s02" in out and "planned" in out

    code = main(["status", str(movie), "--json"])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    data = json.loads(out)
    assert data["movie"] == "tiny-robot-mars"
    assert [e["shot"] for e in data["shots"]] == ["s01", "s02", "s03"]
    assert data["shots"][0]["state"] == "stilled"


def test_cli_status_on_assembled_workspace_shows_final_line(tmp_path, capsys):
    movie = _workspace(tmp_path)
    _still(movie, "s01")
    _shot_meta(
        movie,
        "s01",
        {
            "shot": "s01",
            "status": "done",
            "worker": "cruisah",
            "qa": {"status": "passed", "attempts": [{"verdict": "pass"}]},
        },
    )
    _final_manifest(movie, ["s01"])
    code = main(["status", str(movie)])
    out, err = capsys.readouterr()
    assert code == 0, out + err
    assert "assembled" in out
    assert "final/tiny-robot-mars.mp4" in out
    assert "partial" in out.lower()


def test_cli_status_missing_plan_exits_nonzero_and_names_plan(tmp_path, capsys):
    movie = tmp_path / "empty-movie"
    movie.mkdir()
    code = main(["status", str(movie)])
    out, err = capsys.readouterr()
    assert code == 1
    assert "plan.yaml" in (out + err)


def test_status_never_touches_a_worker(tmp_path, monkeypatch):
    movie = _workspace(tmp_path)
    import minimax_movies.comfy.client as client_mod

    def boom(*args, **kwargs):
        raise AssertionError("status must not create a worker client")

    monkeypatch.setattr(client_mod.ComfyClient, "__init__", boom)
    report = build_status(movie)
    assert _states(report) == {"s01": "planned", "s02": "planned", "s03": "planned"}
