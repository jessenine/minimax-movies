"""Fixtures for final-cut assembly tests."""

from __future__ import annotations

import copy
import hashlib
import json
import wave
from pathlib import Path

from minimax_movies.brief import load_brief, write_brief
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.plan.compiler import compile_plan, plan_yaml

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"


def make_movie(
    tmp_path: Path,
    *,
    title_cards: bool = False,
    credits: bool = False,
    subtitles: bool = False,
    music_enabled: bool = False,
    dialogue: bool = False,
    narration: str | None = None,
    finished: tuple[str, ...] = ("s01", "s02", "s03", "s04"),
    write_clips: bool = True,
    music_file: bool = False,
    dialogue_tracks: bool = False,
):
    movie = tmp_path / "movie"
    movie.mkdir()
    brief = copy.deepcopy(load_brief(EXAMPLE))
    brief["deliverable"]["title_cards"] = title_cards
    brief["deliverable"]["credits"] = credits
    brief["deliverable"]["subtitles"] = subtitles
    brief["sound"]["music"]["enabled"] = music_enabled
    if not dialogue:
        brief["words"]["dialogue"] = []
    if narration is not None:
        brief["words"]["narration"] = {
            "enabled": True,
            "voice": "warm storyteller",
            "language": "en",
            "lines": [narration],
            "voice_sample": None,
        }
    write_brief(movie / "brief.yaml", brief)
    plan = compile_plan(brief, load_question_bank())
    (movie / "plan.yaml").write_text(plan_yaml(plan), encoding="utf-8")
    for shot in plan["shots"]:
        shot_id = shot["id"]
        shot_dir = movie / "shots" / shot_id
        shot_dir.mkdir(parents=True)
        if shot_id in finished:
            clip = shot_dir / "clip.mp4"
            data = f"fake-clip-{shot_id}".encode("utf-8")
            if write_clips:
                clip.write_bytes(data)
            meta = {
                "schema_version": 1,
                "shot": shot_id,
                "worker": "cruisah",
                "seed": shot["seed"],
                "status": "done",
                "digest": hashlib.sha256(data).hexdigest(),
                "file": f"shots/{shot_id}/clip.mp4",
                "duration": shot["duration_seconds"],
            }
            (shot_dir / "shot.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    if music_file:
        (movie / "audio").mkdir(exist_ok=True)
        (movie / "audio" / "music.wav").write_bytes(b"fake-music-wav")
    if dialogue_tracks:
        for shot in plan["shots"]:
            if shot["audio"]["dialogue"]:
                shot_dir = movie / "shots" / shot["id"]
                shot_dir.mkdir(parents=True, exist_ok=True)
                duration = float(shot["duration_seconds"])
                rate = 16000
                frames = int(round(duration * rate))
                with wave.open(str(shot_dir / "dialogue.wav"), "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(rate)
                    wav.writeframes(b"\x00\x00" * frames)
    return movie, plan, brief


def dialogue_shot_id(plan: dict) -> str:
    for shot in plan["shots"]:
        if shot["audio"]["dialogue"]:
            return shot["id"]
    raise AssertionError("plan has no dialogue shot")


class FakeFfmpeg:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]):
        self.calls.append(list(cmd))
        out = Path(cmd[-1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fake-output:" + out.name.encode("utf-8"))
        return 0, "", ""


def passthrough_probe(path: Path, expected_duration: float, audio_required: bool) -> dict:
    return {
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        "duration": expected_duration,
        "has_video": True,
        "has_audio": audio_required,
        "video_codec": "h264",
        "width": 1280,
        "height": 720,
    }
