"""Final-cut assembly: normalize/concat shots, cards, audio mux, subtitles and ffprobe gate."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable

import yaml

from minimax_movies.assemble.title_card import (
    CREDITS_CARD_DURATION,
    TITLE_CARD_DURATION,
    credits_card_args,
    title_card_args,
)
from minimax_movies.brief import load_brief
from minimax_movies.errors import AssembleError, AudioError
from minimax_movies.finishing import finishing_filter
from minimax_movies.format_policy import aspect_matches, delivery_resolution, parse_aspect_ratio

FADE_SECONDS = 0.5
DURATION_TOLERANCE_SECONDS = 0.5
DIALOGUE_DURATION_TOLERANCE_SECONDS = 0.001


def _wav_duration_seconds(path: Path) -> float:
    """Read a PCM WAV dialogue stem duration using stdlib wave; fail closed on bad files."""
    try:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate()
            frames = wav.getnframes()
            if rate <= 0:
                raise ValueError("invalid sample rate")
            duration = frames / float(rate)
            if duration <= 0:
                raise ValueError("zero-duration audio")
            return duration
    except (wave.Error, OSError, EOFError, ValueError) as exc:
        raise AssembleError(
            f"dialogue WAV is invalid or unreadable: {path.name} ({exc})",
            file=path.name,
        ) from exc


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _default_ffmpeg_run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AssembleError(f"ffmpeg failed to run: {exc}") from exc
    return completed.returncode, completed.stdout, completed.stderr


def _format_duration_value(value: float) -> str:
    return f"{float(value):.3f}"


def _srt_time(seconds: float) -> str:
    total_ms = int(round(max(0.0, float(seconds)) * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _parse_resolution(plan: dict) -> tuple[int, int]:
    fmt = plan.get("format") or {}
    match = re.match(r"^\s*(\d+)\s*x\s*(\d+)\s*$", str(fmt.get("resolution") or ""))
    if match:
        return int(match.group(1)), int(match.group(2))
    shots = plan.get("shots") or []
    if shots:
        return int(shots[0].get("width") or 1280), int(shots[0].get("height") or 720)
    raise AssembleError("plan has no format.resolution or shot dimensions")


def _delivery_dimensions(plan: dict) -> tuple[int, int, int, int, str]:
    """Resolve the exact-aspect delivery frame from the plan's render resolution and format."""
    fmt = plan.get("format") or {}
    render_width, render_height = _parse_resolution(plan)
    aspect_ratio = str(fmt.get("aspect_ratio") or "16:9")
    if parse_aspect_ratio(aspect_ratio) is None:
        raise AssembleError(f"plan has invalid format.aspect_ratio: {aspect_ratio!r}")
    explicit = fmt.get("delivery_resolution")
    if explicit:
        match = re.match(r"^\s*(\d+)\s*x\s*(\d+)\s*$", str(explicit))
        if not match:
            raise AssembleError(
                f"plan has invalid format.delivery_resolution: {explicit!r}"
            )
        width, height = int(match.group(1)), int(match.group(2))
        if not aspect_matches(width, height, aspect_ratio):
            raise AssembleError(
                f"plan format.delivery_resolution {width}x{height} does not match "
                f"format.aspect_ratio {aspect_ratio}"
            )
        return width, height, render_width, render_height, aspect_ratio
    width, height = delivery_resolution(render_width, render_height, aspect_ratio)
    if not aspect_matches(width, height, aspect_ratio):
        raise AssembleError(
            f"cannot derive an exact {aspect_ratio} delivery frame from "
            f"{render_width}x{render_height}"
        )
    return width, height, render_width, render_height, aspect_ratio


def normalize_clip_args(
    clip_path: str | Path,
    out_path: str | Path,
    width: int,
    height: int,
    fps: int,
    *,
    has_audio: bool = True,
    ffmpeg_bin: str = "ffmpeg",
    finishing: dict[str, Any] | None = None,
    duration_seconds: float | None = None,
) -> list[str]:
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,fps={fps}"
    )
    if finishing:
        post_filter = finishing_filter(
            finishing, width, height, float(duration_seconds or 0.0)
        )
        if post_filter:
            video_filter = f"{video_filter},{post_filter}"
    if not has_audio:
        # Clip has no audio stream: lay down a silent stereo track so every concat segment and
        # the audio mux see the same 48 kHz AAC layout.
        return [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(clip_path),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-vf",
            video_filter,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(out_path),
        ]
    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(clip_path),
        "-vf",
        video_filter,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out_path),
    ]


