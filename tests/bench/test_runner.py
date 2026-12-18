"""Benchmark suite loader, evaluator, report writer and CLI bench verb."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from minimax_movies.bench.runner import (
    BenchError,
    evaluate_suite,
    format_summary,
    load_suite,
    write_report,
)
from minimax_movies.cli import main
from minimax_movies.errors import ClipProbeError

REPO = Path(__file__).resolve().parents[2]
EXAMPLE_BRIEF = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def _write_brief(path: Path, slug: str, title: str = "Bench Movie") -> None:
    data = yaml.safe_load(EXAMPLE_BRIEF.read_text(encoding="utf-8"))
    data["movie"]["slug"] = slug
    data["movie"]["title"] = title
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _suite(tmp_path, ids=("bench-one", "bench-two")):
    suite_dir = tmp_path / "suite"
    briefs = suite_dir / "briefs"
    briefs.mkdir(parents=True)
    entries = []
    for i, slug in enumerate(ids):
        rel = f"briefs/{slug}.yaml"
        _write_brief(suite_dir / rel, slug, f"Bench {i}")
        entries.append({"id": slug, "file": rel})
    (suite_dir / "suite.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "id": "test-suite",
                "title": "Test Suite",
                "rubric_version": "bench-rubric-v1",
                "briefs": entries,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return suite_dir


def _fake_scores(value=3):
    return {
        "style_adherence": value,
        "action_adherence": value,
        "character_consistency": value,
        "motion_quality": value,
        "visual_artifacts": value,
    }


def _fake_probe(shot, clip):
    return {
        "shot": shot["id"],
        "width": shot["width"],
        "height": shot["height"],
        "fps": float(shot["fps"]),
        "duration": float(shot["duration_seconds"]),
        "video_codec": "h264",
        "has_audio": True,
    }


def _workspace(movies_root: Path, slug: str = "bench-one"):
    movie = movies_root / slug
    shot_dir = movie / "shots" / "s01"
    shot_dir.mkdir(parents=True)
    (shot_dir / "clip.mp4").write_bytes(b"fake clip")
    (shot_dir / "qa-contact-sheet.png").write_bytes(b"fake png")
    meta = {
        "schema_version": 1,
        "shot": "s01",
        "attempts": 2,
        "status": "done",
        "qa": {
            "attempts": [
                {"take": 1, "seed": 101, "verdict": "fail", "reason": "ghosting"},
                {"take": 2, "seed": 1101, "verdict": "pass", "reason": "clean"},
            ]
        },
        "clip": {"shot": "s01", "width": 1280, "height": 704, "fps": 24.0, "duration": 8.0},
    }
    (shot_dir / "shot.json").write_text(json.dumps(meta), encoding="utf-8")
    (movie / "brief.yaml").write_text(
        (REPO / "examples" / "briefs" / "tiny-robot.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def test_load_suite_reads_all_briefs_and_rejects_bad_suite(tmp_path):
    suite_dir = _suite(tmp_path)
    suite = load_suite(suite_dir)
    assert suite["id"] == "test-suite"
    assert suite["rubric_version"] == "bench-rubric-v1"
    assert [b["id"] for b in suite["briefs"]] == ["bench-one", "bench-two"]
    assert all(Path(b["file"]).is_absolute() for b in suite["briefs"])

    with pytest.raises(BenchError):
        load_suite(tmp_path / "missing")

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "suite.yaml").write_text("schema_version: 1\nid: x\nbriefs: []\n", encoding="utf-8")
    with pytest.raises(BenchError):
        load_suite(bad)

    dup = suite_dir
    data = yaml.safe_load((dup / "suite.yaml").read_text(encoding="utf-8"))
    data["briefs"].append(dict(data["briefs"][0]))
    (dup / "suite.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(BenchError):
        load_suite(dup)


def test_evaluate_offline_plans_are_deterministic_and_planned(tmp_path):
    suite = load_suite(_suite(tmp_path))
    movies_root = tmp_path / "movies"
    movies_root.mkdir()
    report = evaluate_suite(
        suite,
        movies_root=movies_root,
        judge=lambda shot, sheet: pytest.fail("judge must not run without artifacts"),
        probe_fn=_fake_probe,
        rubric=True,
    )
    assert report["schema_version"] == 1
    assert report["suite_id"] == "test-suite"
    agg = report["aggregate"]
    assert agg["briefs_total"] == 2
    assert agg["briefs_plan_ok"] == 2
    assert agg["shots_planned"] == 8
    assert agg["shots_rendered"] == 0
    assert agg["shots_qa_passed"] == 0
    assert agg["retries_total"] == 0
    assert agg["gates_total"] == 0
    assert agg["rubric_scored"] == 0
    for brief in report["briefs"]:
        assert brief["plan_ok"] is True
        assert brief["deterministic"] is True
        assert brief["shots_planned"] == 4
        assert brief["total_duration_seconds"] == 30
        assert brief["resolution"] == "1280x704"
        assert brief["workspace"] is None
        assert all(not s["rendered"] and s["state"] == "planned" for s in brief["shots"])
        assert brief["rubric_mean_total"] is None


def test_evaluate_scores_existing_artifacts_and_counts_retries(tmp_path):
    suite = load_suite(_suite(tmp_path))
    movies_root = tmp_path / "movies"
    _workspace(movies_root)
    judge_calls = []

    def judge(shot, sheet):
        judge_calls.append((shot["id"], sheet))
        return {
            "scores": _fake_scores(3),
            "total": 15,
            "max_total": 20,
            "reason": "good",
            "backend": "fake-judge",
        }

    report = evaluate_suite(
        suite, movies_root=movies_root, judge=judge, probe_fn=_fake_probe, rubric=True
    )
    one = report["briefs"][0]
    assert one["workspace"] == str(movies_root / "bench-one")
    assert one["rendered_shots"] == 1
    assert one["shots_planned"] == 4
    shot = one["shots"][0]
    assert shot["rendered"] is True
    assert shot["state"] == "done"
    assert shot["takes"] == 2
    assert shot["retries"] == 1
    assert shot["qa_verdict"] == "pass"
    assert shot["qa_reason"] == "clean"
    assert shot["probe_ok"] is True
    assert shot["streams_ok"] is True
    assert shot["artifact_gate"] is True
    assert shot["rubric"]["total"] == 15
    assert shot["rubric"]["normalized"] == 75.0
    assert shot["rubric"]["backend"] == "fake-judge"
    assert len(judge_calls) == 1
    assert one["qa_passed"] == 1
    assert one["qa_pass_rate"] == 1.0
    assert one["retries"] == 1
    assert one["gates_passed"] == 1
    assert one["rubric_scored"] == 1
    assert one["rubric_mean_total"] == 15.0
    assert one["rubric_normalized"] == 75.0
    # second brief has no artifacts
    assert report["briefs"][1]["rendered_shots"] == 0
    agg = report["aggregate"]
    assert agg["shots_rendered"] == 1
    assert agg["shots_qa_passed"] == 1
    assert agg["qa_pass_rate"] == 1.0
    assert agg["retries_total"] == 1
    assert agg["gates_passed"] == 1
    assert agg["gates_total"] == 1
    assert agg["gate_pass_rate"] == 1.0
    assert agg["rubric_scored"] == 1
    assert agg["rubric_mean_total"] == 15.0
    assert agg["rubric_normalized"] == 75.0
    assert agg["backends"] == {"fake-judge": 1}


def test_evaluate_records_probe_failure_stream_gate_and_judge_failure(tmp_path):
    suite = load_suite(_suite(tmp_path))
    movies_root = tmp_path / "movies"
    _workspace(movies_root)

    def bad_probe(shot, clip):
        raise ClipProbeError("duration mismatch", shot=shot["id"])

    def judge(shot, sheet):
        raise RuntimeError("vision down")

    report = evaluate_suite(
        suite, movies_root=movies_root, judge=judge, probe_fn=bad_probe, rubric=True
    )
    shot = report["briefs"][0]["shots"][0]
    assert shot["rendered"] is True
    assert shot["probe_ok"] is False
    assert "duration mismatch" in shot["probe_error"]
    assert shot["streams_ok"] is False
    assert shot["artifact_gate"] is False
    assert shot["rubric"] is None
    assert "vision down" in shot["rubric_error"]
    brief = report["briefs"][0]
    assert brief["gates_passed"] == 0
    assert brief["rubric_scored"] == 0
    assert report["aggregate"]["gate_pass_rate"] == 0.0
    assert report["aggregate"]["rubric_scored"] == 0


def test_evaluate_streams_gate_fails_when_clip_has_no_audio(tmp_path):
    suite = load_suite(_suite(tmp_path))
    movies_root = tmp_path / "movies"
    _workspace(movies_root)

    def silent_probe(shot, clip):
        data = _fake_probe(shot, clip)
        data["has_audio"] = False
        return data

    report = evaluate_suite(
        suite, movies_root=movies_root, judge=None, probe_fn=silent_probe, rubric=False
    )
    shot = report["briefs"][0]["shots"][0]
    assert shot["probe_ok"] is True
    assert shot["streams_ok"] is False
    assert shot["artifact_gate"] is False
    assert shot["rubric"] is None


def test_write_report_and_summary(tmp_path):
    suite = load_suite(_suite(tmp_path))
    movies_root = tmp_path / "movies"
    _workspace(movies_root)
    report = evaluate_suite(
        suite,
        movies_root=movies_root,
        judge=lambda s, p: {"scores": _fake_scores(4), "total": 20, "max_total": 20, "reason": "great", "backend": "fake"},
        probe_fn=_fake_probe,
        rubric=True,
    )
    out = tmp_path / "out"
    paths = write_report(report, out)
    assert Path(paths["json"]).is_file()
    assert Path(paths["md"]).is_file()
    loaded = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
    assert loaded["aggregate"]["rubric_normalized"] == 100.0
    md = Path(paths["md"]).read_text(encoding="utf-8")
    assert "test-suite" in md
    assert "bench-one" in md and "bench-two" in md
    assert "100.0" in md
    summary = format_summary(report)
    assert "test-suite" in summary
    assert "briefs 2/2" in summary
    assert "shots 1/8" in summary
    assert "qa pass 1/1" in summary
    assert "retries 1" in summary
    assert "gates 1/1" in summary
    assert "rubric 100.0" in summary


def test_cli_bench_runs_offline_and_writes_reports(tmp_path, capsys):
    suite_dir = _suite(tmp_path)
    movies_root = tmp_path / "movies"
    movies_root.mkdir()
    out = tmp_path / "out"
    code = main(
        [
            "bench",
            str(suite_dir),
            "--movies-root",
            str(movies_root),
            "--out",
            str(out),
            "--no-rubric",
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert "test-suite" in printed
    assert "briefs 2/2" in printed
    assert "shots 0/8" in printed
    assert "report:" in printed
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["aggregate"]["shots_planned"] == 8
    assert (out / "report.md").is_file()


def test_cli_bench_missing_suite_returns_1(tmp_path, capsys):
    code = main(["bench", str(tmp_path / "nope")])
    assert code == 1
    assert "error:" in capsys.readouterr().err


def test_real_suite_has_seven_valid_briefs_that_plan_deterministically(tmp_path):
    suite = load_suite(REPO / "specs" / "benchmarks" / "h3-mini")
    assert suite["id"] == "h3-mini"
    assert len(suite["briefs"]) == 7
    movies_root = tmp_path / "movies"
    movies_root.mkdir()
    report = evaluate_suite(
        suite, movies_root=movies_root, probe_fn=_fake_probe, rubric=False
    )
    assert report["aggregate"]["briefs_plan_ok"] == 7
    assert report["aggregate"]["shots_planned"] == 32
    for brief in report["briefs"]:
        assert brief["plan_ok"] is True
        assert brief["deterministic"] is True
        assert brief["shots_planned"] >= 1
        assert brief["resolution"] == "1280x704"
    long_brief = [b for b in report["briefs"] if b["id"] == "long-winter-train"][0]
    assert long_brief["shots_planned"] == 8
    assert long_brief["total_duration_seconds"] == 60
