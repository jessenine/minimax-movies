"""Command line interface: python -m minimax_movies <command>."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from minimax_movies.brief import BriefError, brief_digest, check_brief, load_brief, write_brief
from minimax_movies.errors import (
    AssembleError,
    AudioError,
    BenchError,
    CapabilityError,
    CharacterLockError,
    ClipProbeError,
    QaError,
    QaUnavailable,
    ShootError,
    SourceError,
    StoryboardError,
    ViewerError,
    WorkerError,
)
from minimax_movies.interview import session
from minimax_movies.interview.question_bank import QuestionBankError, load_question_bank
from minimax_movies.plan.compiler import PlanError, compile_plan, plan_yaml, render_plan_md


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minimax_movies",
        description="Movie studio: describe a movie, be interviewed, get a confirmed brief and render it in ComfyUI.",
    )
    sub = parser.add_subparsers(dest="command")

    interview = sub.add_parser("interview", help="run the movie interview")
    isub = interview.add_subparsers(dest="interview_command")

    p_next = isub.add_parser("next", help="show up to 3 open questions with proposed defaults")
    p_next.add_argument("brief", help="path to movies/<slug>/brief.yaml")
    p_next.add_argument("--limit", type=int, default=None, help="max questions (default: bank batch_size)")

    p_answer = isub.add_parser("answer", help="record an answer, or accept the proposed default")
    p_answer.add_argument("brief", help="path to movies/<slug>/brief.yaml")
    p_answer.add_argument("slot", help="slot id / dotted key (e.g. movie.title, characters[0].appearance_anchors)")
    p_answer.add_argument("value", nargs="?", help="answer value (omit with --default)")
    p_answer.add_argument("--default", action="store_true", help="accept the proposed default (source: default)")

    p_summary = isub.add_parser("summary", help="print the creative-contract echo")
    p_summary.add_argument("brief", help="path to movies/<slug>/brief.yaml")

    brief = sub.add_parser("brief", help="brief gate")
    bsub = brief.add_subparsers(dest="brief_command")
    p_check = bsub.add_parser("check", help="validate a brief; exit 1 and list every gap")
    p_check.add_argument("brief", help="path to movies/<slug>/brief.yaml")

    sources = sub.add_parser("sources", help="source material intake (files and links)")
    ssub = sources.add_subparsers(dest="sources_command")
    p_ingest = ssub.add_parser("ingest", help="copy local files / download links into sources/")
    p_ingest.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_drop = ssub.add_parser("drop", help="mark a source dropped so it no longer blocks the brief")
    p_drop.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_drop.add_argument("source_id", help="source id, e.g. src-001")
    p_anchors = ssub.add_parser("anchors", help="propose appearance anchors from character reference images")
    p_anchors.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_anchors.add_argument("character", help="character name")
    p_anchors.add_argument("--accept", action="store_true", help="write the proposed anchors to the brief")

    references = sub.add_parser("references", help="build and validate character reference packages")
    references.add_argument("movie_dir", help="movie folder containing brief.yaml and sources/")

    plan_parser = sub.add_parser("plan", help="compile a confirmed brief into plan.yaml + plan.md")
    plan_parser.add_argument("target", help="movie folder with brief.yaml, or a brief.yaml file with --out-dir")
    plan_parser.add_argument("--out-dir", help="output folder for a standalone brief (plan.yaml, plan.md)")
    plan_parser.add_argument("--force", action="store_true", help="recompile even when the brief changed since plan.yaml")
    plan_parser.add_argument(
        "--continuity",
        choices=["independent", "previous-frame"],
        default="independent",
        help="previous-frame chains each shot's first frame from the previous clip's last frame",
    )

    doctor = sub.add_parser("doctor", help="check worker config and live worker health")
    doctor.add_argument("--live", action="store_true", help="probe the primary ComfyUI worker over HTTP")
    doctor.add_argument("--url", default=None, help="override the primary worker URL (for tests)")
    doctor.add_argument("--overflow-url", default=None, help="override the overflow worker URL (for tests)")
    doctor.add_argument("--write", default=None, help="write the capability snapshot JSON to this path")

    storyboard = sub.add_parser("storyboard", help="render storyboard stills from the plan")
    storyboard.add_argument("movie_dir", help="movie folder containing brief.yaml and plan.yaml")
    storyboard.add_argument("--force", action="store_true", help="re-render stills even when digest matches manifest")
    storyboard.add_argument("--url", default=None, help="override the primary worker URL (for tests)")
    storyboard.add_argument("--overflow-url", default=None, help="override the overflow worker URL (for tests)")
    storyboard.add_argument(
        "--continuity-lock",
        action="store_true",
        help="require ready character reference packages before rendering and run sequence QA after",
    )

    shoot = sub.add_parser("shoot", help="render MiniMax H3 shot clips from the plan")
    shoot.add_argument("movie_dir", help="movie folder containing plan.yaml, storyboard/ and capabilities.json")
    shoot.add_argument("--force", action="store_true", help="re-render shots even when shot.json digest matches")
    shoot.add_argument("--only", default=None, help="render only this shot id (e.g. s02)")
    shoot.add_argument("--qa", action="store_true", help="run vision QA contact sheet + judge and bounded retry after each download")
    shoot.add_argument("--qa-strict", action="store_true", help="exit non-zero when QA is unavailable for any shot")
    shoot.add_argument("--url", default=None, help="override the primary worker URL (for tests)")

    assemble = sub.add_parser("assemble", help="concatenate shots, mux audio and probe the final cut")
    assemble.add_argument("movie_dir", help="movie folder with plan.yaml and finished shots/")
    assemble.add_argument("--allow-partial", action="store_true", help="build a work-in-progress cut from finished shots")
    assemble.add_argument("--no-music", action="store_true", help="assemble without music even when the brief enables it")
    assemble.add_argument("--native-audio", action="store_true", help="opt in to mixing generated native clip audio (muted by default)")

    music = sub.add_parser("music", help="render the MiniMax Music 3 bed and expose dialogue tracks")
    music.add_argument("movie_dir", help="movie folder containing brief.yaml and plan.yaml")
    music.add_argument("--force", action="store_true", help="re-render music even when input digest matches")
    music.add_argument("--url", default=None, help="override the primary worker URL (for tests)")

    status = sub.add_parser("status", help="list every shot and its pipeline state")
    status.add_argument("movie_dir", help="movie folder containing plan.yaml")
    status.add_argument("--json", action="store_true", help="print the structured report as JSON")

    viewer = sub.add_parser("viewer", help="generate a static HTML storyboard viewer for a movie workspace")
    viewer.add_argument("movie_dir", help="movie folder containing plan.yaml")
    viewer.add_argument("--out", default=None, help="HTML output path (default movies/<slug>/viewer/index.html)")

    mcp = sub.add_parser("mcp", help="run the read-only MCP stdio server (JSON-RPC on stdin/stdout)")

    bench = sub.add_parser("bench", help="evaluate a benchmark suite of briefs and rendered artifacts")
    bench.add_argument("suite", help="benchmark suite folder with suite.yaml (or the suite.yaml file)")
    bench.add_argument("--movies-root", default="movies", help="root holding movie workspaces")
    bench.add_argument("--out", default=None, help="folder for report.json and report.md")
    bench.add_argument("--no-rubric", action="store_true", help="skip the VLM rubric judge")

    for name, help_text in (
        ("reference-qa", "compare rendered clip against original character/style references"),
        ("motion-qa", "verify a rendered clip against its physical motion contract"),
        ("emotion-qa", "verify observed emotional progression against the target curve"),
    ):
        qa_parser = sub.add_parser(name, help=help_text)
        qa_parser.add_argument("movie_dir", help="movie folder containing plan.yaml, brief.yaml and shots/")
        qa_parser.add_argument("--shot", default=None, help="shot id (default: first shot with a clip)")
        if name == "reference-qa":
            qa_parser.add_argument("--min-score", type=float, default=6.0, help="minimum category score 0-10")
        if name == "emotion-qa":
            qa_parser.add_argument("--tolerance", type=float, default=0.25, help="max cheerfulness/unease delta")

    voice_qa = sub.add_parser("voice-qa", help="analyze dialogue performance, pronunciation and reference similarity")
    voice_qa.add_argument("movie_dir", help="movie folder containing plan.yaml, brief.yaml and dialogue stem")
    voice_qa.add_argument("--no-asr", action="store_true", help="skip ASR transcript/pronunciation check")

    return parser


def _load_brief(path: str) -> dict:
    return load_brief(Path(path))


def _interview(args: argparse.Namespace) -> int:
    if args.interview_command is None:
        print("usage: minimax_movies interview {next,answer,summary} <brief>", file=sys.stderr)
        return 2
    bank = load_question_bank()

    if args.interview_command == "next":
        brief = _load_brief(args.brief)
        questions = session.next_questions(brief, bank, limit=args.limit)
        if not questions:
            print(
                "No open questions - the brief is ready for confirmation (interview summary)."
            )
            return 0
        for number, question in enumerate(questions, 1):
            marker = "required" if question.slot.required else "optional"
            print(f"[{number}] {question.instance_id} ({marker})")
            print(f"    question: {question.question}")
            print(f"    why: {question.slot.why}")
            print(f"    default: {question.display_default()}")
        return 0

    if args.interview_command == "answer":
        brief = _load_brief(args.brief)
        if args.default and args.value is not None:
            print("error: give a value or --default, not both", file=sys.stderr)
            return 2
        if not args.default and args.value is None:
            print("error: give a value or --default", file=sys.stderr)
            return 2
        concrete, value, source = session.answer(
            brief, bank, args.slot, raw_value=args.value, use_default=args.default
        )
        write_brief(args.brief, brief)
        print(f"{concrete}: {session.fmt_value(value)} (source: {source})")
        return 0

    if args.interview_command == "summary":
        brief = _load_brief(args.brief)
        print(session.summary(brief, bank))
        return 0

    print(f"error: unknown interview command: {args.interview_command}", file=sys.stderr)
    return 2


def _brief(args: argparse.Namespace) -> int:
    if args.brief_command is None:
        print("usage: minimax_movies brief check <brief>", file=sys.stderr)
        return 2
    if args.brief_command == "check":
        bank = load_question_bank()
        brief = _load_brief(args.brief)
        gaps = check_brief(brief, bank)
        if gaps:
            print(f"brief check failed: {args.brief}")
            for gap in gaps:
                print(f"  - {gap}")
            return 1
        print(f"brief check: ok - {args.brief}")
        return 0
    print(f"error: unknown brief command: {args.brief_command}", file=sys.stderr)
    return 2


def _sources(args: argparse.Namespace) -> int:
    if args.sources_command is None:
        print("usage: minimax_movies sources {ingest,drop,anchors} <movie_dir>", file=sys.stderr)
        return 2
    from minimax_movies.sources import anchors as anchors_mod
    from minimax_movies.sources import intake as intake_mod

    if args.sources_command == "ingest":
        entries = intake_mod.ingest(args.movie_dir)
        unresolved = [e for e in entries if e["status"] == "unresolved"]
        for entry in entries:
            if entry["status"] == "ingested":
                print(
                    f"ingested {entry['id']} {entry['role']} -> {entry['local']} "
                    f"({entry['kind']}, {entry['size_bytes']} bytes)"
                )
            elif entry["status"] == "dropped":
                print(f"dropped  {entry['id']} {entry['origin']}")
            else:
                print(f"unresolved {entry['id']} {entry['origin']}: {entry['reason']}")
        if unresolved:
            print(
                "unresolved sources block the brief gate; fix them or run `sources drop <movie_dir> <id>`",
                file=sys.stderr,
            )
            return 1
        print("sources ingest: ok")
        return 0

    if args.sources_command == "drop":
        entry = intake_mod.drop_source(args.movie_dir, args.source_id)
        print(f"dropped {entry['id']} {entry['origin']}")
        return 0

    if args.sources_command == "anchors":
        proposal = anchors_mod.propose_anchors(args.movie_dir, args.character)
        print(f"anchors for {proposal.character} (backend: {proposal.backend}):")
        for anchor in proposal.anchors:
            print(f"  - {anchor}")
        if args.accept:
            anchors_mod.apply_anchors(
                args.movie_dir, proposal.character, proposal.anchors, proposal.backend
            )
            print("accepted: written to the brief with provenance derived-from-reference")
        return 0

    print(f"error: unknown sources command: {args.sources_command}", file=sys.stderr)
    return 2


def _plan(args: argparse.Namespace) -> int:
    import yaml

    target = Path(args.target)
    if target.is_dir():
        brief_path = target / "brief.yaml"
        out_dir = target
    elif target.is_file():
        brief_path = target
        if not args.out_dir:
            print(
                "error: planning a standalone brief requires --out-dir",
                file=sys.stderr,
            )
            return 1
        out_dir = Path(args.out_dir)
    else:
        print(f"error: target not found: {target}", file=sys.stderr)
        return 1

    bank = load_question_bank()
    brief = load_brief(brief_path)
    gaps = check_brief(brief, bank)
    if gaps:
        print(f"plan refused: brief check failed for {brief_path}")
        for gap in gaps:
            print(f"  - {gap}")
        return 1

    digest = brief_digest(brief)
    plan_path = out_dir / "plan.yaml"
    if plan_path.is_file() and not args.force:
        try:
            existing = yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            existing = {}
        if existing.get("brief_digest") != digest:
            print(
                "error: brief changed since plan.yaml was compiled; re-run with --force",
                file=sys.stderr,
            )
            return 1
        existing_continuity = str(existing.get("continuity") or "independent")
        if existing_continuity != args.continuity:
            print(
                f"error: plan.yaml was compiled with continuity={existing_continuity}; "
                "re-run with --force to change continuity",
                file=sys.stderr,
            )
            return 1

    plan = compile_plan(brief, bank, continuity=args.continuity)
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(plan_yaml(plan), encoding="utf-8")
    md_path = out_dir / "plan.md"
    md_path.write_text(render_plan_md(plan), encoding="utf-8")
    print(
        f"plan: wrote {plan_path} and {md_path} "
        f"({len(plan['shots'])} shots, {plan['total_duration_seconds']} s, engine {plan['engine']})"
    )
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from minimax_movies import vision as base_vision
    from minimax_movies.comfy.capability import probe_capabilities
    from minimax_movies.comfy.client import ComfyClient
    from minimax_movies.comfy.workers import WorkerConfigError, load_workers_config

    try:
        cfg = load_workers_config()
        vision_backends = base_vision.load_vision_backends(config={"vision_qa": cfg.vision_qa})
    except (WorkerConfigError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    primary = cfg.primary
    if not args.live:
        print(
            f"doctor: primary {primary.name} {primary.base_url} "
            f"(role {primary.role}, required_for_release={primary.required_for_release})"
        )
        overflow = cfg.overflow
        if overflow is not None:
            print(
                f"doctor: overflow {overflow.name} {overflow.base_url} "
                f"(required_for_release={overflow.required_for_release})"
            )
        for backend in vision_backends:
            print(
                f"doctor: vision_qa {backend['name']} {backend['url']} "
                f"(model {backend['model']}, kind {backend['kind']}, "
                f"max_images {backend['max_images_per_request']})"
            )
        print("doctor: offline config ok (use --live to probe the primary worker)")
        return 0

    client = ComfyClient.from_config(cfg)
    client.retry = 0  # a health probe should fail fast, not retry
    if args.url:
        client.base_url = args.url.rstrip("/")

    overflow_client = None
    if cfg.overflow is not None:
        overflow_url = (args.overflow_url or cfg.overflow.base_url).rstrip("/")
        overflow_client = ComfyClient(overflow_url, timeout=2.0, retry=0)

    snapshot = probe_capabilities(client, cfg, overflow_client=overflow_client)
    nodes_present = snapshot["nodes_present"]
    present = sum(1 for value in nodes_present.values() if value)
    total = len(nodes_present)
    choice_count = sum(len(vals) for node in snapshot["model_choices"].values() for vals in node.values())
    vram_total = snapshot["vram_total"]
    print("doctor: live probe ok")
    print(f"ComfyUI version: {snapshot['comfyui_version']}")
    print(f"GPU: {snapshot['gpu']}")
    print(f"VRAM: {snapshot['vram_gb']:.1f} GB ({vram_total} bytes total)")
    print(f"nodes: {snapshot['node_count']}")
    print(f"required nodes: {present}/{total} present")
    print(f"model choices: {choice_count}")
    overflow_info = snapshot.get("overflow")
    if overflow_info is not None:
        if overflow_info.get("reachable"):
            print(
                f"overflow {overflow_info['worker']}: reachable "
                f"(ComfyUI {overflow_info.get('comfyui_version')})"
            )
        else:
            print(
                f"warning: overflow worker {overflow_info['worker']} unreachable: "
                f"{overflow_info.get('detail')}",
                file=sys.stderr,
            )
            print(f"overflow {overflow_info['worker']}: unreachable (warning only)")

    vision_results = base_vision.probe_vision_backends(vision_backends)
    snapshot["vision_backends"] = vision_results
    for result in vision_results:
        if result.get("reachable") and result.get("model_present"):
            print(
                f"vision_qa {result['name']}: reachable "
                f"(model {result.get('model', 'unknown')})"
            )
        elif result.get("reachable"):
            print(
                f"warning: vision_qa {result['name']} reachable but model not listed: "
                f"{result.get('detail')}",
                file=sys.stderr,
            )
            print(f"vision_qa {result['name']}: model missing (warning only)")
        else:
            print(
                f"warning: vision_qa {result['name']} unreachable: {result.get('detail')}",
                file=sys.stderr,
            )
            print(f"vision_qa {result['name']}: unreachable (warning only)")

    if args.write:
        write_path = Path(args.write)
        repo_root = Path(__file__).resolve().parents[1]
        resolved = write_path.resolve()
        if resolved == repo_root or resolved.parent == repo_root:
            print(
                "error: refusing to write capabilities snapshot to the repo root; "
                "choose a path under .cache/ or movies/<slug>/",
                file=sys.stderr,
            )
            return 1
        write_path.parent.mkdir(parents=True, exist_ok=True)
        write_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
        print(f"capabilities snapshot: wrote {write_path}")
    return 0


def _references(args: argparse.Namespace) -> int:
    from minimax_movies.characters.reference import build_character_packages

    package = build_character_packages(args.movie_dir, write=True)
    if not package["ready"]:
        gaps = package.get("gaps") or []
        print("references check failed:")
        for gap in gaps:
            print(f"  - {gap}")
        return 1
    names = ", ".join((package.get("characters") or {}).keys())
    print(f"references check: ok ({names}) -> {package.get('file')}")
    return 0


def _storyboard(args: argparse.Namespace) -> int:
    from minimax_movies.comfy.client import ComfyClient
    from minimax_movies.comfy.workers import load_workers_config
    from minimax_movies.storyboard.stills import run_storyboard

    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    if args.url:
        client.base_url = args.url.rstrip("/")
    overflow_client = None
    if cfg.overflow is not None:
        overflow_url = (args.overflow_url or cfg.overflow.base_url).rstrip("/")
        overflow_client = ComfyClient(overflow_url, timeout=2.0, retry=0)
    manifest = run_storyboard(
        args.movie_dir,
        client,
        cfg,
        force=args.force,
        overflow_client=overflow_client,
        continuity_lock=bool(getattr(args, "continuity_lock", False)),
    )
    print(
        f"storyboard: {len(manifest['shots'])} shots ready in "
        f"{Path(args.movie_dir) / 'storyboard'}"
    )
    return 0


def _shoot(args: argparse.Namespace) -> int:
    from minimax_movies.comfy.client import ComfyClient
    from minimax_movies.comfy.workers import load_workers_config
    from minimax_movies.shoot.runner import run_shots

    cfg = load_workers_config()
    shot_worker = cfg.shot_worker
    if shot_worker.kind == "h3-metal" and not args.url:
        client = None
    else:
        client = ComfyClient.from_config(cfg)
        if args.url:
            client.base_url = args.url.rstrip("/")
    result = run_shots(
        args.movie_dir,
        client,
        cfg,
        force=args.force,
        only=args.only,
        qa=args.qa,
        qa_strict=args.qa_strict,
    )
    if args.qa:
        unavailable = [e for e in result["shots"] if e.get("status") == "qa_unavailable"]
        qa_failed = [e for e in result["shots"] if e.get("status") == "qa_failed"]
        for entry in unavailable:
            meta = entry.get("meta") or {}
            qa_meta = meta.get("qa") or {}
            tried = ", ".join(qa_meta.get("attempted_backends") or [])
            print(
                f"warning: shot {entry['shot']} status qa_unavailable "
                f"(backends tried: {tried or 'none'})",
                file=sys.stderr,
            )
        for entry in qa_failed:
            print(f"warning: shot {entry['shot']} status qa_failed", file=sys.stderr)
        if args.qa_strict and unavailable:
            names = ", ".join(e["shot"] for e in unavailable)
            print(f"error: QA unavailable for shot(s): {names}", file=sys.stderr)
            return 1
    print(
        f"shoot: {len(result['shots'])} shot(s) ready in {Path(args.movie_dir) / 'shots'}"
    )
    return 0


def _assemble(args: argparse.Namespace) -> int:
    from minimax_movies.assemble.cut import assemble_movie
    from minimax_movies.comfy.workers import load_workers_config

    manifest = assemble_movie(
        args.movie_dir,
        allow_partial=args.allow_partial,
        no_music=args.no_music,
        native_audio=args.native_audio,
        config=load_workers_config(),
    )
    output = Path(args.movie_dir) / manifest["output"]["file"]
    duration = float(manifest["probe"].get("duration") or 0.0)
    print(
        f"assemble: wrote {output} ({duration:.2f}s, {len(manifest['shots'])} shots, "
        f"{len(manifest['cards'])} cards, sha256 {manifest['output']['sha256'][:12]})"
    )
    return 0


def _music(args: argparse.Namespace) -> int:
    from minimax_movies.audio.dialogue import run_dialogue
    from minimax_movies.audio.music import run_music
    from minimax_movies.comfy.client import ComfyClient
    from minimax_movies.comfy.workers import load_workers_config

    cfg = load_workers_config()
    client = ComfyClient.from_config(cfg)
    if args.url:
        client.base_url = args.url.rstrip("/")
    manifest = run_music(args.movie_dir, client, cfg, force=args.force)
    dialogue_manifest = None
    if (Path(args.movie_dir) / "plan.yaml").is_file():
        dialogue_manifest = run_dialogue(args.movie_dir, cfg)
    if manifest.get("status") == "disabled":
        print("music: disabled; audio/music.json records the no-op")
    else:
        print(
            f"music: {manifest['file']} ({manifest['duration_seconds']:g}s, "
            f"sha256 {manifest['digest'][:12]})"
        )
    if dialogue_manifest is not None:
        print(f"dialogue: {len(dialogue_manifest['shots'])} shot(s) with dialogue expectations")
    return 0


def _status(args: argparse.Namespace) -> int:
    from minimax_movies.status.report import build_status, format_status

    report = build_status(args.movie_dir)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_status(report))
    return 0


def _qa_shot_and_clip(movie_dir: str, shot_id: str | None):
    import yaml

    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    if not plan_path.is_file():
        raise FileNotFoundError(f"plan.yaml not found in {movie}")
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise QaError("plan.yaml must be a mapping")
    shots = [shot for shot in (plan.get("shots") or []) if isinstance(shot, dict)]
    if shot_id is not None:
        matches = [shot for shot in shots if str(shot.get("id")) == shot_id]
        if not matches:
            raise QaError(f"unknown shot {shot_id!r}")
        shot = matches[0]
    else:
        shot = None
        for candidate in shots:
            clip = movie / "shots" / str(candidate.get("id")) / "clip.mp4"
            if clip.is_file():
                shot = candidate
                break
        if shot is None:
            raise QaError(f"no rendered clip found under {movie / 'shots'}")
    sid = str(shot.get("id"))
    clip = movie / "shots" / sid / "clip.mp4"
    if not clip.is_file() or clip.stat().st_size <= 0:
        raise QaError(f"shot {sid}: clip missing or empty: {clip}")
    return movie, plan, shot, clip


def _reference_qa(args: argparse.Namespace) -> int:
    from minimax_movies.qa.reference import run_reference_qa

    movie, _plan, shot, clip = _qa_shot_and_clip(args.movie_dir, args.shot)
    report = run_reference_qa(movie, shot, clip, min_score=args.min_score)
    print(
        f"reference-qa: shot {shot['id']} {report['status']} "
        f"(backend={report['backend']}, scores={report['scores']}, "
        f"discrepancies={len(report['discrepancies'])})"
    )
    return 0


def _motion_qa(args: argparse.Namespace) -> int:
    from minimax_movies.qa.motion import run_motion_qa

    movie, _plan, shot, clip = _qa_shot_and_clip(args.movie_dir, args.shot)
    report = run_motion_qa(movie, shot, clip)
    print(
        f"motion-qa: shot {shot['id']} {report['status']} "
        f"(backend={report['backend']}, checks={len(report['checks'])})"
    )
    return 0


def _emotion_qa(args: argparse.Namespace) -> int:
    from minimax_movies.qa.emotion import run_emotion_qa

    movie, plan, shot, clip = _qa_shot_and_clip(args.movie_dir, args.shot)
    report = run_emotion_qa(movie, shot, clip, plan, tolerance=args.tolerance)
    print(
        f"emotion-qa: shot {shot['id']} {report['status']} "
        f"(backend={report['backend']}, windows={len(report['observed_windows'])})"
    )
    return 0


def _voice_qa(args: argparse.Namespace) -> int:
    from minimax_movies.audio.voice_qa import run_voice_qa
    from minimax_movies.comfy.workers import load_workers_config

    cfg = None if args.no_asr else load_workers_config()
    report = run_voice_qa(args.movie_dir, cfg)
    pronunciation = report["pronunciation"]
    print(
        f"voice-qa: shot {report['shot']} {report['status']} "
        f"(rate={report['dialogue']['speaking_rate_wpm']} wpm, "
        f"pronunciation={pronunciation['status']})"
    )
    if pronunciation.get("review_required"):
        print(
            "voice-qa: pronunciation review recommended; alias matches: "
            + ", ".join(
                f"{m['expected']}->{m['heard']}" for m in pronunciation.get("alias_matches") or []
            ),
            file=sys.stderr,
        )
    return 0 if report["status"] == "passed" else 1


def _viewer(args: argparse.Namespace) -> int:
    from minimax_movies.viewer.generate import build_viewer

    path = build_viewer(args.movie_dir, out_path=args.out)
    print(f"viewer: {path}")
    return 0


def _mcp(args: argparse.Namespace) -> int:
    from minimax_movies.mcp.server import serve

    return serve()


def _bench(args: argparse.Namespace) -> int:
    from minimax_movies.bench.runner import (
        evaluate_suite,
        format_summary,
        load_suite,
        write_report,
    )

    suite = load_suite(args.suite)
    report = evaluate_suite(suite, movies_root=args.movies_root, rubric=not args.no_rubric)
    out_dir = args.out or str(Path(".cache") / "bench" / str(suite["id"]))
    paths = write_report(report, out_dir)
    print(format_summary(report))
    print(f"report: {paths['json']}")
    print(f"report: {paths['md']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits; return the code instead
        code = exc.code
        if code is None:
            return 0
        return int(code) if isinstance(code, int) else 2

    if args.command is None:
        parser.print_help(sys.stderr)
        return 2

    try:
        if args.command == "interview":
            return _interview(args)
        if args.command == "brief":
            return _brief(args)
        if args.command == "sources":
            return _sources(args)
        if args.command == "references":
            return _references(args)
        if args.command == "plan":
            return _plan(args)
        if args.command == "doctor":
            return _doctor(args)
        if args.command == "storyboard":
            return _storyboard(args)
        if args.command == "shoot":
            return _shoot(args)
        if args.command == "assemble":
            return _assemble(args)
        if args.command == "music":
            return _music(args)
        if args.command == "status":
            return _status(args)
        if args.command == "bench":
            return _bench(args)
        if args.command == "reference-qa":
            return _reference_qa(args)
        if args.command == "motion-qa":
            return _motion_qa(args)
        if args.command == "emotion-qa":
            return _emotion_qa(args)
        if args.command == "voice-qa":
            return _voice_qa(args)
        if args.command == "viewer":
            return _viewer(args)
        if args.command == "mcp":
            return _mcp(args)
    except (
        BenchError,
        ViewerError,
        BriefError,
        QuestionBankError,
        SourceError,
        QaUnavailable,
        PlanError,
        WorkerError,
        CapabilityError,
        CharacterLockError,
        StoryboardError,
        ShootError,
        ClipProbeError,
        QaError,
        AssembleError,
        AudioError,
        FileNotFoundError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"error: unknown command: {args.command}", file=sys.stderr)
    return 2