def _concat_sequence(
    sequence_files: list[Path],
    concat_list: Path,
    video_only: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    lines = []
    for path in sequence_files:
        quoted = path.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{quoted}'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(video_only),
    ]


def _audio_mux_args(
    video_only: Path,
    final_file: Path,
    audio_sources: list[dict[str, Any]],
    movie: Path,
    expected_duration: float,
    *,
    ffmpeg_bin: str = "ffmpeg",
    native_audio: bool = False,
) -> list[str]:
    if not audio_sources and not native_audio:
        return [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_only),
            "-an",
            "-c",
            "copy",
            str(final_file),
        ]
    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_only)]
    # Native clip audio is muted unless explicitly requested; dialogue is a separate clean
    # stem placed at its shot offset, and music is trimmed/faded to the timeline.
    for source in audio_sources:
        cmd.extend(["-i", str(movie / source["file"])])
    fade_start = max(0.0, expected_duration - FADE_SECONDS)
    duration_text = _format_duration_value(expected_duration)
    filters: list[str] = []
    labels: list[str] = []
    if native_audio:
        native_chain = (
            f"atrim=0:{duration_text},asetpts=PTS-STARTPTS,"
            f"afade=t=out:st={fade_start:.3f}:d={FADE_SECONDS}"
        )
        filters.append(f"[0:a]{native_chain}[a0]")
        labels.append("[a0]")
    for input_index, source in enumerate(audio_sources, start=1):
        chain = f"atrim=0:{duration_text},asetpts=PTS-STARTPTS"
        kind = source.get("kind")
        if kind == "music":
            chain += f",afade=t=out:st={fade_start:.3f}:d={FADE_SECONDS}"
        elif kind == "dialogue":
            offset_ms = int(round(float(source.get("offset_seconds") or 0.0) * 1000))
            chain += f",adelay={offset_ms}|{offset_ms}"
        label = f"[a{input_index}]"
        filters.append(f"[{input_index}:a]{chain}{label}")
        labels.append(label)
    if len(labels) == 1:
        audio_map = labels[0]
    else:
        filters.append(
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:dropout_transition=0[mix]"
        )
        audio_map = "[mix]"
    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "0:v:0",
            "-map",
            audio_map,
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            duration_text,
            str(final_file),
        ]
    )
    return cmd


def build_srt(
    plan: dict,
    brief: dict,
    *,
    included_shots: list[dict[str, Any]] | None = None,
    card_offset: float = 0.0,
) -> str:
    """Return SRT text with one cue per dialogue line in shot order (narration fallback)."""
    shots = included_shots if included_shots is not None else list(plan.get("shots") or [])
    cues: list[tuple[float, float, str]] = []
    offset = float(card_offset)
    for shot in shots:
        duration = float(shot.get("duration_seconds") or 0.0)
        lines = shot.get("audio", {}).get("dialogue") or []
        if lines:
            slot = duration / len(lines)
            for index, line in enumerate(lines):
                start = offset + index * slot
                end = offset + (index + 1) * slot
                text = str(line.get("line") or "").strip()
                if text:
                    cues.append((start, end, text))
        offset += duration
    if not cues:
        narration = (brief.get("words") or {}).get("narration")
        if isinstance(narration, dict):
            lines = narration.get("lines")
            if isinstance(lines, list) and lines:
                narration_text = " ".join(str(line).strip() for line in lines if str(line).strip())
            else:
                narration_text = str(narration.get("text") or "").strip()
        else:
            narration_text = str(narration or "").strip()
        if narration_text:
            first_duration = float(shots[0].get("duration_seconds") or 0.0) if shots else 1.0
            start = float(card_offset)
            cues.append((start, start + max(first_duration, 0.5), narration_text))
    blocks = []
    for index, (start, end, text) in enumerate(cues, start=1):
        blocks.append(f"{index}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n")
    return "\n".join(blocks)


def probe_final(
    path: str | Path,
    expected_duration: float,
    audio_required: bool,
    *,
    ffprobe_bin: str = "ffprobe",
    run: Callable[[list[str]], tuple[int, str, str]] | None = None,
    timeout: float = 120.0,
    expected_width: int | None = None,
    expected_height: int | None = None,
) -> dict[str, Any]:
    """ffprobe gate: mp4 container, video stream, required audio stream, duration and frame size."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    if run is None:
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AssembleError(f"ffprobe failed to run on final cut: {exc}") from exc
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = run(cmd)
    if returncode != 0:
        detail = (stderr or stdout or "").strip() or f"exit {returncode}"
        raise AssembleError(f"ffprobe failed on final cut: {detail}")
    try:
        data = json.loads(stdout)
    except (TypeError, ValueError) as exc:
        raise AssembleError(f"ffprobe returned invalid JSON for final cut: {exc}") from exc

    fmt = data.get("format") if isinstance(data, dict) and isinstance(data.get("format"), dict) else {}
    streams = data.get("streams") if isinstance(data, dict) and isinstance(data.get("streams"), list) else []
    streams = [s for s in streams if isinstance(s, dict)]
    format_name = str(fmt.get("format_name") or "")
    names = [part.strip() for part in format_name.split(",") if part.strip()]
    if "mp4" not in names:
        raise AssembleError(
            f"final cut container expected mp4, got {format_name or 'unknown'}",
            expected="mp4",
            actual=format_name or "unknown",
        )
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    if not video_streams:
        raise AssembleError(
            "final cut missing video stream: expected a video stream, got none",
            expected="video stream",
            actual="none",
        )
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if audio_required and not audio_streams:
        raise AssembleError(
            "final cut missing audio stream: expected an audio stream, got none",
            expected="audio stream",
            actual="none",
        )
    try:
        duration = float(fmt.get("duration"))
    except (TypeError, ValueError):
        duration = 0.0
    expected = float(expected_duration)
    if abs(duration - expected) > DURATION_TOLERANCE_SECONDS:
        raise AssembleError(
            f"final cut duration expected {expected:.2f}s, got {duration:.2f}s",
            expected=expected,
            actual=duration,
        )
    video = video_streams[0]
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    if expected_width is not None and expected_height is not None:
        if width != int(expected_width) or height != int(expected_height):
            raise AssembleError(
                f"final cut resolution expected {expected_width}x{expected_height}, "
                f"got {width}x{height}",
                expected=f"{expected_width}x{expected_height}",
                actual=f"{width}x{height}",
            )
    return {
        "format_name": format_name,
        "duration": duration,
        "has_video": True,
        "has_audio": bool(audio_streams),
        "video_codec": str(video.get("codec_name") or ""),
        "audio_codec": str(audio_streams[0].get("codec_name") or "") if audio_streams else None,
        "width": width,
        "height": height,
    }


def assemble_movie(
    movie_dir: str | Path,
    *,
    allow_partial: bool = False,
    no_music: bool = False,
    native_audio: bool = False,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    run_ffmpeg: Callable[[list[str]], tuple[int, str, str]] | None = None,
    probe_fn: Callable[[Path, float, bool], dict] | None = None,
    config: Any | None = None,
    asr_runner: Callable[[list[str], float], Any] | None = None,
    asr_decode_runner: Callable[[list[str], float], Any] | None = None,
) -> dict[str, Any]:
    """Assemble shots in plan order into final/<slug>.mp4 with cards, audio, subtitles, manifest."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    brief_path = movie / "brief.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(f"plan.yaml not found in {movie}; run `minimax_movies plan` first")
    if not brief_path.is_file():
        raise FileNotFoundError(f"brief.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise AssembleError(f"plan.yaml in {movie} must be a mapping")
    brief = load_brief(brief_path)
    deliverable = brief.get("deliverable") or {}
    look = brief.get("look") or {}
    words = brief.get("words") or {}
    sound = brief.get("sound") or {}
    music = sound.get("music") or {}

    slug = str((brief.get("movie") or {}).get("slug") or movie.name)
    title = str((brief.get("movie") or {}).get("title") or plan.get("title") or slug)
    palette = str(look.get("palette") or "")
    style = str(look.get("style") or "")

    finished: list[tuple[dict[str, Any], Path]] = []
    unfinished: list[str] = []
    for shot in plan.get("shots") or []:
        if not isinstance(shot, dict):
            continue
        shot_id = str(shot.get("id"))
        meta_path = movie / "shots" / shot_id / "shot.json"
        clip_path = movie / "shots" / shot_id / "clip.mp4"
        status = None
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    status = loaded.get("status")
            except ValueError:
                status = None
        if status == "done" and clip_path.is_file() and clip_path.stat().st_size > 0:
            finished.append((shot, clip_path))
        else:
            unfinished.append(shot_id)
    if unfinished and not allow_partial:
        raise AssembleError(
            "refusing to assemble: unfinished shots: "
            f"{', '.join(unfinished)} (pass --allow-partial for a work-in-progress cut)"
        )
    if not finished:
        raise AssembleError("refusing to assemble: no finished shots")
    included = finished

    qa_gate_records: list[dict[str, Any]] = []
    for gate in plan.get("qa_gates") or []:
        gate_name = str(gate)
        if gate_name == "voice":
            report_path = movie / "audio" / "voice_qa.json"
            expected_status = "passed"
        elif gate_name in {"reference", "motion", "emotion"}:
            for shot, _clip in included:
                shot_id = str(shot["id"])
                path = movie / "shots" / shot_id / f"{gate_name}_qa.json"
                if not path.is_file():
                    raise AssembleError(
                        f"QA gate {gate_name} requires shots/{shot_id}/{gate_name}_qa.json "
                        f"(run `minimax_movies {gate_name}-qa {movie_dir}` first)"
                    )
                try:
                    report = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise AssembleError(
                        f"QA gate {gate_name} report unreadable for shot {shot_id}: {exc}"
                    ) from exc
                if not isinstance(report, dict) or report.get("status") != "passed":
                    raise AssembleError(
                        f"QA gate {gate_name} failed for shot {shot_id}: "
                        f"status={report.get('status') if isinstance(report, dict) else None!r}"
                    )
                qa_gate_records.append(
                    {"gate": gate_name, "shot": shot_id, "file": f"shots/{shot_id}/{gate_name}_qa.json", "status": "passed"}
                )
            continue
        else:
            raise AssembleError(f"unknown render.qa_gates entry: {gate_name!r}")
        if not report_path.is_file():
            raise AssembleError(
                f"QA gate {gate_name} requires audio/voice_qa.json "
                f"(run `minimax_movies voice-qa {movie_dir}` first)"
            )
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AssembleError(f"QA gate {gate_name} report unreadable: {exc}") from exc
        if not isinstance(report, dict) or report.get("status") != expected_status:
            raise AssembleError(
                f"QA gate {gate_name} failed: status={report.get('status') if isinstance(report, dict) else None!r}"
            )
        qa_gate_records.append(
            {"gate": gate_name, "file": "audio/voice_qa.json", "status": "passed"}
        )

    width, height, render_width, render_height, aspect_ratio = _delivery_dimensions(plan)
    fps = int((plan.get("format") or {}).get("fps") or 24)
    final_dir = movie / "final"
    work_dir = final_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_args: list[dict[str, Any]] = []
    runner = run_ffmpeg or _default_ffmpeg_run

    def run_step(step: str, args: list[str], *, label: str | None = None) -> None:
        ffmpeg_args.append({"step": step, "args": list(args)})
        returncode, stdout, stderr = runner(args)
        if returncode != 0:
            detail = (stderr or stdout or "").strip() or f"exit {returncode}"
            raise AssembleError(f"ffmpeg {label or step} failed: {detail}")

    cards: list[dict[str, Any]] = []
    want_title_card = bool(deliverable.get("title_cards"))
    want_credits = bool(deliverable.get("credits"))
    if want_title_card:
        out = work_dir / "title_card.mp4"
        args = title_card_args(
            title, palette, style, width, height, fps, out, ffmpeg_bin=ffmpeg_bin
        )
        run_step("title_card", args)
        cards.append(
            {
                "kind": "title",
                "file": "final/work/title_card.mp4",
                "duration_seconds": TITLE_CARD_DURATION,
            }
        )
    if want_credits:
        out = work_dir / "credits_card.mp4"
        args = credits_card_args(
            title, palette, style, width, height, fps, out, ffmpeg_bin=ffmpeg_bin
        )
        run_step("credits_card", args)
        cards.append(
            {
                "kind": "credits",
                "file": "final/work/credits_card.mp4",
                "duration_seconds": CREDITS_CARD_DURATION,
            }
        )
    card_duration_total = sum(float(c["duration_seconds"]) for c in cards)

    normalized_files: list[Path] = []
    shot_records: list[dict[str, Any]] = []
    for shot, clip_path in included:
        shot_id = str(shot["id"])
        out = work_dir / f"norm_{shot_id}.mp4"
        meta_path = movie / "shots" / shot_id / "shot.json"
        has_audio = False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            has_audio = bool((meta.get("clip") or {}).get("has_audio"))
        except (OSError, ValueError, AttributeError):
            has_audio = False
        args = normalize_clip_args(
            clip_path,
            out,
            width,
            height,
            fps,
            has_audio=has_audio,
            ffmpeg_bin=ffmpeg_bin,
            finishing=plan.get("finishing"),
            duration_seconds=float(shot.get("duration_seconds") or 0.0),
        )
        run_step("normalize", args, label=f"normalize {shot_id}")
        normalized_files.append(out)
        shot_records.append(
            {
                "shot": shot_id,
                "file": f"shots/{shot_id}/clip.mp4",
                "normalized": f"final/work/norm_{shot_id}.mp4",
                "duration_seconds": float(shot.get("duration_seconds") or 0.0),
            }
        )

    sequence_files: list[Path] = []
    if want_title_card:
        sequence_files.append(work_dir / "title_card.mp4")
    sequence_files.extend(normalized_files)
    if want_credits:
        sequence_files.append(work_dir / "credits_card.mp4")
    concat_list = work_dir / "concat.txt"
    video_only = work_dir / "video_only.mp4"
    concat_args = _concat_sequence(
        sequence_files, concat_list, video_only, ffmpeg_bin=ffmpeg_bin
    )
    run_step("concat", concat_args)

    title_card_offset = TITLE_CARD_DURATION if want_title_card else 0.0
    audio_sources: list[dict[str, Any]] = []
    music_enabled = bool(music.get("enabled"))
    if music_enabled and not no_music:
        music_rel = "audio/music.wav"
        music_path = movie / music_rel
        if not music_path.is_file() or music_path.stat().st_size <= 0:
            raise AssembleError(
                f"missing required audio file: {music_rel} "
                "(pass --no-music to assemble without music)",
                file=music_rel,
            )
        audio_sources.append({"kind": "music", "file": music_rel})
    offset = title_card_offset
    dialogue_checks: list[dict[str, Any]] = []
    for shot, _clip in included:
        shot_id = str(shot["id"])
        duration = float(shot.get("duration_seconds") or 0.0)
        if shot.get("audio", {}).get("dialogue"):
            dialogue_rel = f"shots/{shot_id}/dialogue.wav"
            dialogue_path = movie / dialogue_rel
            if not dialogue_path.is_file() or dialogue_path.stat().st_size <= 0:
                raise AssembleError(
                    f"missing required audio file: {dialogue_rel} (dialogue for shot {shot_id})",
                    shot=shot_id,
                    file=dialogue_rel,
                )
            dialogue_duration = _wav_duration_seconds(dialogue_path)
            if dialogue_duration > duration + DIALOGUE_DURATION_TOLERANCE_SECONDS:
                raise AssembleError(
                    f"dialogue for shot {shot_id} extends beyond timeline: "
                    f"dialogue {dialogue_duration:.3f}s > shot {duration:.3f}s",
                    shot=shot_id,
                    file=dialogue_rel,
                    expected=duration,
                    actual=dialogue_duration,
                )
            end_seconds = offset + dialogue_duration
            check = {
                "shot": shot_id,
                "file": dialogue_rel,
                "offset_seconds": round(offset, 3),
                "duration_seconds": round(dialogue_duration, 3),
                "end_seconds": round(end_seconds, 3),
                "shot_duration_seconds": round(duration, 3),
                "contained": True,
            }
            dialogue_checks.append(check)
            audio_sources.append(
                {
                    "kind": "dialogue",
                    "shot": shot_id,
                    "file": dialogue_rel,
                    "offset_seconds": round(offset, 3),
                    "duration_seconds": round(dialogue_duration, 3),
                    "end_seconds": round(end_seconds, 3),
                    "contained": True,
                }
            )
        offset += duration

    # sort audio sources so music comes first, dialogue in shot order, regardless of check order
    audio_sources.sort(key=lambda s: 0 if s["kind"] == "music" else 1)
    audio_required = bool(audio_sources) or bool(native_audio)
    expected_duration = round(
        sum(float(s.get("duration_seconds") or 0.0) for s, _clip in included)
        + card_duration_total,
        3,
    )
    final_file = final_dir / f"{slug}.mp4"
    mux_args = _audio_mux_args(
        video_only,
        final_file,
        audio_sources,
        movie,
        expected_duration,
        ffmpeg_bin=ffmpeg_bin,
        native_audio=native_audio,
    )
    run_step("audio_mux", mux_args)
    if not final_file.is_file() or final_file.stat().st_size <= 0:
        raise AssembleError(f"ffmpeg audio_mux produced no final cut: {final_file}")

    subtitles_info: dict[str, Any] | None = None
    narration = words.get("narration")
    if isinstance(narration, dict):
        narration_lines = narration.get("lines")
        if isinstance(narration_lines, list) and narration_lines:
            narration_text = " ".join(
                str(line).strip() for line in narration_lines if str(line).strip()
            )
        else:
            narration_text = str(narration.get("text") or "").strip()
    else:
        narration_text = str(narration or "").strip()
    has_dialogue = any(shot.get("audio", {}).get("dialogue") for shot, _clip in included)
    if bool(deliverable.get("subtitles")) and (has_dialogue or narration_text):
        srt_text = build_srt(
            plan,
            brief,
            included_shots=[shot for shot, _clip in included],
            card_offset=title_card_offset,
        )
        cues = [block for block in srt_text.strip().split("\n\n") if block.strip()]
        srt_path = final_dir / f"{slug}.srt"
        _atomic_write_text(srt_path, srt_text)
        subtitles_info = {
            "file": f"final/{slug}.srt",
            "cues": len(cues),
        }

    asr_info: dict[str, Any] | None = None
    try:
        if probe_fn is not None:
            probe_stats = probe_fn(final_file, expected_duration, audio_required)
        else:
            probe_stats = probe_final(
                final_file,
                expected_duration,
                audio_required,
                ffprobe_bin=ffprobe_bin,
                expected_width=width,
                expected_height=height,
            )
        if isinstance(probe_stats, dict) and (
            probe_stats.get("width") is not None or probe_stats.get("height") is not None
        ):
            actual_width = int(probe_stats.get("width") or 0)
            actual_height = int(probe_stats.get("height") or 0)
            if actual_width != width or actual_height != height:
                raise AssembleError(
                    f"final cut resolution expected {width}x{height}, "
                    f"got {actual_width}x{actual_height}",
                    expected=f"{width}x{height}",
                    actual=f"{actual_width}x{actual_height}",
                )
        if config is not None and dialogue_checks:
            from minimax_movies.audio.asr import load_asr_config, verify_final_dialogue

            if load_asr_config(config) is not None:
                asr_info = verify_final_dialogue(
                    final_file,
                    [shot for shot, _clip in included],
                    dialogue_checks,
                    config,
                    decode_runner=asr_decode_runner,
                    asr_runner=asr_runner,
                    ffmpeg_bin=ffmpeg_bin,
                )
    except (AssembleError, AudioError):
        if final_file.is_file():
            final_file.unlink()
        if subtitles_info is not None:
            srt_path = final_dir / f"{slug}.srt"
            if srt_path.is_file():
                srt_path.unlink()
        raise
    if probe_fn is not None and probe_stats is None:
        probe_stats = {}

    manifest = {
        "schema_version": 1,
        "movie": slug,
        "title": title,
        "allow_partial": bool(allow_partial),
        "unfinished_shots": unfinished,
        "shots": shot_records,
        "cards": cards,
        "card_duration_seconds": round(card_duration_total, 3),
        "audio_required": audio_required,
        "audio_sources": audio_sources,
        "dialogue_checks": dialogue_checks,
        "asr": asr_info,
        "qa_gates": qa_gate_records,
        "finishing": plan.get("finishing"),
        "native_audio": {
            "included": bool(native_audio),
            "source": "final/work/video_only.mp4",
            "muted_by_default": not bool(native_audio),
        },
        "no_music": bool(no_music),
        "framing": {
            "aspect_ratio": aspect_ratio,
            "render_resolution": f"{render_width}x{render_height}",
            "delivery_resolution": f"{width}x{height}",
            "exact_aspect": True,
            "padded_from_render": f"{render_width}x{render_height}" != f"{width}x{height}",
        },
        "ffmpeg_args": ffmpeg_args,
        "subtitles": subtitles_info,
        "expected_duration_seconds": expected_duration,
        "output": {
            "file": f"final/{slug}.mp4",
            "sha256": _sha256_file(final_file),
            "duration_seconds": float(probe_stats.get("duration") or 0.0),
            "expected_duration_seconds": expected_duration,
        },
        "probe": probe_stats,
    }
    _atomic_write_text(final_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    return manifest
